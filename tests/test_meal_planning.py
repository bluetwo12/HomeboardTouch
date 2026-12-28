import tempfile
import unittest
from datetime import date
from fractions import Fraction

from recipes import RecipeStore
from meal_planning import MealStore, parse_ingredient, format_quantity, generated_items, cooking_ingredients, walmart_product_id

RECIPE={"title":"Pasta","servings":2,"ingredients":["1 cup milk","1 tbsp olive oil","100 g pasta","2 onions","salt to taste","1–2 tomatoes"],"steps":["Cook."]}
WEEK="2026-12-27"


class MealTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.recipes=RecipeStore(self.tmp.name)
        self.store=MealStore(self.recipes)
        self.recipe=self.recipes.save(RECIPE)

    def meal(self,when="2026-12-28",servings=4,recipe_id=None,slot="Dinner"):
        return self.store.save({"date":when,"slot":slot,"recipeId":recipe_id or self.recipe["id"],"servings":servings})

    def test_week_crud_and_snapshot(self):
        first=self.meal()
        self.meal("2027-01-04")
        self.assertEqual(len(self.store.week(WEEK)),1)
        self.assertEqual(self.store.get(first["id"])["recipe"]["title"],"Pasta")
        self.recipes.delete(self.recipe["id"])
        self.assertEqual(self.store.get(first["id"])["recipe"]["ingredients"],RECIPE["ingredients"])
        self.store.save({"date":"2026-12-29","slot":"Lunch","recipeId":self.recipe["id"],"servings":2},first["id"])
        self.assertEqual(self.store.get(first["id"])["slot"],"Lunch")
        self.store.delete(first["id"])
        self.assertEqual(self.store.week(WEEK),[])

    def test_compatible_quantities_scaling_and_review(self):
        a=self.meal()
        other=self.recipes.save({"title":"Sauce","servings":2,"ingredients":["3 tbsp milk","500 g pasta","1 tsp olive oil","2 onions","8 oz pasta"]})
        b=self.meal("2026-12-29",2,other["id"])
        items=self.store.grocery(WEEK)["items"]
        texts={x["text"] for x in items}
        self.assertIn("2 3/16 cups milk",texts)
        self.assertIn("700 g pasta",texts)
        self.assertIn("8 oz pasta",texts)
        self.assertIn("2 1/3 tbsp olive oil",texts)
        self.assertIn("6 onions",texts)
        self.assertIn("salt to taste (adjust for servings)",texts)
        self.assertIn("1–2 tomatoes (adjust for servings)",texts)
        self.assertEqual(len(next(x for x in items if x["text"]=="700 g pasta")["sources"]),2)
        self.assertIn("4 onions",cooking_ingredients(a))

    def test_grocery_states_and_quantity_change(self):
        m=self.meal()
        items=self.store.grocery(WEEK)["items"]
        milk=next(x for x in items if "milk" in x["text"])
        oil=next(x for x in items if "olive oil" in x["text"])
        self.store.grocery_change(WEEK,{"action":"state","id":milk["id"],"state":"checked"})
        self.store.grocery_change(WEEK,{"action":"state","id":oil["id"],"state":"pantry"})
        self.store.grocery_change(WEEK,{"action":"add","text":"Paper towels"})
        result=MealStore(self.recipes).grocery(WEEK)
        self.assertEqual(next(x for x in result["items"] if x["id"]==milk["id"])["state"],"checked")
        self.assertEqual(next(x for x in result["items"] if x["id"]==oil["id"])["state"],"pantry")
        manual=next(x for x in result["items"] if x["manual"])
        self.store.grocery_change(WEEK,{"action":"delete","id":manual["id"]})
        self.store.save({"date":m["date"],"slot":m["slot"],"recipeId":m["recipeId"],"servings":6},m["id"])
        new=self.store.grocery(WEEK)["items"]
        self.assertEqual(next(x for x in new if "milk" in x["text"])["state"],"needed")
        self.assertFalse(any(x["manual"] for x in new))
        self.store.save({"date":m["date"],"slot":m["slot"],"recipeId":m["recipeId"],"servings":4},m["id"])
        restored=self.store.grocery(WEEK)["items"]
        self.assertEqual(next(x for x in restored if x["id"]==milk["id"])["state"],"needed")
        self.store.save({"date":m["date"],"slot":m["slot"],"recipeId":m["recipeId"],"servings":6},m["id"])
        self.assertEqual(self.store.grocery("2027-01-03")["items"],[])
        with self.assertRaises(ValueError):
            self.store.grocery_change(WEEK,{"action":"state","id":milk["id"],"state":"checked"})

    def test_custom_unknown_servings_and_calendar(self):
        custom=self.store.save({"date":"2026-12-28","slot":"Lunch","title":"Leftovers"})
        unknown=self.recipes.save({"title":"Soup","ingredients":["1 cup stock"]})
        self.meal(recipe_id=unknown["id"],servings=4)
        result=self.store.grocery(WEEK)
        self.assertEqual(result["items"][0]["text"],"1 cup stock")
        self.assertEqual(len(result["warnings"]),2)
        events=self.store.calendar_events(date(2026,12,27),date(2027,1,3))
        self.assertEqual(len(events),2)
        self.assertTrue(all(e["allDay"] and e["source"]=="meal" for e in events))
        self.assertEqual(events[0]["mealId"],custom["id"])
        self.assertEqual(events[0]["endDate"],"2026-12-29")

    def test_parser_ambiguities(self):
        self.assertEqual(parse_ingredient("1½ cups flour")[2],Fraction(72))
        self.assertEqual(parse_ingredient("1/2 kg flour")[2],Fraction(500))
        for text in ["2-3 cups flour","1 to 2 cups flour","1 (14 oz) can tomatoes","1/0 cup flour","8 fl oz milk","salt to taste"]:
            with self.subTest(text=text): self.assertIsNone(parse_ingredient(text))

    def test_bulk_grocery_add_is_atomic(self):
        self.store.grocery_change(WEEK,{"action":"add","text":"Old item"})
        result=self.store.grocery_change(WEEK,{"action":"add_many","items":["Milk"," 2 eggs "]})
        rows=[x for x in result["items"] if x["id"] in result["addedIds"]]
        self.assertEqual({x["text"] for x in rows},{"Milk","2 eggs"})
        self.assertTrue(all(x["state"]=="needed" and x["manual"] for x in rows))
        for invalid in [[],["Valid",""],["a\nb"],["x"]*98]:
            with self.assertRaises(ValueError):
                self.store.grocery_change(WEEK,{"action":"add_many","items":invalid})
            self.assertEqual(len(self.store.grocery(WEEK)["items"]),3)

    def test_direct_recipe_groceries(self):
        result=self.store.grocery_change(WEEK,{"action":"add_recipe","recipeId":self.recipe["id"],"indices":[0,3,4],"servings":4})
        self.assertEqual({x["text"] for x in result["items"]},{"2 cups milk","4 onions","salt to taste (adjust for servings)"})
        self.assertTrue(all(x["manual"] and x["sources"]==[{"title":"Pasta"}] for x in result["items"]))
        self.assertEqual(self.store.week(WEEK),[])
        self.assertEqual(self.store.grocery("2027-01-03")["items"],[])
        milk=next(x for x in result["items"] if "milk" in x["text"])
        self.store.grocery_change(WEEK,{"action":"delete","id":milk["id"]})
        self.assertEqual(len(self.store.grocery(WEEK)["items"]),2)
        for indices in [[],[0,0],[-1],[100],[True]]:
            with self.assertRaises(ValueError):
                self.store.grocery_change(WEEK,{"action":"add_recipe","recipeId":self.recipe["id"],"indices":indices,"servings":4})

    def test_walmart_bulk_cart_and_remembered_matches(self):
        result=self.store.grocery_change(WEEK,{"action":"add_recipe","recipeId":self.recipe["id"],"indices":[0,1,2],"servings":4})
        milk,oil,pasta=result["items"]
        self.store.grocery_change(WEEK,{"action":"state","id":pasta["id"],"state":"pantry"})
        products=[{"id":milk["id"],"product":"https://www.walmart.com/ip/Milk/123456?example=1","quantity":2,"remember":True},
                  {"id":oil["id"],"product":"987654","quantity":1,"remember":True}]
        cart=self.store.grocery_change(WEEK,{"action":"walmart","products":products})
        self.assertEqual(cart,{"url":"https://affil.walmart.com/cart/addToCart?items=123456|2,987654|1","products":2,"packages":3})
        result=MealStore(self.recipes).grocery(WEEK)
        self.assertEqual(result["items"][0]["walmartMatch"]["product"],"123456")
        self.assertEqual(result["items"][0]["state"],"needed")
        next_week="2027-01-03"
        result=self.store.grocery_change(next_week,{"action":"add_recipe","recipeId":self.recipe["id"],"indices":[0],"servings":2})
        self.assertEqual(result["items"][0]["walmartMatch"],{"product":"123456","quantity":1,"quantityChanged":True})
        with self.assertRaises(ValueError):
            self.store.grocery_change(WEEK,{"action":"walmart","products":[{"id":pasta["id"],"product":"987","quantity":1}]})
        with self.assertRaises(ValueError):
            self.store.grocery_change(WEEK,{"action":"walmart","products":[products[0],products[0]]})
        with self.assertRaises(ValueError):
            self.store.grocery_change(WEEK,{"action":"walmart","products":[dict(products[0],quantity=True)]})
        for bad in ["https://walmart.com.evil.example/ip/123","https://walmart.com@evil.example/ip/123","https://www.walmart.com/search?q=123","not a product","123|2,456|1"]:
            with self.assertRaises(ValueError): walmart_product_id(bad)
        cart=self.store.grocery_change(WEEK,{"action":"walmart","products":[products[0],dict(products[1],product="123456",remember=False)]})
        self.assertEqual(cart["url"],"https://affil.walmart.com/cart/addToCart?items=123456|3")

    def test_validation(self):
        for invalid in [{"date":"bad","slot":"Lunch","title":"x"},{"date":"2026-12-28","slot":"Other","title":"x"},
                        {"date":"2026-12-28","slot":"Lunch","title":"x","servings":True}]:
            with self.assertRaises(ValueError): self.store.save(invalid)
        with self.assertRaises(ValueError): self.store.grocery_change(WEEK,{"action":"state","id":"missing","state":"checked"})
