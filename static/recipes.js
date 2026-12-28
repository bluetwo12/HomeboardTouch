let recipes = [], editingRecipe = null, currentRecipe = null, recipePhoto = "", recipeImportMode = "web";
let aiEnabled = false;
const recipePost = (path, body) => requestJSON("/api/recipes/" + path, {method:"POST",headers:writeHeaders(),body:JSON.stringify(body)});
const recipeImage = name => "/api/recipes/photo/" + name;
const splitLines = value => value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);

function initRecipes() {
  $("recipe-new").onclick = () => openRecipeEditor({});
  $("recipe-web").onclick = () => openRecipeImport("web");
  $("recipe-video").onclick = () => openRecipeImport("ai");
  ["recipe-search","recipe-category","recipe-favorites"].forEach(id => $(id).addEventListener("input", renderRecipes));
  $("recipe-cancel").onclick = () => $("recipe-editor").close();
  $("recipe-remove-photo").onclick = () => { recipePhoto=""; $("recipe-photo").value=""; showRecipePhoto(); };
  $("recipe-form").onsubmit = saveRecipe;
  $("recipe-import-form").onsubmit = importRecipe;
  $("recipe-import").addEventListener("cancel",e=>{if($("recipe-import-cancel").disabled)e.preventDefault();});
  $("recipe-import-cancel").onclick = () => $("recipe-import").close();
  $("recipe-detail-close").onclick = () => $("recipe-detail").close();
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
function openRecipeEditor(r) {
  editingRecipe=r.id||null; recipePhoto=r.photo||"";
  $("recipe-editor-heading").textContent=editingRecipe?"Edit recipe":"New recipe";
  const fields={title:r.title, "edit-category":r.category, servings:r.servings, duration:r.duration,
    ingredients:(r.ingredients||[]).join("\n"), steps:(r.steps||[]).join("\n"), notes:r.notes, source:r.source};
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
      notes:$("recipe-notes").value,source:$("recipe-source").value,photo:recipePhoto,favorite:$("recipe-edit-favorite").checked};
    await recipePost("save",{id:editingRecipe,recipe}); $("recipe-editor").close(); await loadRecipes();
  } catch(e) { $("recipe-editor-status").textContent=e.message; }
  finally {save.disabled=false;}
}
function openRecipeImport(mode) {
  recipeImportMode=mode; $("recipe-import-form").reset();
  $("recipe-url-fields").hidden=mode!=="web"; $("recipe-ai-fields").hidden=mode!=="ai";
  $("recipe-import-heading").textContent=mode==="web"?"Import from a website":"Import from video or captions";
  $("recipe-import-status").textContent=mode==="ai"&&!aiEnabled?"Local AI is not configured. See server setup instructions.":"";
  $("recipe-import-submit").disabled=mode==="ai"&&!aiEnabled;
  $("recipe-import").showModal();
}
async function importRecipe(e) {
  e.preventDefault(); const btn=$("recipe-import-submit"), cancel=$("recipe-import-cancel"), status=$("recipe-import-status");
  btn.disabled=true; cancel.disabled=true;
  try {
    let draft;
    if(recipeImportMode==="web") {
      status.textContent="Reading webpage…"; draft=await recipePost("import",{url:$("recipe-url").value});
    } else {
      const file=$("recipe-video-file").files[0], transcript=$("recipe-transcript").value.trim();
      if(!file&&!transcript) throw new Error("Choose a video or enter captions.");
      if(file&&transcript) throw new Error("Choose either video or captions for this import.");
      status.textContent=file?"Uploading video…":"Starting local AI…";
      const job=file?await requestJSON("/api/recipes/video",{method:"POST",headers:{...writeHeaders(false),"Content-Type":file.type||"application/octet-stream"},body:file}):await recipePost("transcript",{transcript});
      status.textContent="Extracting recipe locally. This can take several minutes…";
      while(true) {
        await new Promise(resolve=>setTimeout(resolve,2000));
        const result=await requestJSON("/api/recipes/job?id="+encodeURIComponent(job.id));
        if(result.state==="error") throw new Error(result.error);
        if(result.state==="done") { draft=result.recipe; break; }
      }
    }
    $("recipe-import").close(); openRecipeEditor(draft); $("recipe-editor-status").textContent="Imported draft — review quantities and instructions before saving.";
  } catch(e) { status.textContent=e.message; }
  finally {btn.disabled=false; cancel.disabled=false;}
}
// Scale only leading quantities with recognizable units; preserve ambiguous text verbatim.
function scaledIngredient(line, factor) {
  if(factor===1) return line;
  const m=line.match(/^(\d+\s+\d+\/\d+|\d+\/\d+|\d+(?:\.\d+)?)\s+(?=(?:cups?|tbsp|tsp|tablespoons?|teaspoons?|g|kg|mg|oz|lbs?|pounds?|ml|l|cloves?|pinch(?:es)?|eggs?|stalks?|slices?|cans?)\b)/i);
  if(!m) return line;
  const number=m[1].split(" ").reduce((n,x)=>{const [a,b]=x.split("/").map(Number);return n+(b?a/b:a);},0);
  return Number((number*factor).toFixed(3))+" "+line.slice(m[0].length);
}
function openRecipeDetail(r) {
  currentRecipe=r; const body=$("recipe-detail-body"); body.replaceChildren(el("h2",null,r.title));
  if(r.photo) {const img=el("img","recipe-detail-photo");img.src=recipeImage(r.photo);img.alt=r.title;body.append(img);}
  if(r.duration) body.append(el("p",null,r.duration));
  const ingredients=el("ul","recipe-ingredients-list"), render=(factor=1)=>{ingredients.replaceChildren();r.ingredients.forEach(x=>ingredients.append(el("li",null,scaledIngredient(x,factor))));};
  if(r.servings) {
    const label=el("label",null,"Servings "), count=el("input");count.type="number";count.min=1;count.max=1000;count.value=r.servings;
    count.oninput=()=>{if(count.valueAsNumber>=1&&count.valueAsNumber<=1000) render(count.valueAsNumber/r.servings);};
    label.append(count);body.append(label,el("p",null,"Recognized quantities scale; other quantities and directions stay unchanged."));
  }
  body.append(el("h3",null,"Ingredients"),ingredients);render();
  const steps=el("ol","recipe-cooking-steps");r.steps.forEach(step=>{const li=el("li");const label=el("label","check-line");const check=el("input");check.type="checkbox";label.append(check,el("span",null,step));li.append(label);steps.append(li);});
  body.append(el("h3",null,"Cooking steps"),steps);
  if(r.notes) body.append(el("h3",null,"Notes"),el("p","recipe-notes",r.notes));
  if(r.source) { const link=el("a",null,"Original recipe");link.href=r.source;link.target="_blank";link.rel="noopener noreferrer";body.append(link); }
  $("recipe-detail").showModal();
}
