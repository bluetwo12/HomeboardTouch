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
  $("grocery-walmart").onclick=()=>openWalmartReview();
  $("grocery-scan").onclick=openGroceryScan;
  $("grocery-scan-take").onclick=()=>$("grocery-scan-camera").click();
  $("grocery-scan-choose").onclick=()=>$("grocery-scan-file").click();
  $("grocery-scan-camera").onchange=()=>pickGroceryPhoto("grocery-scan-camera");
  $("grocery-scan-file").onchange=()=>pickGroceryPhoto("grocery-scan-file");
  $("grocery-scan-run").onclick=scanGroceryPhoto;
  $("grocery-scan-form").onsubmit=saveScannedGroceries;
  $("grocery-scan-cancel").onclick=()=>$("grocery-scan-dialog").close();
  $("grocery-scan-dialog").addEventListener("close",clearGroceryPhoto);
  $("grocery-scan-dialog").addEventListener("cancel",e=>{if(groceryScanBusy)e.preventDefault();});
  $("walmart-close").onclick=()=>$("walmart-dialog").close();
  $("walmart-dialog").addEventListener("cancel",e=>{if($("walmart-prepare").disabled) e.preventDefault();});
  $("walmart-all").onclick=()=>selectWalmartItems(true);
  $("walmart-none").onclick=()=>selectWalmartItems(false);
  $("walmart-find").onclick=()=>findWalmartMatches();
  $("walmart-dialog").addEventListener("close",()=>{walmartSearchVersion++;walmartSearching=false;});
  $("walmart-form").onsubmit=prepareWalmartCart;
  $("walmart-items").addEventListener("input",invalidateWalmartCart);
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
    planWeek=data.week; planCurrentWeek=data.currentWeek; groceryData=data; groceryAiEnabled=!!data.aiEnabled;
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
  $("grocery-walmart").disabled=!needed;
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


let walmartWeek="",walmartSearchVersion=0,walmartSearching=false;
function setWalmartSearching(value) {
  walmartSearching=value;
  $("walmart-find").disabled=value;
  $("walmart-prepare").disabled=value;
  $("walmart-items").querySelectorAll(".walmart-lookup,.walmart-more,.walmart-edit-search,.walmart-query").forEach(b=>b.disabled=value);
}
function renderWalmartCandidates(row,expanded=false) {
  const products=row.walmartProducts||[];
  const select=row.querySelector(".walmart-candidates"),more=row.querySelector(".walmart-more"),note=row.querySelector(".walmart-search-status");
  const selected=select.value;
  const shown=products.slice(0,expanded?20:5);
  select.replaceChildren(new Option("Choose a product match", ""),...shown.map(p=>new Option(p.title,p.product)));
  if(shown.some(p=>p.product===selected))select.value=selected;
  select.hidden=!shown.length;
  more.hidden=shown.length>=products.length;
  more.textContent=`Show more (${products.length-shown.length})`;
  note.textContent=shown.length?`Showing ${shown.length} of ${products.length} matches. Choose a product and check the package count.`:"No matches found. Edit the search or enter a product link manually.";
}
async function findWalmartMatches(onlyRow=null) {
  if(walmartSearching||$("walmart-prepare").disabled)return;
  const version=walmartSearchVersion, week=walmartWeek;
  const rows=onlyRow?[onlyRow]:[...$("walmart-items").querySelectorAll(".walmart-row")].filter(row=>row.querySelector(".walmart-include").checked&&!row.querySelector(".walmart-product").value.trim());
  if(!rows.length){$("walmart-status").textContent="No selected groceries need product matches.";return;}
  invalidateWalmartCart();setWalmartSearching(true);
  const current=()=>version===walmartSearchVersion&&$("walmart-dialog").open;
  try {
    // Sequential requests keep the local search provider load low.
    for(const [index,row] of rows.entries()) {
      if(!current())return;
      const note=row.querySelector(".walmart-search-status"),select=row.querySelector(".walmart-candidates");
      note.textContent="Searching…";select.hidden=true;row.querySelector(".walmart-more").hidden=true;row.walmartProducts=[];
      $("walmart-status").textContent=`Finding products ${index+1} of ${rows.length}…`;
      try{
        const searchQuery=row.querySelector(".walmart-query").value.trim();
        if(!searchQuery)throw new Error("Enter product search terms.");
        const result=await mealPost("/api/groceries/walmart-search",{week,id:row.dataset.itemId,searchQuery});
        if(!current())return;
        row.walmartProducts=result.products.slice(0,20);
        renderWalmartCandidates(row);
      }catch(e){if(current())note.textContent=e.message;}
    }
    if(current())$("walmart-status").textContent="Search complete. Review the matches and package counts.";
  }finally{if(current())setWalmartSearching(false);}
}

function invalidateWalmartCart() {
  $("walmart-open").hidden=true;
  $("walmart-open").removeAttribute("href");
  $("walmart-status").textContent="";
}
function selectWalmartItems(selected) {
  $("walmart-items").querySelectorAll(".walmart-include").forEach(x=>x.checked=selected);
  invalidateWalmartCart();
}
function openWalmartReview(selectedIds=null) {
  const needed=groceryData?.items.filter(x=>x.state==="needed")||[];
  if(!needed.length) return;
  walmartWeek=planWeek;
  walmartSearchVersion++;
  const canSearch=!!groceryData.walmartSearchEnabled;
  $("walmart-find").hidden=!canSearch;
  $("walmart-search-note").hidden=!canSearch;
  invalidateWalmartCart();
  const list=$("walmart-items");
  list.replaceChildren();
  for(const item of needed) {
    const row=el("section","walmart-row"); row.dataset.itemId=item.id;
    const label=el("label","check-line"), include=el("input","walmart-include");
    include.type="checkbox"; include.checked=!selectedIds||selectedIds.has(item.id);
    label.append(include,el("strong",null,item.text));
    const link=el("a",null,"Find on Walmart");link.href="https://www.walmart.com/search?q="+encodeURIComponent(item.walmartQuery||item.text);link.target="_blank";link.rel="noopener noreferrer";
    const productLabel=el("label",null,"Walmart product URL or item ID");
    const product=el("input","walmart-product");product.type="text";product.maxLength=2000;product.placeholder="Paste a product link or ID";
    product.value=item.walmartMatch?.product||"";
    productLabel.append(product);
    const qtyLabel=el("label",null,"Packages"),qty=el("input","walmart-quantity");qty.type="number";qty.min=1;qty.max=99;qty.step=1;qty.value=item.walmartMatch?.quantity||1;qtyLabel.append(qty);
    const rememberLabel=el("label","check-line"), remember=el("input","walmart-remember");remember.type="checkbox";remember.checked=true;rememberLabel.append(remember,el("span",null,"Remember product for future lists"));
    const fields=el("div","walmart-fields");fields.append(productLabel,qtyLabel);
    const links=el("div","recipe-actions"); links.append(link);
    if(item.walmartMatch?.product) {
      const saved=el("a",null,"View saved product");saved.href="https://www.walmart.com/ip/"+encodeURIComponent(item.walmartMatch.product);saved.target="_blank";saved.rel="noopener noreferrer";links.append(saved);
    }
    if(canSearch){
      const lookup=el("button","secondary walmart-lookup",item.walmartMatch?.product?"Find alternatives":"Find matches");lookup.type="button";
      lookup.onclick=()=>findWalmartMatches(row);links.append(lookup);
      const edit=el("button","secondary walmart-edit-search","Edit search");edit.type="button";
      edit.onclick=()=>{const panel=row.querySelector(".walmart-query-panel");panel.hidden=!panel.hidden;edit.textContent=panel.hidden?"Edit search":"Hide search";if(!panel.hidden)panel.querySelector("input").focus();};
      links.append(edit);
    }
    row.append(label,links,fields,rememberLabel);
    if(canSearch){
      const queryPanel=el("div","walmart-query-panel");queryPanel.hidden=true;
      const queryLabel=el("label",null,"Product search terms"),query=el("input","walmart-query");query.type="text";query.maxLength=300;query.value=item.walmartQuery||item.text;
      queryLabel.append(query);
      const retry=el("button","secondary walmart-lookup","Search again");retry.type="button";retry.onclick=()=>findWalmartMatches(row);
      query.onkeydown=event=>{if(event.key==="Enter"){event.preventDefault();findWalmartMatches(row);}};
      queryPanel.append(queryLabel,retry);
      const select=el("select","walmart-candidates");select.hidden=true;select.setAttribute("aria-label","Suggested products for "+item.text);
      select.onchange=()=>{if(select.value){product.value=select.value;invalidateWalmartCart();}};
      const note=el("small","walmart-search-status");note.setAttribute("role","status");
      const more=el("button","secondary walmart-more","Show more");more.type="button";more.hidden=true;more.onclick=()=>renderWalmartCandidates(row,true);
      row.append(queryPanel,select,more,note);
    }
    if(item.walmartMatch?.quantityChanged) row.append(el("small",null,"Grocery amount changed. Check the package count."));
    list.append(row);
  }
  setWalmartSearching(false);
  $("walmart-dialog").showModal();
}
async function prepareWalmartCart(event) {
  event.preventDefault();if(walmartSearching)return;invalidateWalmartCart();
  const rows=[...$("walmart-items").querySelectorAll(".walmart-row")].filter(row=>row.querySelector(".walmart-include").checked);
  if(!rows.length) { $("walmart-status").textContent="Select at least one grocery.";return; }
  const products=rows.map(row=>({id:row.dataset.itemId,product:row.querySelector(".walmart-product").value.trim(),
    quantity:Number(row.querySelector(".walmart-quantity").value),remember:row.querySelector(".walmart-remember").checked}));
  if(products.some(x=>!x.product)) { $("walmart-status").textContent="Find and enter a Walmart product for each selected grocery.";return; }
  $("walmart-prepare").disabled=true; $("walmart-close").disabled=true; $("walmart-all").disabled=true; $("walmart-none").disabled=true;
  const controls=[...$("walmart-items").querySelectorAll("input,select,button")];controls.forEach(x=>x.disabled=true);
  $("walmart-find").disabled=true;
  try {
    const result=await mealPost("/api/groceries",{week:walmartWeek,action:"walmart",products});
    $("walmart-open").href=result.url;
    $("walmart-open").hidden=false;
    $("walmart-status").textContent=result.products+" products · "+result.packages+" packages ready to transfer. Review availability, prices and your existing cart on Walmart before checkout.";
  } catch(e) { $("walmart-status").textContent=e.message; }
  finally { $("walmart-prepare").disabled=false; $("walmart-close").disabled=false; $("walmart-all").disabled=false; $("walmart-none").disabled=false; $("walmart-find").disabled=false; controls.forEach(x=>x.disabled=false); }
}


let groceryAiEnabled=false, groceryScanWeek="", groceryScanFile=null, groceryPreviewUrl="", groceryScanBusy=false;
function clearGroceryPhoto() {
  if(groceryPreviewUrl) URL.revokeObjectURL(groceryPreviewUrl);
  groceryPreviewUrl="";groceryScanFile=null;
  $("grocery-scan-preview").removeAttribute("src");$("grocery-scan-preview").hidden=true;
  $("grocery-scan-camera").value="";$("grocery-scan-file").value="";
  $("grocery-scan-run").disabled=true;
}
function openGroceryScan() {
  clearGroceryPhoto();
  groceryScanWeek=planWeek;
  $("grocery-scan-week").textContent=weekLabel(groceryScanWeek);
  $("grocery-scan-photo-controls").hidden=!groceryAiEnabled;
  $("grocery-scan-status").textContent=groceryAiEnabled?"Choose a JPEG, PNG or WebP photo, or enter a list below.":"Local vision AI is not configured. You can still paste a shopping list.";
  $("grocery-scan-items").value="";
  $("grocery-scan-notes").textContent="";
  $("grocery-scan-dialog").showModal();
}
function pickGroceryPhoto(id) {
  const input=$(id), file=input.files[0];
  if(!file)return;
  if(groceryPreviewUrl)URL.revokeObjectURL(groceryPreviewUrl);
  groceryScanFile=null;$("grocery-scan-preview").hidden=true;$("grocery-scan-preview").removeAttribute("src");
  groceryPreviewUrl="";$("grocery-scan-run").disabled=true;
  if(file.size>25*1024*1024) { $("grocery-scan-status").textContent="Photo exceeds 25 MiB.";return; }
  if(file.type&&!["image/jpeg","image/png","image/webp"].includes(file.type)) {
    $("grocery-scan-status").textContent="Use JPEG, PNG or WebP (convert HEIC first).";return;
  }
  groceryScanFile=file;groceryPreviewUrl=URL.createObjectURL(file);
  $("grocery-scan-preview").src=groceryPreviewUrl;$("grocery-scan-preview").hidden=false;
  $("grocery-scan-run").disabled=false;
  $("grocery-scan-status").textContent="Photo selected.";
  $("grocery-scan-notes").textContent="";
}
function setGroceryScanBusy(busy) {
  groceryScanBusy=busy;
  for(const id of ["grocery-scan-take","grocery-scan-choose","grocery-scan-camera","grocery-scan-file","grocery-scan-items","grocery-scan-save","grocery-scan-shop","grocery-scan-cancel"]) $(id).disabled=busy;
  $("grocery-scan-run").disabled=busy||!groceryScanFile;
}
async function scanGroceryPhoto() {
  if(!groceryScanFile||groceryScanBusy)return;
  if($("grocery-scan-items").value.trim()&&!confirm("Replace the current draft with a new photo transcription?"))return;
  setGroceryScanBusy(true);
  $("grocery-scan-status").textContent="Reading list with local AI…";
  $("grocery-scan-notes").textContent="";
  try {
    const job=await requestJSON("/api/groceries/scan",{method:"POST",headers:{...writeHeaders(false),"Content-Type":groceryScanFile.type||"application/octet-stream"},body:groceryScanFile});
    while(true) {
      await new Promise(resolve=>setTimeout(resolve,2000));
      const result=await requestJSON("/api/groceries/job?id="+encodeURIComponent(job.id));
      if(result.state==="error")throw new Error(result.error);
      if(result.state==="done") {
        $("grocery-scan-items").value=result.grocery.items.join("\n");
        $("grocery-scan-notes").textContent=result.grocery.notes||"Check the transcription against the photo.";
        $("grocery-scan-status").textContent=result.grocery.items.length+" items found. Review before adding.";
        break;
      }
    }
  } catch(e) { $("grocery-scan-status").textContent=e.message; }
  finally {setGroceryScanBusy(false);}
}
async function saveScannedGroceries(event) {
  event.preventDefault();if(groceryScanBusy)return;
  const items=splitLines($("grocery-scan-items").value);
  if(!items.length||items.length>100||items.some(x=>x.length>300)){
    $("grocery-scan-status").textContent="Enter 1–100 items, at most 300 characters per line.";return;
  }
  const shop=event.submitter?.id==="grocery-scan-shop";
  setGroceryScanBusy(true);
  groceryBusy=true;groceryLoadSeq++;groceryLoading=false;
  try {
    const result=await mealPost("/api/groceries",{week:groceryScanWeek,action:"add_many",items});
    groceryData=result;
    $("grocery-scan-dialog").close();
    renderGroceries();
    $("grocery-status").textContent=items.length+" items added.";
    if(shop)openWalmartReview(new Set(result.addedIds));
  } catch(e) {$("grocery-scan-status").textContent=e.message;}
  finally {groceryBusy=false;setGroceryScanBusy(false);}
}
