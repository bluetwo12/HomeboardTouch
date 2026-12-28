"""Household meal plans and live, quantity-aware weekly grocery lists."""
import hashlib
import json
import re
import uuid
from collections import defaultdict
from contextlib import closing
from datetime import date, timedelta
from fractions import Fraction
from urllib.parse import urlsplit, urlencode

from recipes import clean

SLOTS = ("Breakfast", "Lunch", "Dinner", "Snack")
STATES = ("needed", "checked", "pantry")
UNICODE_FRACTIONS = {"½":"1/2","⅓":"1/3","⅔":"2/3","¼":"1/4","¾":"3/4","⅕":"1/5",
                     "⅖":"2/5","⅗":"3/5","⅘":"4/5","⅙":"1/6","⅚":"5/6","⅛":"1/8","⅜":"3/8","⅝":"5/8","⅞":"7/8"}
# Rational conversion factors, only within a compatible measurement system.
UNIT_GROUPS = {
    "tsp": ("us-volume", Fraction(1)), "teaspoon": ("us-volume", Fraction(1)),
    "tbsp": ("us-volume", Fraction(3)), "tablespoon": ("us-volume", Fraction(3)),
    "cup": ("us-volume", Fraction(48)),
    "ml": ("metric-volume", Fraction(1)), "milliliter": ("metric-volume", Fraction(1)),
    "l": ("metric-volume", Fraction(1000)), "liter": ("metric-volume", Fraction(1000)),
    "g": ("metric-weight", Fraction(1)), "gram": ("metric-weight", Fraction(1)),
    "kg": ("metric-weight", Fraction(1000)), "kilogram": ("metric-weight", Fraction(1000)),
    "oz": ("us-weight", Fraction(1)), "ounce": ("us-weight", Fraction(1)),
    "lb": ("us-weight", Fraction(16)), "pound": ("us-weight", Fraction(16)),
    "clove": ("clove", Fraction(1)), "can": ("can", Fraction(1)),
    "slice": ("slice", Fraction(1)), "stalk": ("stalk", Fraction(1)),
    "pinch": ("pinch", Fraction(1)),
}
for alias, base in {"tsps":"tsp","teaspoons":"teaspoon","tbsps":"tbsp","tablespoons":"tablespoon",
                    "cups":"cup","milliliters":"milliliter","millilitres":"milliliter","millilitre":"milliliter",
                    "liters":"liter","litres":"liter","litre":"liter","grams":"gram","kilograms":"kilogram",
                    "ounces":"ounce","lbs":"lb","pounds":"pound","cloves":"clove","cans":"can",
                    "slices":"slice","stalks":"stalk","pinches":"pinch"}.items():
    UNIT_GROUPS[alias] = UNIT_GROUPS[base]


def day(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("Use a valid calendar date.")
    try:
        parsed = date.fromisoformat(value)
        if not 1900 <= parsed.year <= 2199:
            raise ValueError
        return parsed
    except ValueError:
        raise ValueError("Use a valid calendar date (1900–2199).") from None


def ingredient_key(text):
    return " ".join(text.casefold().split())


def parse_ingredient(line):
    """Return normalized ingredient identity, display name, base amount, unit group.
    Ambiguity stays unparsed: do not infer conversion, density or package size.
    """
    line = line.strip()
    for character, fraction in UNICODE_FRACTIONS.items():
        line = line.replace(character, " " + fraction)
    line = re.sub(r"\s+", " ", line).strip()
    match = re.match(r"^(\d{1,6} \d{1,6}/\d{1,6}|\d{1,6}/\d{1,6}|\d{1,6}(?:\.\d{1,6})?)\s+(.+)$", line)
    if not match:
        return None
    try:
        amount = sum((Fraction(x) for x in match[1].split()), Fraction(0))
    except (ValueError, ZeroDivisionError):
        return None
    rest = match[2].strip()
    if not 0 < amount <= 1000000 or not rest or not rest[0].isalpha():
        return None
    if re.match(r"^(?:to|or|x|and|per|about)\b", rest, re.I):
        return None
    # Avoid ranges, package sizes, and conflicting unit systems (fl oz vs oz).
    if re.match(r"^(?:fl\.?\s*oz\b|fluid\s+ounces?\b)",rest,re.I):
        return None
    unit_match = re.match(r"^([A-Za-z]+)\.?\s+(.*)$",rest)
    if unit_match and unit_match[1].lower() in UNIT_GROUPS and unit_match[2].strip():
        name = unit_match[2].strip()
        if not name[0].isalpha():
            return None
        group, multiplier = UNIT_GROUPS[unit_match[1].lower()]
        return ingredient_key(name), name, amount * multiplier, group
    return ingredient_key(rest), rest, amount, "count"


def format_amount(amount):
    if amount.denominator == 1:
        return str(amount.numerator)
    # Preserve exact common fractions; use rounded decimal for unusual ratios.
    if amount.denominator <= 16:
        whole, remainder = divmod(amount.numerator, amount.denominator)
        return ((str(whole) + " ") if whole and remainder else "") + str(remainder) + "/" + str(amount.denominator)
    rounded = format(float(amount), ".3f").rstrip("0").rstrip(".")
    return rounded if rounded and rounded != "0" else str(amount)


def format_quantity(amount, group):
    if group == "us-volume":
        if amount >= 48:
            amount, unit = amount/48, "cup"
        elif amount >= 3:
            amount, unit = amount/3, "tbsp"
        else:
            unit = "tsp"
    elif group == "metric-volume":
        amount, unit = (amount/1000, "L") if amount >= 1000 else (amount,"mL")
    elif group == "metric-weight":
        amount, unit = (amount/1000, "kg") if amount >= 1000 else (amount,"g")
    elif group == "us-weight":
        amount, unit = (amount/16,"lb") if amount >= 16 else (amount,"oz")
    else:
        unit = "" if group == "count" else group
    if unit in {"cup","clove","can","slice","stalk","pinch"} and amount != 1:
        unit += "es" if unit == "pinch" else "s"
    return (" ".join(x for x in (format_amount(amount),unit) if x))


def walmart_product_id(value):
    """Accept a numeric Walmart US item ID or a direct Walmart product URL."""
    if not isinstance(value, str) or len(value) > 2000:
        raise ValueError("Enter a Walmart product URL or numeric item ID.")
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,18}", value):
        return value
    try:
        url = urlsplit(value)
        if (url.scheme == "https" and url.netloc.lower() in ("www.walmart.com", "walmart.com")
                and url.path.startswith("/ip/")):
            candidate = url.path.rstrip("/").rsplit("/", 1)[-1]
            if re.fullmatch(r"[0-9]{1,18}", candidate):
                return candidate
    except ValueError:
        pass
    raise ValueError("Use a direct Walmart product URL or its numeric item ID.")


def walmart_query(text):
    parsed = parse_ingredient(text)
    return parsed[1] if parsed else text


def walmart_cart_url(products):
    return "https://affil.walmart.com/cart/addToCart?" + urlencode(
        {"items": ",".join(f"{key}|{qty}" for key, qty in products.items())}, safe="|,")


def item_id(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()


def cooking_ingredients(meal):
    recipe = meal.get("recipe")
    if not recipe:
        return []
    base, target = recipe.get("servings"), meal.get("servings")
    factor = Fraction(target,base) if base and target else Fraction(1)
    if factor == 1:
        return recipe.get("ingredients",[])
    result = []
    for line in recipe.get("ingredients",[]):
        parsed = parse_ingredient(line)
        if parsed:
            _, name, amount, group = parsed
            result.append(format_quantity(amount*factor,group)+" "+name)
        else:
            result.append(line+" (adjust for servings)")
    return result


def generated_items(meals):
    grouped = {}
    unparsed = []
    warnings = []
    for meal in meals:
        recipe = meal.get("recipe")
        if not recipe:
            warnings.append(f'{meal["date"]} · {meal["title"]}: no recipe ingredients.')
            continue
        baseline = recipe.get("servings")
        desired = meal.get("servings")
        factor = Fraction(desired,baseline) if baseline and desired else Fraction(1)
        if not baseline:
            warnings.append(f'{meal["date"]} · {meal["title"]}: original servings unknown; quantities not scaled.')
        if not recipe.get("ingredients"):
            warnings.append(f'{meal["date"]} · {meal["title"]}: no ingredients listed.')
        for index, line in enumerate(recipe.get("ingredients",[])):
            parsed = parse_ingredient(line)
            source = {"mealId":meal["id"],"title":meal["title"],"date":meal["date"],"slot":meal["slot"]}
            if not parsed:
                text = line + (" (adjust for servings)" if factor != 1 else "")
                unparsed.append({"id":item_id("raw",meal["id"],index,line,str(factor)),"text":text,
                                 "sources":[source],"review":True,"manual":False})
                continue
            key,name,amount,group = parsed
            bucket = grouped.setdefault((key,group),{"name":name,"amount":Fraction(0),"sources":{}})
            bucket["amount"] += amount * factor
            bucket["sources"][meal["id"]] = source
    result = []
    for (key,group),bucket in grouped.items():
        amount = bucket["amount"]
        text = format_quantity(amount,group) + " " + bucket["name"]
        result.append({"id":item_id("quantity",key,group,str(amount)),"text":text,
                       "sources":list(bucket["sources"].values()),"review":False,"manual":False})
    return sorted(result+unparsed,key=lambda x:(x["review"],x["text"].casefold(),x["id"])),warnings


class MealStore:
    def __init__(self, recipes):
        self.recipes = recipes

    def connect(self):
        db = self.recipes.connect()
        db.execute("CREATE TABLE IF NOT EXISTS meal_plans (id TEXT PRIMARY KEY, day TEXT NOT NULL, body TEXT NOT NULL)")
        db.execute("CREATE INDEX IF NOT EXISTS meal_day ON meal_plans(day)")
        db.execute("CREATE TABLE IF NOT EXISTS grocery_manual (id TEXT PRIMARY KEY, week TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL)")
        db.execute("CREATE INDEX IF NOT EXISTS grocery_week ON grocery_manual(week)")
        db.execute("CREATE TABLE IF NOT EXISTS grocery_state (week TEXT NOT NULL, id TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(week,id))")
        db.execute("CREATE TABLE IF NOT EXISTS grocery_manual_meta (id TEXT PRIMARY KEY, title TEXT NOT NULL, review INTEGER NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS walmart_matches (ingredient TEXT PRIMARY KEY, product TEXT NOT NULL, text TEXT NOT NULL, quantity INTEGER NOT NULL)")
        return db

    def _list(self, db, first, end):
        rows = db.execute("SELECT id,body FROM meal_plans WHERE day>=? AND day<?",(first.isoformat(),end.isoformat()))
        return sorted([{"id":key,**json.loads(body)} for key,body in rows],
                      key=lambda m:(m["date"],SLOTS.index(m["slot"]),m["title"].casefold(),m["id"]))

    def range(self, first, end):
        with closing(self.connect()) as db, db:
            return self._list(db,first,end)

    def week(self, value):
        first = day(value)
        return self.range(first,first+timedelta(days=7))

    def get(self, key):
        if not isinstance(key,str):
            raise ValueError("Meal not found.")
        with closing(self.connect()) as db, db:
            row = db.execute("SELECT body FROM meal_plans WHERE id=?",(key,)).fetchone()
            if not row:
                raise ValueError("Meal not found.")
            result = {"id":key,**json.loads(row[0])}
            return {**result,"scaledIngredients":cooking_ingredients(result)}

    def save(self, data, key=None):
        if not isinstance(data,dict):
            raise ValueError("Invalid meal.")
        when = day(data.get("date")).isoformat()
        slot = data.get("slot")
        if slot not in SLOTS:
            raise ValueError("Choose a meal type.")
        servings = data.get("servings")
        if servings is not None and (type(servings) is not int or not 1 <= servings <= 1000):
            raise ValueError("Servings must be from 1 to 1000, or blank.")
        recipe_id = data.get("recipeId") or ""
        if not isinstance(recipe_id,str) or len(recipe_id)>64:
            raise ValueError("Invalid recipe.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            old = None
            if key is not None:
                if not isinstance(key,str):
                    raise ValueError("Meal not found.")
                row = db.execute("SELECT body FROM meal_plans WHERE id=?",(key,)).fetchone()
                if not row:
                    raise ValueError("Meal not found.")
                old = json.loads(row[0])
            recipe = None
            if recipe_id:
                row = db.execute("SELECT body FROM recipes WHERE id=?",(recipe_id,)).fetchone()
                if row:
                    recipe = json.loads(row[0])
                elif old and old.get("recipeId")==recipe_id:
                    recipe = old["recipe"]
                else:
                    raise ValueError("Recipe not found.")
                if not servings:
                    servings = recipe.get("servings")
            title = recipe["title"] if recipe else clean(data.get("title"),180)
            if not title:
                raise ValueError("Enter a meal name or choose a recipe.")
            count = db.execute("SELECT COUNT(*) FROM meal_plans WHERE day=? AND id<>?",(when,key or "")).fetchone()[0]
            if count>=12:
                raise ValueError("Limit: 12 meals per day.")
            item = {"date":when,"slot":slot,"title":title,"servings":servings,"recipeId":recipe_id,
                    "recipe":recipe,"notes":clean(data.get("notes"),1000)}
            if key is None:
                key=uuid.uuid4().hex
                db.execute("INSERT INTO meal_plans VALUES (?,?,?)",(key,when,json.dumps(item)))
            else:
                db.execute("UPDATE meal_plans SET day=?,body=? WHERE id=?",(when,json.dumps(item),key))
            self._prune_states(db,{when,old["date"] if old else when})
            return {"id":key,**item}

    def _prune_states(self,db,affected):
        # A changed quantity loses its previous completion state, even if someone
        # later changes the meal back to the former quantity.
        weeks=set()
        for value in affected:
            start=day(value)-timedelta(days=6)
            weeks.update(r[0] for r in db.execute("SELECT DISTINCT week FROM grocery_state WHERE week>=? AND week<=?",(start.isoformat(),value)))
        for week in weeks:
            first=day(week)
            valid={i["id"] for i in generated_items(self._list(db,first,first+timedelta(days=7)))[0]}
            stale=[(week,key) for (key,) in db.execute("SELECT id FROM grocery_state WHERE week=?",(week,)) if key not in valid]
            db.executemany("DELETE FROM grocery_state WHERE week=? AND id=?",stale)

    def delete(self,key):
        if not isinstance(key,str):
            raise ValueError("Meal not found.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT day FROM meal_plans WHERE id=?",(key,)).fetchone()
            if not row:
                raise ValueError("Meal not found.")
            db.execute("DELETE FROM meal_plans WHERE id=?",(key,))
            self._prune_states(db,{row[0]})

    def calendar_events(self, first, end):
        events=[]
        for meal in self.range(first,end):
            start=meal["date"]
            finish=(day(start)+timedelta(days=1)).isoformat()
            events.append({"title":meal["slot"]+": "+meal["title"],"calendar":"Meal plan",
                           "emoji":"🍽️","start":start,"end":finish,"startDate":start,"endDate":finish,
                           "allDay":True,"color":"#48755c","source":"meal","mealId":meal["id"]})
        return events

    def _grocery(self,db,first):
        week = first.isoformat()
        generated,warnings=generated_items(self._list(db,first,first+timedelta(days=7)))
        states=dict(db.execute("SELECT id,state FROM grocery_state WHERE week=?",(week,)))
        for item in generated:
            item["state"]=states.get(item["id"],"needed")
        manual=[{"id":key,"text":text,"state":state,"manual":True,"sources":[{"title":title}] if title else [],"review":bool(review)}
                for key,text,state,title,review in db.execute(
                    "SELECT g.id,g.text,g.state,m.title,m.review FROM grocery_manual g LEFT JOIN grocery_manual_meta m ON g.id=m.id WHERE g.week=? ORDER BY g.rowid",(week,))]
        items=generated+manual
        matches={key:(product,text,qty) for key,product,text,qty in db.execute("SELECT ingredient,product,text,quantity FROM walmart_matches")}
        for item in items:
            query=walmart_query(item["text"])
            item["walmartQuery"]=query
            match=matches.get(ingredient_key(query))
            if match:
                product,text,qty=match
                item["walmartMatch"]={"product":product,"quantity":qty if text==item["text"] else 1,"quantityChanged":text!=item["text"]}
        return {"week":week,"items":items,"warnings":warnings}

    def grocery(self,value):
        first=day(value)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN")
            return self._grocery(db,first)

    def grocery_change(self,value,data):
        first=day(value)
        week=first.isoformat()
        action=data.get("action")
        key=data.get("id")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if action=="add":
                text=clean(data.get("text"),300)
                if not text:
                    raise ValueError("Enter a grocery item.")
                if db.execute("SELECT COUNT(*) FROM grocery_manual WHERE week=?",(week,)).fetchone()[0]>=100:
                    raise ValueError("Limit: 100 manual items per week.")
                db.execute("INSERT INTO grocery_manual VALUES (?,?,?,?)",(uuid.uuid4().hex,week,text,"needed"))
            elif action=="add_many":
                texts=data.get("items")
                if not isinstance(texts,list) or not 1<=len(texts)<=100 or any(
                    not isinstance(t,str) or not 1<=len(t.strip())<=300 or "\r" in t or "\n" in t for t in texts):
                    raise ValueError("Enter 1–100 grocery items, one per line (300 characters each).")
                if db.execute("SELECT COUNT(*) FROM grocery_manual WHERE week=?",(week,)).fetchone()[0]+len(texts)>100:
                    raise ValueError("Limit: 100 manual items per week. Remove some items first.")
                rows=[(uuid.uuid4().hex,week,t.strip(),"needed") for t in texts]
                db.executemany("INSERT INTO grocery_manual VALUES (?,?,?,?)",rows)
                return {**self._grocery(db,first),"addedIds":[r[0] for r in rows]}
            elif action=="add_recipe":
                recipe_id=data.get("recipeId")
                indices=data.get("indices")
                servings=data.get("servings")
                if not isinstance(recipe_id,str) or not isinstance(indices,list) or not 1<=len(indices)<=100 or any(type(i) is not int for i in indices) or len(set(indices))!=len(indices):
                    raise ValueError("Select recipe ingredients to add.")
                if servings is not None and (type(servings) is not int or not 1<=servings<=1000):
                    raise ValueError("Servings must be from 1 to 1000, or blank.")
                row=db.execute("SELECT body FROM recipes WHERE id=?",(recipe_id,)).fetchone()
                if not row:
                    raise ValueError("Recipe not found.")
                recipe=json.loads(row[0])
                ingredients=recipe.get("ingredients",[])
                if any(i<0 or i>=len(ingredients) for i in indices):
                    raise ValueError("Recipe ingredients changed. Refresh the recipe.")
                if db.execute("SELECT COUNT(*) FROM grocery_manual WHERE week=?",(week,)).fetchone()[0]+len(indices)>100:
                    raise ValueError("Limit: 100 manual items per week. Remove some items first.")
                scaled=cooking_ingredients({"recipe":recipe,"servings":servings})
                for i in indices:
                    new_id=uuid.uuid4().hex
                    db.execute("INSERT INTO grocery_manual VALUES (?,?,?,?)",(new_id,week,scaled[i],"needed"))
                    db.execute("INSERT INTO grocery_manual_meta VALUES (?,?,?)",(new_id,recipe["title"],int(parse_ingredient(ingredients[i]) is None)))
            elif action=="walmart":
                selected=data.get("products")
                if not isinstance(selected,list) or not 1<=len(selected)<=100:
                    raise ValueError("Select 1–100 groceries to transfer.")
                needed={x["id"]:x for x in self._grocery(db,first)["items"] if x["state"]=="needed"}
                seen=set()
                products={}
                for selection in selected:
                    if not isinstance(selection,dict) or not isinstance(selection.get("id"),str) or selection["id"] not in needed or selection["id"] in seen:
                        raise ValueError("Grocery list changed. Reopen the Walmart review.")
                    seen.add(selection["id"])
                    qty=selection.get("quantity")
                    if type(qty) is not int or not 1<=qty<=99:
                        raise ValueError("Choose 1–99 packages for each selected item.")
                    product=walmart_product_id(selection.get("product"))
                    item=needed[selection["id"]]
                    products[product]=products.get(product,0)+qty
                    if products[product]>99:
                        raise ValueError("Limit: 99 packages per Walmart product.")
                    if selection.get("remember") is True:
                        db.execute("INSERT INTO walmart_matches VALUES (?,?,?,?) ON CONFLICT(ingredient) DO UPDATE SET product=excluded.product,text=excluded.text,quantity=excluded.quantity",
                                   (ingredient_key(walmart_query(item["text"])),product,item["text"],qty))
                return {"url":walmart_cart_url(products),"products":len(products),"packages":sum(products.values())}
            elif action=="delete" and isinstance(key,str):
                if db.execute("DELETE FROM grocery_manual WHERE week=? AND id=?",(week,key)).rowcount!=1:
                    raise ValueError("Only manual items can be deleted. Use pantry for generated items.")
                db.execute("DELETE FROM grocery_manual_meta WHERE id=?",(key,))
            elif action=="state" and isinstance(key,str):
                state=data.get("state")
                if state not in STATES:
                    raise ValueError("Invalid grocery status.")
                if db.execute("UPDATE grocery_manual SET state=? WHERE week=? AND id=?",(state,week,key)).rowcount==0:
                    active=self._grocery(db,first)["items"]
                    if not any(x["id"]==key and not x["manual"] for x in active):
                        raise ValueError("Item changed. Refresh the grocery list.")
                    if state=="needed":
                        db.execute("DELETE FROM grocery_state WHERE week=? AND id=?",(week,key))
                    else:
                        db.execute("INSERT INTO grocery_state VALUES (?,?,?) ON CONFLICT(week,id) DO UPDATE SET state=excluded.state",(week,key,state))
            else:
                raise ValueError("Invalid grocery change.")
            return self._grocery(db,first)
