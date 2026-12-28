// Household meal plan and grocery views share the selected week.
let planWeek = "", planCurrentWeek = "", mealRows = [], groceryData = null;
let currentMeal = null, editingMeal = null, mealRecipeOptions = [];
let mealLoading = false, groceryLoading = false, groceryBusy = false;
let mealLoadSeq=0,groceryLoadSeq=0,mealDetailSeq=0;
const mealSlots = ["Breakfast","Lunch","Dinner","Snack"];
const mealPost = (path, body) => requestJSON(path,{method:"POST",headers:writeHeaders(),body:JSON.stringify(body)});
const weekQuery = () => planWeek ? "?week="+encodeURIComponent(planWeek) : "";
function shiftDate(value,days) {
  const d=localDate(value); d.setDate(d.getDate()+days); return dateKey(d);
}
function weekLabel(value) {
  const a=localDate(value), b=localDate(shiftDate(value,6)), fmt={month:"short",day:"numeric"};
  return a.toLocaleDateString(undefined,fmt)+" – "+b.toLocaleDateString(undefined,{...fmt,year:"numeric"});
}
function changeWeek(delta) {
  if(delta===0) planWeek=planCurrentWeek||"";
  else if(planWeek) planWeek=shiftDate(planWeek,delta*7);
  if(activeView==="meals") loadMeals();
  if(activeView==="groceries") loadGroceries();
}
function initMeals() {
  for(const name of ["meal","grocery"]) {
    $(name+"-prev").onclick=()=>changeWeek(-1);
    $(name+"-next").onclick=()=>changeWeek(1);
    $(name+"-today").onclick=()=>changeWeek(0);
  }
  $("meal-grocery-open").onclick=()=>selectView("groceries");
  $("grocery-meals-open").onclick=()=>selectView("meals");
  $("meal-cancel").onclick=()=>$("meal-editor").close();
  $("meal-close").onclick=()=>$("meal-detail").close();
  $("meal-recipe").onchange=()=>applyMealRecipe(true);
  $("meal-form").onsubmit=saveMeal;
  $("meal-edit").onclick=()=>{$("meal-detail").close();openMealEditor(currentMeal);};
  $("meal-delete").onclick=deleteMeal;
  $("meal-cook").onclick=()=>{
    if(!currentMeal?.recipe) return;
    $("meal-detail").close();
    openRecipeDetail(currentMeal.recipe,{readOnly:true,servings:currentMeal.servings,ingredients:currentMeal.scaledIngredients});
  };
  $("grocery-add-form").onsubmit=e=>{
    e.preventDefault(); const text=$("grocery-add").value.trim();
    if(text) changeGrocery({action:"add",text});
  };
  // Refresh only the active shared screen. Keep changes local to the exact week.
  setInterval(()=>{
    if(document.visibilityState==="hidden") return;
    if(activeView==="meals"&&!$("meal-editor").open&&!$("meal-detail").open&&!mealLoading) loadMeals(viewVersion,true);
    if(activeView==="groceries"&&!groceryBusy&&!groceryLoading) loadGroceries(viewVersion,true);
  },10000);
  setInterval(()=>{if(sessionInfo.authenticated&&["calendar","agenda"].includes(activeView)&&document.visibilityState!=="hidden") loadCalendar();},30000);
}
async function loadMeals(version=viewVersion,quiet=false) {
  const week=planWeek, seq=++mealLoadSeq;
  if(!sessionInfo.authenticated) {
    $("meal-tools").hidden=true; $("meal-grocery-open").hidden=true;
    $("meal-status").textContent="Enable household sign-in to use meal planning."; return;
  }
  if(!quiet) { $("meal-status").textContent="Loading meal plan…"; $("meal-days").hidden=true; }
  mealLoading=true;
  try {
    const data=await requestJSON("/api/meals"+weekQuery());
    if(seq!==mealLoadSeq||version!==viewVersion||week!==planWeek||activeView!=="meals") return;
    const changed=JSON.stringify(mealRows)!==JSON.stringify(data.meals)||planWeek!==data.week;
    planWeek=data.week; planCurrentWeek=data.currentWeek; mealRows=data.meals;
    $("meal-tools").hidden=false; $("meal-grocery-open").hidden=false; $("meal-days").hidden=false;
    $("meal-status").textContent="";
    $("meal-week-label").textContent=weekLabel(planWeek);
    if(changed||!quiet) renderMealDays();
  } catch(e) { if(seq===mealLoadSeq&&version===viewVersion&&week===planWeek) $("meal-status").textContent=e.message; }
  finally {if(seq===mealLoadSeq) mealLoading=false;}
}
function renderMealDays() {
  const list=$("meal-days"); list.replaceChildren();
  for(let d=0;d<7;d++) {
    const key=shiftDate(planWeek,d), date=localDate(key);
    const dayRow=el("section","meal-day");
    const head=el("div","meal-day-label");
    head.append(el("strong",null,date.toLocaleDateString(undefined,{weekday:"long"})),el("span",null,date.toLocaleDateString(undefined,{month:"short",day:"numeric"})));
    if(key===dateKey(new Date())) head.append(el("span","meal-today","Today"));
    dayRow.append(head);
    const slots=el("div","meal-slots");
    for(const slot of mealSlots) {
      const cell=el("div","meal-slot");
      cell.append(el("h3",null,slot));
      for(const m of mealRows.filter(m=>m.date===key&&m.slot===slot)) {
        const item=el("button","meal-item");
        item.type="button"; item.append(el("strong",null,m.title));
        if(m.servings) item.append(el("span",null,m.servings+" servings"));
        item.onclick=()=>openMealDetail(m.id);
        cell.append(item);
      }
      const plus=el("button","meal-add","＋ Add");plus.type="button";
      plus.setAttribute("aria-label","Add "+slot.toLowerCase()+" for "+date.toLocaleDateString());
      plus.onclick=()=>openMealEditor({date:key,slot});
      cell.append(plus);slots.append(cell);
    }
    dayRow.append(slots);list.append(dayRow);
  }
}
async function openMealEditor(m={}) {
  editingMeal=m;
  const dlg=$("meal-editor");
  $("meal-editor-heading").textContent=m.id?"Edit meal":"Plan a meal";
  $("meal-form").reset();
  $("meal-date").value=m.date||dateKey(new Date());
  $("meal-slot").value=m.slot||"Dinner";
  $("meal-custom").value=m.recipeId?"":m.title||"";
  $("meal-servings").value=m.servings??"";
  $("meal-notes").value=m.notes||"";
  $("meal-save").disabled=true; $("meal-editor-status").textContent="Loading recipes…";
  $("meal-recipe").replaceChildren(new Option("Custom meal (no recipe)",""));
  dlg.showModal();
  try {
    const data=await requestJSON("/api/recipes");
    if(!dlg.open||editingMeal!==m) return;
    mealRecipeOptions=data.recipes;
    if(m.recipeId&&m.recipe&&!mealRecipeOptions.some(r=>r.id===m.recipeId))
      mealRecipeOptions=[...mealRecipeOptions,{...m.recipe,id:m.recipeId,title:m.recipe.title+" (saved copy)"}];
    mealRecipeOptions.forEach(r=>$("meal-recipe").add(new Option(r.title,r.id)));
    $("meal-recipe").value=m.recipeId||"";
    if(m.recipeId&&!$("meal-recipe").value) throw new Error("Recipe is no longer available.");
    applyMealRecipe(false);
    $("meal-editor-status").textContent=""; $("meal-save").disabled=false;
  } catch(e) { if(dlg.open&&editingMeal===m) $("meal-editor-status").textContent=e.message; }
}
function applyMealRecipe(resetServings) {
  const recipe=mealRecipeOptions.find(r=>r.id===$("meal-recipe").value);
  $("meal-custom-label").hidden=!!recipe;
  $("meal-custom").required=!recipe;
  if(resetServings) $("meal-servings").value=recipe?.servings??"";
  $("meal-serving-note").textContent=recipe?(recipe.servings?
    "Original recipe: "+recipe.servings+" servings. Grocery quantities are scaled from this recipe.":
    "Original servings are unknown. Grocery quantities remain unscaled."):"Custom meals have no automatic ingredients.";
}
async function saveMeal(e) {
  e.preventDefault(); const btn=$("meal-save");btn.disabled=true;
  try {
    const servings=$("meal-servings").value;
    const meal={date:$("meal-date").value,slot:$("meal-slot").value,recipeId:$("meal-recipe").value,
      title:$("meal-custom").value,servings:servings?Number(servings):null,notes:$("meal-notes").value};
    await mealPost("/api/meals/save",{id:editingMeal.id||null,meal});
    $("meal-editor").close();
    if(planWeek&&(meal.date<planWeek||meal.date>=shiftDate(planWeek,7))) {
      const difference=Math.round((localDate(meal.date)-localDate(planWeek))/86400000);
      planWeek=shiftDate(planWeek,Math.floor(difference/7)*7);
    }
    if(activeView==="meals") await loadMeals();
    if(activeView==="groceries") await loadGroceries();
    loadCalendar(true);
  } catch(e) {$("meal-editor-status").textContent=e.message;}
  finally {btn.disabled=false;}
}
async function openMealDetail(id) {
  const dlg=$("meal-detail"), seq=++mealDetailSeq; currentMeal=null;
  $("meal-detail-title").textContent="Meal"; $("meal-detail-when").textContent="";
  $("meal-detail-notes").textContent=""; $("meal-detail-status").textContent="Loading…";
  for(const button of ["meal-cook","meal-edit","meal-delete"]) $(button).hidden=true;
  dlg.showModal();
  try {
    const m=await requestJSON("/api/meals/detail?id="+encodeURIComponent(id));
    if(!dlg.open||seq!==mealDetailSeq) return;
    currentMeal=m; $("meal-detail-title").textContent=m.title;
    $("meal-detail-when").textContent=localDate(m.date).toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"})+" · "+m.slot+(m.servings?" · "+m.servings+" servings":"");
    $("meal-detail-notes").textContent=m.notes||"";
    $("meal-detail-status").textContent="";
    $("meal-cook").hidden=!m.recipe; $("meal-edit").hidden=false; $("meal-delete").hidden=false;
  } catch(e) {if(seq===mealDetailSeq) $("meal-detail-status").textContent=e.message;}
}
async function deleteMeal() {
  if(!currentMeal||!confirm("Remove this planned meal?")) return;
  const btn=$("meal-delete");btn.disabled=true;
  try {
    await mealPost("/api/meals/delete",{id:currentMeal.id});
    $("meal-detail").close();
    if(activeView==="meals") await loadMeals();
    if(activeView==="groceries") await loadGroceries();
    loadCalendar(true);
  } catch(e) {$("meal-detail-status").textContent=e.message;}
  finally {btn.disabled=false;}
}
async function loadGroceries(version=viewVersion,quiet=false) {
  const week=planWeek, seq=++groceryLoadSeq;
  if(!sessionInfo.authenticated) {
    $("grocery-tools").hidden=true; $("grocery-meals-open").hidden=true;
    $("grocery-status").textContent="Enable household sign-in to use shared groceries.";return;
  }
  if(!quiet) { $("grocery-status").textContent="Loading groceries…"; $("grocery-items").hidden=true; $("grocery-add-form").hidden=true; }
  groceryLoading=true;
  try {
    const data=await requestJSON("/api/groceries"+weekQuery());
    if(seq!==groceryLoadSeq||version!==viewVersion||week!==planWeek||activeView!=="groceries"||groceryBusy) return;
    const changed=JSON.stringify(groceryData)!==JSON.stringify(data);
    planWeek=data.week; planCurrentWeek=data.currentWeek; groceryData=data;
    $("grocery-tools").hidden=false; $("grocery-meals-open").hidden=false; $("grocery-items").hidden=false; $("grocery-add-form").hidden=false;
    $("grocery-status").textContent="";
    $("grocery-week-label").textContent=weekLabel(planWeek);
    if(changed||!quiet) renderGroceries();
  } catch(e) {if(seq===groceryLoadSeq&&version===viewVersion&&week===planWeek) $("grocery-status").textContent=e.message;}
  finally {if(seq===groceryLoadSeq) groceryLoading=false;}
}
function renderGroceries() {
  const list=$("grocery-items");list.replaceChildren();
  const items=groceryData.items;
  const needed=items.filter(x=>x.state==="needed").length, checked=items.filter(x=>x.state==="checked").length;
  $("grocery-summary").textContent=needed+" to buy · "+checked+" checked off";
  if(!items.length) list.append(el("p",null,"No ingredients yet. Plan meals or add a grocery item."));
  for(const [state,title] of [["needed","To buy"],["checked","Purchased"],["pantry","Already have"]]) {
    const groupItems=items.filter(x=>x.state===state);
    if(!groupItems.length) continue;
    const section=el("section","grocery-group"); section.append(el("h2",null,title+" ("+groupItems.length+")"));
    for(const item of groupItems) {
      const row=el("div","grocery-row");
      const label=el("label","grocery-check");
      const checkbox=el("input"); checkbox.type="checkbox";checkbox.checked=state==="checked";
      checkbox.setAttribute("aria-label","Mark "+item.text+" "+(state==="checked"?"needed":"purchased"));
      checkbox.onchange=()=>changeGrocery({action:"state",id:item.id,state:checkbox.checked?"checked":"needed"});
      const info=el("div","grocery-info");
      info.append(el("strong",null,item.text));
      if(item.review) info.append(el("small","grocery-review","Review quantity"));
      if(item.sources.length) info.append(el("small",null,[...new Set(item.sources.map(s=>s.title))].join(" · ")));
      else info.append(el("small",null,"Manual item"));
      label.append(checkbox,info);row.append(label);
      const pantry=el("button","secondary",state==="pantry"?"Need":"Have it");pantry.type="button";
      pantry.onclick=()=>changeGrocery({action:"state",id:item.id,state:state==="pantry"?"needed":"pantry"});
      row.append(pantry);
      if(item.manual) {
        const remove=el("button","secondary","Remove");remove.type="button";
        remove.onclick=()=>changeGrocery({action:"delete",id:item.id});row.append(remove);
      }
      section.append(row);
    }
    list.append(section);
  }
  $("grocery-warnings").hidden=!groceryData.warnings.length;
  $("grocery-warning-list").replaceChildren(...groceryData.warnings.map(w=>el("li",null,w)));
}
async function changeGrocery(data) {
  if(groceryBusy||!planWeek) return;
  const week=planWeek, version=viewVersion;
  groceryBusy=true; groceryLoadSeq++; groceryLoading=false; $("grocery-add-button").disabled=true;
  $("grocery-items").querySelectorAll("button,input").forEach(x=>x.disabled=true);
  try {
    const result=await mealPost("/api/groceries",{...data,week});
    if(activeView==="groceries"&&week===planWeek&&version===viewVersion) {
      groceryData=result; $("grocery-status").textContent="";
      if(data.action==="add") $("grocery-add").value="";
      renderGroceries();
    }
  } catch(e) {
    if(activeView==="groceries"&&week===planWeek&&version===viewVersion) {
      $("grocery-status").textContent=e.message;
      if(groceryData) renderGroceries();
    }
  } finally {
    groceryBusy=false; $("grocery-add-button").disabled=false;
    $("grocery-items").querySelectorAll("button,input").forEach(x=>x.disabled=false);
    if(activeView==="groceries"&&(week!==planWeek||version!==viewVersion)) loadGroceries();
  }
}
