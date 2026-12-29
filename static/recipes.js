let recipes = [], editingRecipe = null, currentRecipe = null, recipePhoto = "", recipeImportMode = "web";
let aiEnabled = false, socialPreview = null, recipeScanUrl = "";
const recipePost = (path, body) => requestJSON("/api/recipes/" + path, {method:"POST",headers:writeHeaders(),body:JSON.stringify(body)});
const recipeImage = name => "/api/recipes/photo/" + name;
const splitLines = value => value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);

function initRecipes() {
  $("recipe-new").onclick = () => openRecipeEditor({});
  $("recipe-web").onclick = () => openRecipeImport("web");
  $("recipe-video").onclick = () => openRecipeImport("ai");
  $("recipe-scan").onclick = () => openRecipeImport("scan");
  $("recipe-scan-take").onclick=()=>$("recipe-scan-camera").click();
  $("recipe-scan-choose").onclick=()=>$("recipe-scan-file").click();
  for(const id of ["recipe-scan-camera","recipe-scan-file"]) $(id).onchange=()=>chooseRecipeScan(id);
  $("recipe-import").addEventListener("close",clearRecipeScan);
  $("recipe-transcript-retry").onclick=()=>{
    const text=$("recipe-import-extracted").value.trim();
    if(!text)return;
    $("recipe-video-file").value="";
    $("recipe-transcript").value=text;
    $("recipe-import-form").requestSubmit();
  };
  ["recipe-search","recipe-category","recipe-favorites"].forEach(id => $(id).addEventListener("input", renderRecipes));
  $("recipe-cancel").onclick = () => $("recipe-editor").close();
  $("recipe-remove-photo").onclick = () => { recipePhoto=""; $("recipe-photo").value=""; showRecipePhoto(); };
  $("recipe-form").onsubmit = saveRecipe;
  $("recipe-import-form").onsubmit = importRecipe;
  $("recipe-linked-import").onclick = importLinkedRecipe;
  $("recipe-social-back").onclick = () => {
    const value = socialPreview?.source || "";
    $("recipe-import").close(); openRecipeImport("web",value);
  };
  $("recipe-social-manual").onclick = () => {
    if (!socialPreview) return;
    const draft={title:socialPreview.title||"",video_source:socialPreview.source,
      notes:$("recipe-social-text").value.slice(0,4000)};
    $("recipe-import").close(); openRecipeEditor(draft);
    $("recipe-editor-status").textContent="Add ingredients and directions from the original video.";
  };
  $("recipe-import").addEventListener("cancel",e=>{if($("recipe-import-cancel").disabled)e.preventDefault();});
  $("recipe-import-cancel").onclick = () => $("recipe-import").close();
  $("recipe-detail-close").onclick = () => $("recipe-detail").close();
  $("recipe-grocery").onclick = () => openRecipeGrocery(currentRecipe);
  $("recipe-grocery-cancel").onclick = () => $("recipe-grocery-dialog").close();
  $("recipe-grocery-dialog").addEventListener("cancel",e=>{if($("recipe-grocery-cancel").disabled) e.preventDefault();});
  $("recipe-grocery-all").onclick=()=>setRecipeIngredientSelection(true);
  $("recipe-grocery-none").onclick=()=>setRecipeIngredientSelection(false);
  $("recipe-grocery-form").onsubmit=addRecipeGroceries;
  $("recipe-plan").onclick = () => {
    const recipe=currentRecipe, count=$("recipe-detail-body").querySelector("input[type=number]");
    const servings=count&&Number.isInteger(count.valueAsNumber)&&count.valueAsNumber>=1&&count.valueAsNumber<=1000?count.valueAsNumber:recipe.servings;
    $("recipe-detail").close();
    selectView("meals"); openMealEditor({recipeId:recipe.id,recipe,servings});
  };
  $("recipe-edit").onclick = () => { $("recipe-detail").close(); openRecipeEditor(currentRecipe); };
  $("recipe-delete").onclick = async () => {
    if (!confirm("Delete this recipe?")) return;
    try { await recipePost("delete",{id:currentRecipe.id}); $("recipe-detail").close(); await loadRecipes(); }
    catch(e) { alert(e.message); }
  };
}
async function loadRecipes(version=viewVersion) {
  $("recipe-tools").hidden=true; $("recipe-new").hidden=true;
  if (!sessionInfo.authenticated) { $("recipe-status").textContent="Enable household sign-in to use the recipe library."; return; }
  $("recipe-status").textContent="Loading recipes…";
  try {
    const data=await requestJSON("/api/recipes");
    if (version!==viewVersion) return;
    recipes=data.recipes; aiEnabled=data.aiEnabled;
    $("recipe-tools").hidden=false; $("recipe-new").hidden=false;
    $("recipe-status").textContent="";
    const select=$("recipe-category"), previous=select.value;
    select.replaceChildren(new Option("All categories",""));
    [...new Set(recipes.map(r=>r.category).filter(Boolean))].sort().forEach(c=>select.add(new Option(c,c)));
    select.value=[...select.options].some(o=>o.value===previous)?previous:"";
    renderRecipes();
    if(location.hash.startsWith("#recipe-import=")) {
      const shared=new URLSearchParams(location.hash.slice(1)).get("recipe-import")||"";
      history.replaceState(null,"",location.pathname+location.search);
      openRecipeImport("web",shared.slice(0,2000));
    }
  } catch(e) { if(version===viewVersion) $("recipe-status").textContent=e.message; }
}
function renderRecipes() {
  const term=$("recipe-search").value.trim().toLowerCase(), category=$("recipe-category").value;
  const results=recipes.filter(r=>(!category||r.category===category)&&(!$("recipe-favorites").checked||r.favorite)&&
    [r.title,r.category,...r.ingredients].join(" ").toLowerCase().includes(term));
  const list=$("recipe-list"); list.replaceChildren();
  if(!results.length) { list.append(el("p",null,recipes.length?"No matching recipes.":"Your recipe library is empty. Add a recipe or import one.")); return; }
  for(const r of results) {
    const button=el("button","recipe-card"); button.type="button"; button.onclick=()=>openRecipeDetail(r);
    if(r.photo) { const img=el("img"); img.src=recipeImage(r.photo); img.alt=""; img.loading="lazy"; button.append(img); }
    else button.append(el("div","recipe-placeholder","🍴"));
    const info=el("div","recipe-card-info");
    info.append(el("strong",null,r.title+(r.favorite?" ★":"")));
    info.append(el("span",null,[r.category,r.duration,r.servings?r.servings+" servings":""].filter(Boolean).join(" · ")));
    button.append(info); list.append(button);
  }
}
function showRecipePhoto() {
  $("recipe-photo-preview").hidden=!recipePhoto; $("recipe-remove-photo").hidden=!recipePhoto;
  if(recipePhoto) $("recipe-photo-preview").src=recipeImage(recipePhoto);
  else $("recipe-photo-preview").removeAttribute("src");
}
function openRecipeEditor(r, transcript="") {
  $("recipe-editor-evidence").hidden=!transcript;
  $("recipe-editor-evidence").open=false;
  $("recipe-editor-transcript").value=transcript;
  editingRecipe=r.id||null; recipePhoto=r.photo||"";
  $("recipe-editor-heading").textContent=editingRecipe?"Edit recipe":"New recipe";
  const fields={title:r.title, "edit-category":r.category, servings:r.servings, duration:r.duration,
    ingredients:(r.ingredients||[]).join("\n"), steps:(r.steps||[]).join("\n"), notes:r.notes, source:r.source, "video-source":r.video_source};
  for(const [key,val] of Object.entries(fields)) $("recipe-"+key).value=val??"";
  $("recipe-edit-favorite").checked=!!r.favorite;
  $("recipe-photo").value=""; showRecipePhoto(); $("recipe-editor-status").textContent="";
  $("recipe-editor").showModal();
}
async function saveRecipe(e) {
  e.preventDefault(); const save=$("recipe-save"); save.disabled=true;
  try {
    const file=$("recipe-photo").files[0];
    if(file) {
      const result=await requestJSON("/api/recipes/photo",{method:"POST",headers:{...writeHeaders(false),"Content-Type":file.type||"application/octet-stream"},body:file});
      recipePhoto=result.photo; $("recipe-photo").value=""; showRecipePhoto();
    }
    const recipe={title:$("recipe-title").value, category:$("recipe-edit-category").value,
      servings:$("recipe-servings").value?Number($("recipe-servings").value):null,duration:$("recipe-duration").value,
      ingredients:splitLines($("recipe-ingredients").value),steps:splitLines($("recipe-steps").value),
      notes:$("recipe-notes").value,source:$("recipe-source").value,video_source:$("recipe-video-source").value,photo:recipePhoto,favorite:$("recipe-edit-favorite").checked};
    await recipePost("save",{id:editingRecipe,recipe}); $("recipe-editor").close(); await loadRecipes();
  } catch(e) { $("recipe-editor-status").textContent=e.message; }
  finally {save.disabled=false;}
}
function clearRecipeScan() {
  if(recipeScanUrl) URL.revokeObjectURL(recipeScanUrl);
  recipeScanUrl="";
  $("recipe-scan-preview").hidden=true;
  $("recipe-scan-preview").removeAttribute("src");
  $("recipe-scan-camera").value="";
  $("recipe-scan-file").value="";
}
function chooseRecipeScan(id) {
  const file=$(id).files[0];
  if(!file)return;
  $(id==="recipe-scan-camera"?"recipe-scan-file":"recipe-scan-camera").value="";
  if(recipeScanUrl) URL.revokeObjectURL(recipeScanUrl);
  recipeScanUrl="";
  $("recipe-scan-preview").hidden=true;
  $("recipe-scan-preview").removeAttribute("src");
  if(file.size>25*1024*1024 || (file.type&&!["image/jpeg","image/png","image/webp"].includes(file.type))) {
    $(id).value="";
    $("recipe-import-status").textContent="Choose a JPEG, PNG or WebP image under 25 MiB.";
    return;
  }
  recipeScanUrl=URL.createObjectURL(file);
  $("recipe-scan-preview").src=recipeScanUrl;
  $("recipe-scan-preview").hidden=false;
  $("recipe-import-status").textContent="Photo ready to scan.";
}
function openRecipeImport(mode, url="") {
  socialPreview=null;
  clearRecipeScan();
  $("recipe-import-evidence").hidden=true;
  $("recipe-import-evidence").open=false;
  $("recipe-import-progress").hidden=true;
  recipeImportMode=mode; $("recipe-import-form").reset();
  $("recipe-url-fields").hidden=mode!=="web"; $("recipe-ai-fields").hidden=mode!=="ai"; $("recipe-social-fields").hidden=true; $("recipe-scan-fields").hidden=mode!=="scan";
  $("recipe-url").value=url;
  $("recipe-import-heading").textContent=mode==="web"?"Import from a link":mode==="scan"?"Scan recipe photo":"Import from video or captions";
  $("recipe-import-status").textContent=mode!=="web"&&!aiEnabled?"Local AI is not configured. See server setup instructions.":"";
  $("recipe-import-submit").textContent=mode==="web"?"Read link":"Extract recipe";
  $("recipe-import-submit").disabled=mode!=="web"&&!aiEnabled;
  $("recipe-import").showModal();
}
function showSocialPreview(preview) {
  socialPreview=preview; recipeImportMode="social";
  $("recipe-url-fields").hidden=true; $("recipe-ai-fields").hidden=true; $("recipe-scan-fields").hidden=true; $("recipe-social-fields").hidden=false;
  $("recipe-social-title").textContent=preview.title||preview.platform+" video";
  $("recipe-social-author").textContent=[preview.platform,preview.author].filter(Boolean).join(" · ");
  $("recipe-social-original").href=preview.source;
  $("recipe-social-warning").textContent=preview.warning||"";
  $("recipe-social-text").value=preview.description||"";
  $("recipe-linked-select").replaceChildren(...preview.links.map(url=>new Option(url,url)));
  $("recipe-social-links").hidden=!preview.links.length;
  $("recipe-import-submit").textContent="Extract recipe with local AI";
  $("recipe-import-status").textContent=aiEnabled?"Choose a linked recipe, or extract from the description and captions.":"Local AI is not configured. You can still import a linked recipe or enter one manually.";
}
function importBusy(busy) {
  $("recipe-import-cancel").disabled=busy;
  $("recipe-import-progress").hidden=!busy;
  for(const id of ["recipe-scan-take","recipe-scan-choose","recipe-scan-camera","recipe-scan-file","recipe-video-file","recipe-transcript","recipe-import-extracted","recipe-transcript-retry","recipe-social-text","recipe-linked-select","recipe-url"]) $(id).disabled=busy;
  $("recipe-linked-import").disabled=busy;
  $("recipe-social-manual").disabled=busy;
  $("recipe-social-back").disabled=busy;
  $("recipe-import-submit").disabled=busy||(recipeImportMode!=="web"&&!aiEnabled);
}
function reviewImported(draft, transcript="") {
  $("recipe-import").close(); openRecipeEditor(draft,transcript);
  $("recipe-editor-status").textContent=(!draft.title||!draft.ingredients?.length||!draft.steps?.length)?"Partial recipe — add missing details before saving.":"Imported draft — review quantities and instructions before saving.";
}
async function waitForRecipeJob(job) {
  $("recipe-import-status").textContent="Extracting recipe locally. This can take several minutes…";
  while(true) {
    await new Promise(resolve=>setTimeout(resolve,2000));
    const result=await requestJSON("/api/recipes/job?id="+encodeURIComponent(job.id));
    if(result.stage) $("recipe-import-status").textContent=result.stage+"…";
    if(result.transcript) {
      $("recipe-import-evidence").hidden=false;
      $("recipe-import-extracted").value=result.transcript;
    }
    if(result.state==="error") {
      if(result.transcript) $("recipe-import-evidence").open=true;
      throw new Error(result.error);
    }
    if(result.state==="done") return result;
  }
}
async function importLinkedRecipe() {
  const url=$("recipe-linked-select").value;
  if(!url||!socialPreview) return;
  importBusy(true);
  $("recipe-import-status").textContent="Reading linked recipe…";
  try {
    const draft=await recipePost("import",{url});
    draft.video_source=socialPreview.source;
    reviewImported(draft);
  } catch(e) { $("recipe-import-status").textContent=e.message+" Try another link or add captions."; }
  finally {importBusy(false);}
}
async function importRecipe(e) {
  e.preventDefault();
  const status=$("recipe-import-status"); importBusy(true);
  $("recipe-import-evidence").hidden=true; $("recipe-import-extracted").value="";
  try {
    let draft, extracted="";
    if(recipeImportMode==="web") {
      status.textContent="Reading link…";
      const result=await recipePost("link",{url:$("recipe-url").value});
      if(result.kind==="social") {showSocialPreview(result); return;}
      draft=result.recipe;
    } else if(recipeImportMode==="social") {
      const text=$("recipe-social-text").value.trim();
      if(!text) throw new Error("Paste a recipe description or transcript first.");
      const transcript=(socialPreview.title?"Video title: "+socialPreview.title+"\n":"")+text;
      const job=await recipePost("transcript",{transcript,video_source:socialPreview.source});
      ({recipe:draft,transcript:extracted=""}=await waitForRecipeJob(job));
    } else if(recipeImportMode==="scan") {
      const file=$("recipe-scan-camera").files[0]||$("recipe-scan-file").files[0];
      if(!file) throw new Error("Take or choose a recipe photo.");
      status.textContent="Uploading recipe photo…";
      const job=await requestJSON("/api/recipes/scan",{method:"POST",headers:{...writeHeaders(false),"Content-Type":file.type||"application/octet-stream"},body:file});
      ({recipe:draft,transcript:extracted=""}=await waitForRecipeJob(job));
    } else {
      const file=$("recipe-video-file").files[0], transcript=$("recipe-transcript").value.trim();
      if(!file&&!transcript) throw new Error("Choose a video or enter captions.");
      if(file&&transcript) throw new Error("Choose either video or captions for this import.");
      status.textContent=file?"Uploading video…":"Starting local AI…";
      const job=file?await requestJSON("/api/recipes/video",{method:"POST",headers:{...writeHeaders(false),"Content-Type":file.type||"application/octet-stream"},body:file}):await recipePost("transcript",{transcript});
      ({recipe:draft,transcript:extracted=""}=await waitForRecipeJob(job));
    }
    reviewImported(draft,extracted);
  } catch(e) { status.textContent=e.message; }
  finally {importBusy(false);}
}
// Scale only leading quantities with recognizable units; preserve ambiguous text verbatim.
function scaledIngredient(line, factor) {
  if(factor===1) return line;
  const m=line.match(/^(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:\.\d+)?)\s+(?=(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|g|kg|mg|oz|lbs?|pounds?|ml|l|cloves?|pinch(?:es)?|eggs?|stalks?|slices?|cans?)\b)/i);
  if(!m) return line;
  const number=m[1].split(" ").reduce((n,x)=>{const [a,b]=x.split("/").map(Number);return n+(b?a/b:a);},0);
  return Number((number*factor).toFixed(3))+" "+line.slice(m[0].length);
}
function openRecipeDetail(r, options={}) {
  currentRecipe=r;
  $("recipe-plan").hidden=!!options.readOnly;
  $("recipe-cook").hidden=!r.steps?.length;
  $("recipe-grocery").hidden=!!options.readOnly || !r.id || !r.ingredients?.length;
  $("recipe-edit").hidden=!!options.readOnly;
  $("recipe-delete").hidden=!!options.readOnly; const body=$("recipe-detail-body"); body.replaceChildren(el("h2",null,r.title));
  if(r.photo) {const img=el("img","recipe-detail-photo");img.src=recipeImage(r.photo);img.alt=r.title;body.append(img);}
  if(r.duration) body.append(el("p",null,r.duration));
  const ingredients=el("ul","recipe-ingredients-list"), render=(factor=1)=>{ingredients.replaceChildren();r.ingredients.forEach(x=>ingredients.append(el("li",null,scaledIngredient(x,factor))));};
  if(options.readOnly) {
    if(options.servings) body.append(el("p",null,"Planned servings: "+options.servings));
    if(!r.servings) body.append(el("p",null,"Original servings are unknown; quantities are not scaled."));
    else if(options.servings&&options.servings!==r.servings) body.append(el("p",null,"Quantities are scaled when recognizable. Review ambiguous ingredients; directions remain unchanged."));
  } else if(r.servings) {
    const label=el("label",null,"Servings "), count=el("input");count.type="number";count.min=1;count.max=1000;count.value=options.servings||r.servings;
    count.oninput=()=>{if(count.valueAsNumber>=1&&count.valueAsNumber<=1000) render(count.valueAsNumber/r.servings);};
    label.append(count);body.append(label,el("p",null,"Recognized quantities scale; other quantities and directions stay unchanged."));
  }
  body.append(el("h3",null,"Ingredients"),ingredients);
  if(options.readOnly&&Array.isArray(options.ingredients)) options.ingredients.forEach(x=>ingredients.append(el("li",null,x)));
  else render(r.servings&&options.servings?options.servings/r.servings:1);
  const steps=el("ol","recipe-cooking-steps");r.steps.forEach(step=>{const li=el("li");const label=el("label","check-line");const check=el("input");check.type="checkbox";label.append(check,el("span",null,step));li.append(label);steps.append(li);});
  body.append(el("h3",null,"Cooking steps"),steps);
  if(r.notes) body.append(el("h3",null,"Notes"),el("p","recipe-notes",r.notes));
  const sources=el("div","recipe-actions");
  for(const [url,title] of [[r.source,"Original recipe"],[r.video_source,"Original video"]]) {
    if(url) { const link=el("a",null,title);link.href=url;link.target="_blank";link.rel="noopener noreferrer";sources.append(link); }
  }
  body.append(sources);
  $("recipe-cook").onclick=()=>{
    const snapshot=[...ingredients.children].map(x=>x.textContent);
    $("recipe-detail").close();openGuidedCooking(r,snapshot);
  };
  $("recipe-detail").showModal();
}


let groceryRecipe = null;
function setRecipeIngredientSelection(selected) {
  $("recipe-grocery-items").querySelectorAll("input[type=checkbox]").forEach(x=>x.checked=selected);
}
async function openRecipeGrocery(recipe) {
  groceryRecipe=recipe;
  const count=$("recipe-detail-body").querySelector("input[type=number]");
  $("recipe-grocery-servings").value=count?.value || recipe.servings || "";
  $("recipe-grocery-servings").disabled=!recipe.servings;
  $("recipe-grocery-title").textContent="Shop ingredients · "+recipe.title;
  $("recipe-grocery-note").textContent=recipe.servings
    ? "Select ingredients. Original amounts are shown; recognized quantities scale to the selected servings."
    : "Original servings are unknown; ingredients will be added as written.";
  const list=$("recipe-grocery-items");
  list.replaceChildren();
  recipe.ingredients.forEach((ingredient,i)=>{
    const label=el("label","check-line"), input=el("input");
    input.type="checkbox";input.checked=true;input.value=i;
    label.append(input,el("span",null,ingredient));list.append(label);
  });
  $("recipe-grocery-week").replaceChildren();
  $("recipe-grocery-status").textContent="Loading shopping weeks…";
  $("recipe-grocery-save").disabled=true;
  $("recipe-detail").close();
  $("recipe-grocery-dialog").showModal();
  try {
    const data=await requestJSON("/api/groceries"+weekQuery());
    const weeks=[data.currentWeek,shiftDate(data.currentWeek,7),shiftDate(data.currentWeek,14),shiftDate(data.currentWeek,21)];
    if(!weeks.includes(data.week)) weeks.push(data.week);
    $("recipe-grocery-week").replaceChildren(...weeks.map(w=>new Option(weekLabel(w),w)));
    $("recipe-grocery-week").value=data.week;
    $("recipe-grocery-status").textContent="";
    $("recipe-grocery-save").disabled=false;
  } catch(e) { $("recipe-grocery-status").textContent=e.message; }
}
async function addRecipeGroceries(event) {
  event.preventDefault();
  const indices=[...$("recipe-grocery-items").querySelectorAll("input:checked")].map(x=>Number(x.value));
  if(!indices.length) { $("recipe-grocery-status").textContent="Choose at least one ingredient.";return; }
  const week=$("recipe-grocery-week").value;
  const servings=$("recipe-grocery-servings").value?Number($("recipe-grocery-servings").value):null;
  $("recipe-grocery-save").disabled=true;
  $("recipe-grocery-cancel").disabled=true;
  try {
    await mealPost("/api/groceries",{week,action:"add_recipe",recipeId:groceryRecipe.id,indices,servings});
    $("recipe-grocery-dialog").close();
    planWeek=week;
    selectView("groceries");
  } catch(e) { $("recipe-grocery-status").textContent=e.message; }
  finally { $("recipe-grocery-save").disabled=false; $("recipe-grocery-cancel").disabled=false; }
}
