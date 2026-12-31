// Navigation and preferences are deliberately independent of the legacy board.
let sessionInfo = {enabled:false,authenticated:false,csrf:null};
let activeView = "calendar";
let redirecting = false;
let viewVersion = 0;

function goToLogin() {
  if (redirecting) return;
  redirecting = true;
  const kiosk = new URLSearchParams(location.search).get("kiosk");
  location.replace("/login.html?" + new URLSearchParams({next: kiosk === "0" || kiosk === "1" ? "/?kiosk=" + kiosk : "/"}) + (location.hash.startsWith("#recipe-import=") ? location.hash : ""));
}

async function requestJSON(url, options={}) {
  const response = await fetch(url, {cache:"no-store",...options});
  if (response.status === 401) {
    goToLogin();
    throw new Error("Sign in required.");
  }
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "Request failed.");
  return data;
}

function writeHeaders(json=true) {
  const headers = {"X-Homeboard-Request":"1"};
  if (json) headers["Content-Type"] = "application/json";
  if (sessionInfo.csrf) headers["X-CSRF-Token"] = sessionInfo.csrf;
  return headers;
}

async function initHousehold() {
  sessionInfo = await requestJSON("/api/session");
  if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(console.warn);
  if (sessionInfo.enabled && !sessionInfo.authenticated) { goToLogin(); return false; }
  $("sign-out").hidden = !sessionInfo.authenticated;
  $("sign-out").addEventListener("click", async () => {
    try {
      stopCameraEmbed();
      clearDeviceMaintenance();
      disableWake();
      await requestJSON("/api/logout",{method:"POST",headers:writeHeaders()});
      goToLogin();
    } catch (e) { alert(e.message); }
  });
  document.querySelectorAll("#navigation [data-view]").forEach(button =>
    button.addEventListener("click", () => selectView(button.dataset.view)));
  $("photo-preview").addEventListener("click", startFrame);
  $("photo-upload-form").hidden = !sessionInfo.authenticated;
  $("photo-upload-form").addEventListener("submit", uploadPhotos);
  $("add-rule").addEventListener("click", () => addRule({emoji:"",keywords:[]}));
  $("setting-dim").addEventListener("input", showDim);
  ["setting-theme","setting-accent","setting-background-mode","setting-background","setting-weather-palette","setting-weather-intensity","setting-weather-speed","setting-weather-day-night","setting-frame-mode","setting-seasonal","setting-seasonal-decorations"].forEach(id =>
    $(id).addEventListener("change", previewAppearance));
  $("upload-background").addEventListener("click", uploadBackground);
  $("leif-art-upload").onclick=uploadLeifArt;
  $("leif-art-remove").onclick=removeLeifArt;
  $("settings-form").addEventListener("submit", saveSettings);
  initDialogDismissal();
  initGoogleEvents();
  initRecipes();
  initMeals();
  initFamily();
  initExtras();
  initWake();
  initCameraShortcut();
  initCameraKeyboard();
  initDeviceMaintenance();
  refreshGoogleStatus().catch(console.warn);
  const view = new URLSearchParams(location.search).get("view");
  selectView(location.hash.startsWith("#recipe-import=") || view === "recipes" ? "recipes" : view === "settings" ? "settings" : "calendar");
  return true;
}

function selectView(name) {
  if (!["calendar","agenda","recipes","meals","groceries","photos","family","settings","cameras"].includes(name)) return;
  if(name === "cameras" && !cameraShortcut) return;
  if(name !== "cameras") stopCameraEmbed();
  if(name !== "settings") clearDeviceMaintenance();
  activeView = name;
  const version = ++viewVersion;
  $("board").hidden = name !== "calendar";
  document.body.classList.toggle("weather-off-calendar",name !== "calendar");
  $("household-panel").hidden = name === "calendar";
  document.querySelectorAll(".household-view").forEach(panel => panel.hidden = panel.id !== name + "-view");
  document.querySelectorAll("#navigation [data-view]").forEach(button => {
    if (button.dataset.view === name) button.setAttribute("aria-current","page");
    else button.removeAttribute("aria-current");
  });
  window.scrollTo(0,0);
  $("household-panel").scrollTop = 0;
  resetIdle();
  if (name === "agenda") renderAgenda();
  if (name === "recipes") loadRecipes(version);
  if (name === "meals") loadMeals(version);
  if (name === "groceries") loadGroceries(version);
  if (name === "photos") loadPhotoGallery(version);
  if (name === "family") { if(familyData)renderFamily(); loadFamily(); }
  if (name === "settings") { loadSettings(version); loadGoogleSettings(version); loadDashboardLayout(version); }
}

function renderAgenda() {
  const target = $("agenda-list");
  if (activeView !== "agenda") return;
  if (!cal) { target.textContent = "Loading calendar…"; return; }
  const today = new Date();
  today.setHours(0,0,0,0);
  const events = cal.events.filter(familyCalendarMatch).map(ev => ({...ev,color:familyCalendarColor(ev),
    s:ev.startDate ? localDate(ev.startDate) : new Date(ev.start),
    e:ev.endDate ? localDate(ev.endDate) : new Date(ev.end)
  })).filter(ev => (ev.allDay ? ev.e > today : ev.e >= today)).sort((a,b)=>a.s-b.s);
  target.replaceChildren();
  if (!events.length) { target.textContent = "No upcoming events in the current calendar window."; return; }
  const groups = new Map();
  for (const ev of events) {
    const day = ev.s < today ? today : ev.s;
    const key = dateKey(day);
    if (!groups.has(key)) {
      const group = el("section","agenda-group");
      group.append(el("h2",null,day.toLocaleDateString(undefined,{weekday:"long",month:"long",day:"numeric"})));
      groups.set(key,group);
      target.append(group);
    }
    const button = eventButton(ev,"agenda-event");
    const dot = el("span","agenda-dot");
    dot.style.background = ev.color || "#a6d7bd";
    const timing = ev.allDay ? "All day" : fmtTime(ev.s);
    const label = eventLabel(ev) + (ev.calendar ? " · " + ev.calendar : "");
    button.append(dot,el("span","agenda-time",timing),el("span",null,label));
    groups.get(key).append(button);
  }
}

async function loadPhotoGallery(version=viewVersion) {
  $("photo-gallery").replaceChildren();
  $("photo-preview").hidden = !cfg.screensaver?.enabled;
  $("photo-status").textContent = "Loading photos…";
  if (!sessionInfo.authenticated && !cfg.screensaver?.enabled) {
    $("photo-status").textContent = "Enable the photo frame in settings to view local photos.";
    return;
  }
  try {
    const data = await requestJSON("/api/photos");
    if (version !== viewVersion) return;
    const list = data.photos || [];
    $("photo-status").textContent = list.length ? list.length + (list.length === 1 ? " photo" : " photos") : "No photos yet.";
    for (const url of list) {
      const img = el("img");
      img.src = url;
      img.alt = "Slideshow photo";
      img.loading = "lazy";
      $("photo-gallery").append(img);
    }
  } catch (e) { if (version === viewVersion) $("photo-status").textContent = e.message; }
}

function showDim() {
  $("setting-dim-label").textContent = Math.round(Number($("setting-dim").value)*100) + "%";
  previewAppearance();
}

function weatherFormOptions() {
  return {palette:$("setting-weather-palette").value, intensity:$("setting-weather-intensity").value,
    speed:$("setting-weather-speed").value, day_night:$("setting-weather-day-night").checked};
}

function previewAppearance() {
  const imageMode = $("setting-background-mode").value === "image";
  const weatherMode = $("setting-background-mode").value === "weather";
  const weatherFrame = $("setting-frame-mode").value === "weather";
  const preview = $("appearance-preview");
  preview.dataset.theme = $("setting-theme").value;
  preview.dataset.accent = $("setting-accent").value;
  preview.dataset.image = String(imageMode && !!$("setting-background").value);
  preview.style.backgroundImage = preview.dataset.image === "true"
    ? `linear-gradient(rgba(0,0,0,${$("setting-dim").value}),rgba(0,0,0,${$("setting-dim").value})),url("${$("setting-background").value}")` : "";
  preview.dataset.weather = String(weatherMode);
  preview.dataset.weatherPalette = weatherFormOptions().palette;
  preview.dataset.season = seasonalTheme(new Date(),$("setting-seasonal").value);
  setSeasonalBackdrop($("seasonal-preview"),preview.dataset.season,$("setting-seasonal-decorations").checked);
  setWeatherBackdrop($("weather-preview"),weatherMode,weatherFormOptions(),wx?.current,Number($("setting-dim").value));
  $("weather-background-settings").hidden = !weatherMode && !weatherFrame;
  $("setting-photo-label").hidden = weatherFrame;
  $("setting-background-label").hidden = !imageMode;
  $("background-upload-row").hidden = !imageMode;
  $("setting-dim").disabled = !imageMode && !weatherMode && !weatherFrame;
}

function backgroundOptions(existing, photos) {
  const select = $("setting-background");
  const options = [new Option("Choose an image", "")];
  if (existing && !photos.includes(existing)) options.push(new Option("Current background", existing));
  photos.forEach((url, index) => options.push(new Option("Household photo " + (index+1), url)));
  select.replaceChildren(...options);
  select.value = existing || "";
}

async function uploadBackground() {
  const file = $("setting-background-file").files[0];
  if (!file) { $("background-upload-status").textContent = "Choose an image first."; return; }
  const button = $("upload-background");
  button.disabled = true;
  $("save-settings").disabled = true;
  $("background-upload-status").textContent = "Uploading…";
  try {
    const result = await requestJSON("/api/photos/upload", {method:"POST",
      headers:{...writeHeaders(false),"Content-Type":file.type || "application/octet-stream"},body:file});
    const select = $("setting-background");
    if (![...select.options].some(option => option.value === result.photo)) select.add(new Option("Uploaded image",result.photo));
    select.value = result.photo;
    $("setting-background-file").value = "";
    previewAppearance();
    $("background-upload-status").textContent = "Image selected. Save settings to apply.";
  } catch (e) { $("background-upload-status").textContent = e.message; }
  finally { button.disabled = false; $("save-settings").disabled = false; }
}

const LEIF_ART_URL="/api/holiday-art/leif-erikson";
function showLeifArtPreview(present) {
  const preview=$("leif-art-preview");
  preview.hidden=!present;
  $("leif-art-remove").hidden=!present;
  if(present) preview.src=LEIF_ART_URL+"?v="+Date.now();
  else preview.removeAttribute("src");
}
async function loadLeifArt() {
  try { showLeifArtPreview((await requestJSON("/api/holiday-art")).leifErikson); }
  catch(e) { $("leif-art-status").textContent=e.message; }
}
async function uploadLeifArt() {
  const file=$("leif-art-file").files[0];
  if(!file) { $("leif-art-status").textContent="Choose a picture first.";return; }
  $("leif-art-upload").disabled=$("leif-art-remove").disabled=true;
  $("leif-art-status").textContent="Uploading…";
  try {
    await requestJSON(LEIF_ART_URL+"/upload",{method:"POST",headers:{...writeHeaders(false),"Content-Type":file.type||"application/octet-stream"},body:file});
    $("leif-art-file").value="";
    showLeifArtPreview(true);
    $("leif-art-status").textContent="Picture saved. Tap Leif Erikson Day on the calendar to view it.";
  } catch(e) { $("leif-art-status").textContent=e.message; }
  finally { $("leif-art-upload").disabled=$("leif-art-remove").disabled=false; }
}
async function removeLeifArt() {
  $("leif-art-upload").disabled=$("leif-art-remove").disabled=true;
  try {
    await requestJSON(LEIF_ART_URL+"/remove",{method:"POST",headers:writeHeaders(),body:"{}"});
    showLeifArtPreview(false);$("leif-art-status").textContent="Picture removed.";
  } catch(e) { $("leif-art-status").textContent=e.message; }
  finally { $("leif-art-upload").disabled=$("leif-art-remove").disabled=false; }
}
function addRule(rule) {
  const row = el("div","rule-row");
  const iconLabel = el("label",null,"Emoji");
  const icon = el("input","rule-emoji");
  icon.type = "text"; icon.maxLength = 16; icon.required = true; icon.value = rule.emoji;
  iconLabel.append(icon);
  const keywordLabel = el("label",null,"Keywords");
  const keywords = el("input","rule-keywords");
  keywords.type = "text"; keywords.required = true; keywords.value = rule.keywords.join(", ");
  keywordLabel.append(keywords);
  const remove = el("button","secondary","Remove");
  remove.type = "button";
  remove.addEventListener("click",()=>row.remove());
  row.append(iconLabel,keywordLabel,remove);
  $("emoji-rules").append(row);
  icon.focus({preventScroll:true});
}

async function loadSettings(version) {
  $("settings-form").hidden = true;
  $("save-status").textContent = "";
  $("settings-status").textContent = "Loading settings…";
  if (!sessionInfo.authenticated) {
    $("settings-status").textContent = "Enable household sign-in using the server setup instructions to edit shared settings.";
    return;
  }
  try {
    const data = await requestJSON("/api/settings");
    let photos = [];
    try { photos = (await requestJSON("/api/photos")).photos || []; } catch(e) { console.warn(e); }
    if (version !== viewVersion) return;
    $("setting-blue-iris-url").value = data.blue_iris_url || "";
    $("setting-theme").value = data.appearance.theme;
    $("setting-accent").value = data.appearance.accent;
    $("setting-background-mode").value = data.appearance.background_mode;
    backgroundOptions(data.appearance.background,photos);
    $("background-upload-status").textContent = "";
    $("setting-clock").checked = data.clock_24h;
    $("setting-seasonal").value = data.seasonal_theme||"off";
    $("setting-seasonal-decorations").checked = data.seasonal_decorations!==false;
    $("setting-weather-provider").value = data.weather_provider || "auto";
    $("setting-weather-animation").checked = data.animate_weather !== false;
    $("setting-dim").value = data.background_dim;
    const weather = weatherBackgroundOptions(data.weather_background);
    $("setting-weather-palette").value = weather.palette;
    $("setting-weather-intensity").value = weather.intensity;
    $("setting-weather-speed").value = weather.speed;
    $("setting-weather-day-night").checked = weather.day_night;
    $("setting-frame-mode").value = data.screensaver.mode || "photos";
    showDim();
    $("setting-frame").checked = data.screensaver.enabled;
    $("setting-idle").value = data.screensaver.idle_seconds;
    $("setting-photo").value = data.screensaver.photo_seconds;
    $("setting-calendar-view").value = data.calendar_view;
    $("setting-calendar-dedup").checked = data.calendar_deduplicate !== false;
    $("setting-fun-holidays").checked = data.calendar_fun_holidays !== false;
    $("setting-calendar-return").value = data.calendar_return_minutes;
    $("setting-week-start").value = data.week_start;
    $("setting-weeks").value = data.weeks;
    $("emoji-rules").replaceChildren();
    data.emoji_rules.forEach(addRule);
    $("settings-status").textContent = "";
    $("settings-form").hidden = false;
    loadLeifArt();
  } catch (e) { if (version === viewVersion) $("settings-status").textContent = e.message; }
}

async function saveSettings(event) {
  event.preventDefault();
  const data = {
    blue_iris_url:$("setting-blue-iris-url").value.trim(),
    appearance:{theme:$("setting-theme").value,accent:$("setting-accent").value,
      background_mode:$("setting-background-mode").value,background:$("setting-background").value},
    clock_24h:$("setting-clock").checked,
    seasonal_theme:$("setting-seasonal").value,
    seasonal_decorations:$("setting-seasonal-decorations").checked,
    animate_weather:$("setting-weather-animation").checked,
    weather_provider:$("setting-weather-provider").value,
    background_dim:Number($("setting-dim").value),
    weather_background:weatherFormOptions(),
    screensaver:{
      enabled:$("setting-frame").checked,
      mode:$("setting-frame-mode").value,
      idle_seconds:Number($("setting-idle").value),
      photo_seconds:Number($("setting-photo").value)
    },
    calendar_return_minutes:Number($("setting-calendar-return").value),
    calendar_view:$("setting-calendar-view").value,
    calendar_deduplicate:$("setting-calendar-dedup").checked,
    calendar_fun_holidays:$("setting-fun-holidays").checked,
    week_start:$("setting-week-start").value,
    weeks:Number($("setting-weeks").value),
    emoji_rules:[...document.querySelectorAll(".rule-row")].map(row=>({
      emoji:row.querySelector(".rule-emoji").value,
      keywords:row.querySelector(".rule-keywords").value.split(",").map(k=>k.trim()).filter(Boolean)
    }))
  };
  $("save-settings").disabled = true;
  $("save-status").textContent = "Saving…";
  try {
    await requestJSON("/api/settings",{method:"POST",headers:writeHeaders(),body:JSON.stringify(data)});
    await refreshDisplay();
    await loadCalendar(true);
    await loadWeather(true);
    $("save-status").textContent = "Settings saved.";
  } catch (e) { $("save-status").textContent = e.message; }
  finally { $("save-settings").disabled = false; }
}

async function uploadPhotos(event) {
  event.preventDefault();
  const files = [...$("photo-select").files];
  if (!files.length) return;
  $("upload-photos").disabled = true;
  let added = 0, duplicates = 0;
  const errors = [];
  for (const [index,file] of files.entries()) {
    $("upload-status").textContent = `Uploading ${index+1} of ${files.length}…`;
    try {
      if (file.size > 25 * 1024 * 1024) throw new Error("Exceeds 25 MiB.");
      const result = await requestJSON("/api/photos/upload",{
        method:"POST", headers:{...writeHeaders(false),"Content-Type":file.type || "application/octet-stream"},
        body:file
      });
      if (result.duplicate) duplicates++; else added++;
    } catch (e) {
      errors.push(file.name + ": " + e.message);
      if (redirecting) break;
    }
  }
  $("upload-status").textContent = `${added} added, ${duplicates} duplicates skipped.` +
    (errors.length ? " " + errors.join(" • ") : "");
  $("photo-select").value = "";
  $("upload-photos").disabled = false;
  if (activeView === "photos") await loadPhotoGallery();
}


// Blue Iris stays responsible for its own authentication and camera playback.
let cameraShortcut = "";
function safeCameraShortcut(value) {
  if (typeof value !== "string" || !value) return "";
  try {
    const url = new URL(value);
    return url.protocol === "https:" && !url.username && !url.password &&
      !url.search && !url.hash && url.origin !== location.origin ? url.href : "";
  } catch { return ""; }
}
function updateCameraShortcut(value) {
  const next = sessionInfo.authenticated ? safeCameraShortcut(value) : "";
  if (next !== cameraShortcut) stopCameraEmbed();
  cameraShortcut = next;
  $("camera-tab").hidden = !next;
  $("camera-external").hidden = IS_KIOSK || !next;
  if(next && !IS_KIOSK) $("camera-external").href = next;
  else {
    $("camera-external").removeAttribute("href");
    if(!next && activeView === "cameras") selectView("calendar");
  }
}
function stopCameraEmbed() {
  const frame = $("camera-frame");
  frame.hidden = true;
  frame.removeAttribute("src");
  $("camera-embed").textContent = "View here";
  if (typeof cancelCameraTyping === "function") cancelCameraTyping();
}
function initCameraShortcut() {
  if (IS_KIOSK) $("camera-hint").textContent = "View Blue Iris inside HomeBoardTouch. Use a separate device to open the external camera website.";
  $("camera-embed").onclick = () => {
    const frame = $("camera-frame");
    if(!frame.hidden) { stopCameraEmbed(); return; }
    if(!cameraShortcut || document.hidden || asleep) return;
    frame.src = cameraShortcut;
    frame.hidden = false;
    $("camera-embed").textContent = "Close view";
    if (typeof cameraKeyboardShowControls === "function") cameraKeyboardShowControls();
  };
  document.addEventListener("visibilitychange", () => { if(document.hidden) stopCameraEmbed(); });
  window.addEventListener("pagehide", stopCameraEmbed);
}
