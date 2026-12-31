// Homeboard front end. Kept deliberately light for a 512MB Raspberry Pi Zero 2 W:
// DOM is rebuilt only when fetched data actually changes.

const DOW = ["S", "M", "T", "W", "T", "F", "S"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAY = 86400000;
const RING = 2 * Math.PI * 52;

let cfg = { clock_24h: true };
let cal = null, wx = null;
const last = {};  // last JSON seen per endpoint, to skip no-op re-renders

const $ = (id) => document.getElementById(id);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const pad = (n) => String(n).padStart(2, "0");
const localDate = (key) => {
  const [y, m, d] = key.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const eventLabel = (ev) => [ev.emoji, ev.title].filter(Boolean).join(" ");
const dateKey = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const fmtTime = (d) => cfg.clock_24h
  ? `${pad(d.getHours())}:${pad(d.getMinutes())}`
  : `${d.getHours() % 12 || 12}:${pad(d.getMinutes())}${d.getHours() < 12 ? " AM" : " PM"}`;

async function getJSON(name, url) {
  const r = await fetch(url);
  if (r.status === 401) { goToLogin(); throw new Error("Sign in required."); }
  const text = await r.text();
  if (!r.ok) throw new Error(`${url}: ${text}`);
  const changed = last[name] !== text;
  last[name] = text;
  return { data: JSON.parse(text), changed };
}

// ---------- clock ----------

let shownMinute = "", shownDay = "";
function tick() {
  const now = new Date();
  const minute = fmtTime(now);
  if (minute !== shownMinute) {
    shownMinute = minute;
    const clock = $("clock");
    if (cfg.clock_24h) clock.textContent = minute;
    else {
      const [time, period] = minute.split(" ");
      clock.replaceChildren(time, " ", el("span", "clock-period", period));
    }
  }
  const day = dateKey(now);
  if (day !== shownDay) {
    const first = shownDay === "";
    shownDay = day;
    $("date").textContent = now.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
    $("moon").textContent = moonPhase(now);
    applySeasonalTheme(now);
    if (!first) { loadCalendar(true); loadWeather(true); delete last.packages; loadPackages(); }  // "tomorrow" is now "today"
  }
}

function moonPhase(d) {
  const synodic = 29.530588853;
  const age = (((d - Date.UTC(2000, 0, 6, 18, 14)) / DAY) % synodic + synodic) % synodic;
  const names = ["New moon", "Waxing crescent", "First quarter", "Waxing gibbous",
                 "Full moon", "Waning gibbous", "Last quarter", "Waning crescent"];
  return names[Math.floor((age / synodic) * 8 + 0.5) % 8];
}

// ---------- weather ----------

function wxIcon(code, day = true) {
  const dn = day ? "day" : "night";
  if (code === 0) return day ? "wi-day-sunny" : "wi-night-clear";
  if (code <= 2) return day ? "wi-day-cloudy" : "wi-night-alt-cloudy";
  if (code === 3) return "wi-cloudy";
  if (code <= 48) return "wi-fog";
  if (code <= 57) return "wi-sprinkle";
  if (code <= 67) return "wi-rain";
  if (code <= 77) return "wi-snow";
  if (code <= 82) return `wi-${dn}-showers`;
  if (code <= 86) return "wi-snow";
  return "wi-thunderstorm";
}

// Open-Meteo/WMO condition codes; the current scene is independent of the forecast glyphs.
function weatherScene(code, isDay) {
  const day = isDay !== 0 && isDay !== false;
  let kind = "unknown", label = "Weather unavailable";
  if (code === 0) [kind,label] = ["clear",day ? "Sunny" : "Clear night"];
  else if (code === 1 || code === 2) [kind,label] = ["partly",code === 1 ? "Mostly clear" : "Partly cloudy"];
  else if (code === 3) [kind,label] = ["cloudy","Overcast"];
  else if ([45,48].includes(code)) [kind,label] = ["fog","Fog"];
  else if ([51,53,55].includes(code)) [kind,label] = ["drizzle","Drizzle"];
  else if ([56,57,66,67].includes(code)) [kind,label] = ["ice","Freezing precipitation"];
  else if ([61,63,65,80,81,82].includes(code)) [kind,label] = ["rain",code >= 80 ? "Rain showers" : "Rain"];
  else if ([71,73,75,77,85,86].includes(code)) [kind,label] = ["snow",code >= 85 ? "Snow showers" : "Snow"];
  else if ([95,96,99].includes(code)) [kind,label] = ["storm","Thunderstorms"];
  return {kind,label,day};
}

function renderWeatherScene(current) {
  const scene = $("weather-scene");
  const {kind,label,day} = weatherScene(current.weather_code,current.is_day);
  scene.dataset.kind = kind;
  scene.dataset.day = String(day);
  $("weather-condition").textContent = current.description || label;
}

function updateWeatherMotion() {
  $("weather-scene").dataset.animate = String(cfg.animate_weather !== false);
}

function refreshWeatherBackdrops() {
  const current = wx?.current;
  setWeatherBackdrop($("weather-background"),cfg.background_mode === "weather",cfg.weather_background,current,cfg.background_dim);
  const weatherFrame = !frame.hidden && frame.dataset.mode === "weather";
  setWeatherBackdrop($("frame-weather"),weatherFrame,cfg.weather_background,current,cfg.background_dim);
  $("frame-weather-info").hidden = !weatherFrame;
  if (weatherFrame) {
    const temperature = Number.isFinite(current?.temperature_2m) ? Math.round(current.temperature_2m)+"° · " : "";
    $("frame-weather-info").textContent = temperature + (current?.description || weatherScene(current?.weather_code,current?.is_day).label);
  }
  if (activeView === "settings" && !$("settings-form").hidden) previewAppearance();
}

function weatherSourceLabel(data) {
  const c = data.current || {};
  const source = data.current_source || "Open-Meteo";
  let stamp = "";
  if (c.time) {
    // Station times include an offset. Open-Meteo uses local wall-clock time.
    const zoned = /(?:Z|[+-]\d\d:\d\d)$/.test(c.time);
    const moment = new Date(zoned ? c.time : c.time.slice(0,16));
    try {
      if (!Number.isNaN(moment.getTime())) stamp = new Intl.DateTimeFormat(undefined,{
        hour:"numeric",minute:"2-digit",...(zoned && data.timezone ? {timeZone:data.timezone} : {})
      }).format(moment);
    } catch (_) {}
  }
  return [source === "NWS" && c.station ? `NWS · ${c.station}` : source,
    stamp && `As of ${stamp}`,data.weather_fallback && source==="Open-Meteo" && "Fallback"].filter(Boolean).join(" · ");
}

async function loadWeather(force) {
  try {
    const { data, changed } = await getJSON("wx", "/api/weather");
    if (!changed && !force) return;
    wx = data;
    const c = wx.current;
    $("now-temp").textContent = Number.isFinite(c.temperature_2m) ? `${Math.round(c.temperature_2m)}°` : "--°";
    renderWeatherScene(c);
    refreshWeatherBackdrops();
    $("feels").textContent = Number.isFinite(c.apparent_temperature) ? `Feels like ${Math.round(c.apparent_temperature)}°` : "";
    $("weather-source").textContent = weatherSourceLabel(wx);
    $("weather-source").title = c.station_name || "Current weather data source";
    const today = wx.daily.time.indexOf(dateKey(new Date()));
    const rise = wx.daily.sunrise[today];
    $("sunrise").textContent = "--";
    if (rise) {
      const [h, m] = rise.slice(11, 16).split(":").map(Number);
      $("sunrise").textContent = fmtTime(new Date(2000, 0, 1, h, m));
    }
    renderCalendar();
  } catch (e) {
    $("weather-source").textContent = wx ? weatherSourceLabel(wx) + " · Update failed" : "Weather unavailable";
    console.warn(e);
  }
}

// ---------- calendar ----------

const MAX_MONTH_OFFSET = 24;
let browsedMonth = null, browseCal = null, browseError = "", browseRequest = 0;
let monthIdleTimer, monthLastActivity = 0;
const monthKey = (date) => dateKey(date).slice(0,7);
const monthDistance = (a,b) => {
  const [ay,am] = a.split("-").map(Number), [by,bm] = b.split("-").map(Number);
  return (ay-by)*12 + am-bm;
};
const currentMonth = () => cal?.month?.slice(0,7) || monthKey(new Date());
const returnMinutes = () => Math.min(30, Math.max(1, Number(cfg.calendar_return_minutes) || 3));

function resetMonthIdle() {
  clearTimeout(monthIdleTimer);
  if (!browsedMonth) return;
  monthLastActivity = Date.now();
  monthIdleTimer = setTimeout(returnToCurrentMonth, returnMinutes()*60000);
}

function checkMonthActivity() {
  if (browsedMonth && Date.now()-monthLastActivity >= returnMinutes()*60000)
    returnToCurrentMonth();
  else if (browsedMonth) resetMonthIdle();
}

function returnToCurrentMonth() {
  clearTimeout(monthIdleTimer);
  ++browseRequest;
  browsedMonth = null;
  browseCal = null;
  browseError = "";
  renderCalendar();
}

async function loadBrowsedMonth() {
  if (!browsedMonth) return;
  const month = browsedMonth, request = ++browseRequest;
  try {
    const data = await requestJSON("/api/calendar?month=" + encodeURIComponent(month));
    if (request !== browseRequest || month !== browsedMonth) return;
    browseCal = data;
    browseError = "";
    if (data.errors.length) console.warn("calendar feed errors:", data.errors);
    renderCalendar();
  } catch (e) {
    if (request !== browseRequest || month !== browsedMonth) return;
    browseError = "Unable to load this month. Try again or return to Today.";
    console.warn(e);
    renderCalendar();
  }
}

function moveMonth(offset) {
  if (!cal?.month) return;
  const selected = localDate((browsedMonth || currentMonth()) + "-01");
  selected.setMonth(selected.getMonth() + offset);
  const target = monthKey(selected);
  if (Math.abs(monthDistance(target,currentMonth())) > MAX_MONTH_OFFSET) return;
  if (target === currentMonth()) { returnToCurrentMonth(); return; }
  browsedMonth = target;
  browseCal = null;
  browseError = "";
  resetMonthIdle();
  renderCalendar();
  loadBrowsedMonth();
}

function setupMonthNavigation() {
  $("calendar-prev").addEventListener("click", () => moveMonth(-1));
  $("calendar-next").addEventListener("click", () => moveMonth(1));
  $("calendar-today").addEventListener("click", returnToCurrentMonth);
  for (const event of ["pointerdown","pointermove","keydown","touchstart","wheel"])
    document.addEventListener(event, checkMonthActivity, {passive:true, capture:true});
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && browsedMonth && Date.now()-monthLastActivity >= returnMinutes()*60000)
      returnToCurrentMonth();
  });
  let start = null, suppressClickUntil = 0;
  const grid = $("grid");
  grid.addEventListener("touchstart", e => {
    start = cal?.month && e.touches.length === 1 ? {x:e.touches[0].clientX,y:e.touches[0].clientY} : null;
  }, {passive:true});
  grid.addEventListener("touchcancel", () => { start = null; }, {passive:true});
  grid.addEventListener("touchend", e => {
    if (!start || e.touches.length || !e.changedTouches.length) { start = null; return; }
    const touch = e.changedTouches[0], dx = touch.clientX-start.x, dy = touch.clientY-start.y;
    start = null;
    if (Math.abs(dx) >= 55 && Math.abs(dx) > 1.5*Math.abs(dy)) {
      suppressClickUntil = Date.now() + 400;
      moveMonth(dx < 0 ? 1 : -1);
    }
  }, {passive:true});
  grid.addEventListener("click", e => {
    if (Date.now() < suppressClickUntil && e.detail !== 0) { e.preventDefault(); e.stopPropagation(); }
  }, true);
}

async function loadCalendar(force) {
  try {
    const { data, changed } = await getJSON("cal", "/api/calendar");
    if (data.errors.length) console.warn("calendar feed errors:", data.errors);
    if (changed || force || !cal) {
      cal = data;
      if (browsedMonth && (!cal.month || browsedMonth === currentMonth() ||
          Math.abs(monthDistance(browsedMonth,currentMonth())) > MAX_MONTH_OFFSET)) returnToCurrentMonth();
      else renderCalendar();
    }
    if (browsedMonth) await loadBrowsedMonth();
  } catch (e) { console.warn(e); }
}

function renderCalendar() {
  if (!cal) return;
  const shown = browsedMonth ? browseCal : cal;
  const month = cal.month ? localDate((browsedMonth || currentMonth()) + "-01") : null;
  $("calendar").classList.toggle("fixed-month", !!month);
  const showFilter = !$("family-calendar-filter").hidden;
  $("calendar").classList.toggle("with-filter",showFilter);
  $("calendar-navigation").hidden = !month && !showFilter;
  for (const id of ["calendar-prev","calendar-month","calendar-next","calendar-today"]) $(id).hidden = !month;
  $("calendar-month").textContent = month ? month.toLocaleDateString(undefined,{month:"long",year:"numeric"}) : "";
  const offset = browsedMonth ? monthDistance(browsedMonth,currentMonth()) : 0;
  $("calendar-prev").disabled = offset <= -MAX_MONTH_OFFSET;
  $("calendar-next").disabled = offset >= MAX_MONTH_OFFSET;
  $("calendar-today").disabled = !browsedMonth;
  if (!shown) {
    const status = el("p", "calendar-browse-status", browseError || "Loading month…");
    status.setAttribute("role","status");
    if (browseError) {
      const retry = el("button","touch-button","Retry");
      retry.type = "button";
      retry.addEventListener("click", () => { browseError = ""; renderCalendar(); loadBrowsedMonth(); });
      status.append(" ",retry);
    }
    $("grid").replaceChildren(status);
    renderAgenda();
    return;
  }
  const first = localDate(shown.first);
  const todayKey = dateKey(new Date());
  $("calendar").style.setProperty("--calendar-rows",shown.weeks);
  const events = shown.events.filter(familyCalendarMatch).map((e) => ({ ...e, color:familyCalendarColor(e), s: e.startDate ? localDate(e.startDate) : new Date(e.start), e: e.endDate ? localDate(e.endDate) : new Date(e.end) }));
  const forecast = {};
  if (wx) wx.daily.time.forEach((t, i) => forecast[t] = i);

  $("dow").replaceChildren(...[...Array(7)].map((_, i) => el("div", null, DOW[(first.getDay() + i) % 7])));

  const cells = [];
  for (let i = 0; i < shown.weeks * 7; i++) {
    const day = new Date(first.getFullYear(), first.getMonth(), first.getDate() + i);
    const next = new Date(day.getFullYear(), day.getMonth(), day.getDate() + 1);
    const key = dateKey(day);
    const outside = month && (day.getMonth() !== month.getMonth() || day.getFullYear() !== month.getFullYear());
    const cell = el("div", "day" + (key < todayKey ? " past" : key === todayKey ? " today" : "") + (outside ? " outside-month" : ""));
    cell.dataset.date = key;

    const labelMonth = !month && (i === 0 || day.getDate() === 1) && key !== todayKey;
    const num = el("div", "num" + (labelMonth ? " month" : ""));
    num.append(el("span", null, labelMonth ? MONTHS[day.getMonth()] : day.getDate()));
    num.append(el("span", "mobile-day", day.toLocaleDateString(undefined, {weekday:"short", month:"short", day:"numeric"})));
    cell.append(num);

    const w = el("div", "wx");
    const fi = forecast[key];
    if (fi != null && key >= todayKey && Number.isFinite(wx.daily.temperature_2m_max[fi]) && Number.isFinite(wx.daily.temperature_2m_min[fi])) {
      w.title = wx.daily.source?.[fi] === "NWS" ? "NWS forecast · daytime high / overnight low" : "Open-Meteo daily forecast";
      w.append(el("i", `wi ${wxIcon(wx.daily.weather_code[fi])}`),
        `${Math.round(wx.daily.temperature_2m_max[fi])}° ${Math.round(wx.daily.temperature_2m_min[fi])}°`);
    }
    cell.append(w);

    const list = el("div", "events");
    const bars = [], timed = [];
    for (const ev of events) {
      const isBar = ev.allDay || ev.e - ev.s >= DAY;
      if (isBar ? (ev.s < next && ev.e > day) : (ev.s >= day && ev.s < next)) (isBar ? bars : timed).push(ev);
    }
    const appendBar = ev => {
      const b = eventButton(ev, "bar" + (ev.s < day ? " cont" : ""));
      b.textContent = eventLabel(ev);
      b.style.background = ev.color;
      list.append(b);
    };
    for (const ev of bars.filter(ev=>ev.source!=="fun_holiday")) appendBar(ev);
    for (const ev of timed) {
      const t = eventButton(ev, "timed");
      const dot = el("span", "dot");
      dot.style.background = ev.color;
      t.append(dot, el("span", "time", fmtTime(ev.s)), eventLabel(ev));
      list.append(t);
    }
    for (const ev of bars.filter(ev=>ev.source==="fun_holiday")) appendBar(ev);
    cell.append(list);
    cells.push(cell);
  }
  $("grid").replaceChildren(...cells);
  renderAgenda();
}

// Calendar feeds remain read-only; details work with touch, mouse and keyboard.
function eventButton(ev, cls) {
  const button = el("button", "event-button " + cls);
  button.type = "button";
  button.setAttribute("aria-label", eventLabel(ev));
  button.addEventListener("click", () => {
    if(ev.source==="meal"&&ev.mealId) { openMealDetail(ev.mealId); return; }
    $("event-title").textContent = eventLabel(ev);
    $("event-calendar").textContent = ev.source==="fun_holiday" ? ("Fun holidays · "+(ev.national_observance ? "National observance" : "Unofficial observance")) : (ev.calendar || "");
    const end = ev.allDay ? new Date(ev.e.getFullYear(), ev.e.getMonth(), ev.e.getDate() - 1) : ev.e;
    const format = (d) => ev.allDay ? d.toLocaleDateString() : d.toLocaleString();
    $("event-when").textContent = format(ev.s) + (ev.allDay ? " (all day)" : "") +
      (end > ev.s ? " – " + format(end) : "");
    const art=$("event-holiday-art");
    art.hidden=true;art.removeAttribute("src");
    // Show only for the holiday, including an exact duplicate merged with a Google event.
    if(sessionInfo.authenticated && ev.title.trim().toLowerCase()==="leif erikson day" &&
        ev.startDate?.endsWith("-10-09")) {
      art.onload=()=>{art.hidden=false;};
      art.onerror=()=>{art.hidden=true;};
      art.src=LEIF_ART_URL+"?v="+Date.now();
    } else art.onload=art.onerror=null;
    configureGoogleEvent(ev);
    $("event-dialog").showModal();
  });
  return button;
}

// ---------- photo frame ----------
let idleTimer, photoTimer, frameSession = 0, photoIndex = 0, photos = [];
const frame = $("photo-frame");
function frameClock() {
  const now = new Date();
  $("frame-clock").textContent = fmtTime(now);
  $("frame-date").textContent = now.toLocaleDateString(undefined, {
    weekday: "long", month: "long", day: "numeric"
  });
}
function nextPhoto() {
  if (frame.hidden || frame.dataset.mode === "weather") return;
  const url = photos.length ? photos[photoIndex++ % photos.length] : (["plain","weather"].includes(cfg.background_mode) ? "" : cfg.background);
  if (url) $("frame-photo").src = url;
  else $("frame-photo").removeAttribute("src");
}
$("frame-photo").addEventListener("error", () => $("frame-photo").removeAttribute("src"));
async function startFrame() {
  if (!cfg.screensaver?.enabled || asleep || !frame.hidden) return;
  if (document.querySelector("dialog[open]:not(#weather-radar-dialog)")) { resetIdle(); return; }
  if ($("weather-radar-dialog").open) $("weather-radar-dialog").close();
  clearDeviceMaintenance();
  const session = ++frameSession;
  frame.dataset.mode = cfg.screensaver.mode === "weather" ? "weather" : "photos";
  frame.hidden = false;
  document.body.classList.add("weather-paused-frame");
  frameClock();
  $("frame-photo").hidden = frame.dataset.mode === "weather";
  refreshWeatherBackdrops();
  if (frame.dataset.mode === "weather") {
    $("frame-photo").removeAttribute("src");
    loadWeather(true);
    return;
  }
  photos = [];
  nextPhoto();
  try {
    const { data } = await getJSON("photos", "/api/photos");
    if (session !== frameSession || frame.hidden) return;
    photos = data.photos || [];
    photoIndex = 0;
    nextPhoto();
  } catch (e) { console.warn(e); }
  if (session !== frameSession || frame.hidden) return;
  photoTimer = setInterval(nextPhoto, Math.max(5, Number(cfg.screensaver.photo_seconds) || 20) * 1000);
}
function stopFrame() {
  frameSession++;
  frame.hidden = true;
  $("frame-weather").hidden = true;
  $("frame-weather-info").hidden = true;
  document.body.classList.remove("weather-paused-frame");
  clearInterval(photoTimer);
  resetIdle();
}
function resetIdle() {
  clearTimeout(idleTimer);
  if (IS_KIOSK && ["calendar","agenda"].includes(activeView) && cfg.screensaver?.enabled && frame.hidden && !asleep) {
    idleTimer = setTimeout(startFrame, Math.max(10, Number(cfg.screensaver.idle_seconds) || 120) * 1000);
  }
}
function setupFrame() {
  $("frame-open").hidden = !cfg.screensaver?.enabled;
  $("frame-open").addEventListener("click", startFrame);
  frame.addEventListener("click", stopFrame);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !frame.hidden) stopFrame();
  });
  for (const event of ["pointerdown", "pointermove", "keydown", "touchstart"])
    document.addEventListener(event, resetIdle, { passive: true });
  setInterval(frameClock, 1000);
  resetIdle();
}

// ---------- fitbit ----------

async function loadFitbit() {
  if (cfg.show_steps === false) return;
  try {
    const { data, changed } = await getJSON("fitbit", "/api/fitbit");
    if (cfg.show_steps === false || data.disabled) return;
    if (!changed || data.error) return data.error && console.warn("fitbit:", data.error);
    $("steps-count").textContent = data.steps.toLocaleString();
    $("steps-arc").style.strokeDashoffset = RING * (1 - Math.min(data.steps / data.goal, 1));
  } catch (e) { console.warn(e); }
}

// ---------- spotify ----------

let playing = false;
async function loadSpotify() {
  if (cfg.show_spotify === false) return;
  try {
    const { data, changed } = await getJSON("spotify", "/api/spotify");
    if (cfg.show_spotify === false || data.disabled) return;
    if (!changed) return;
    $("spotify").classList.remove("hidden");
    if (data.error) {
      // Show why instead of hiding the card, so a missing connection is obvious.
      const msg = data.error.error?.message || data.error.error || data.error;
      $("sp-track").style.visibility = "visible";
      $("sp-title").textContent = "Spotify not working";
      $("sp-artist").textContent = typeof msg === "string" ? msg : JSON.stringify(msg);
      $("sp-art").removeAttribute("src");
      return console.warn("spotify:", data.error);
    }
    playing = data.playing;
    $("sp-toggle").firstElementChild.className = `fa-solid fa-${playing ? "pause" : "play"}`;
    const it = data.item;
    $("sp-track").style.visibility = it ? "visible" : "hidden";
    if (it) {
      $("sp-title").textContent = it.title || "";
      $("sp-artist").textContent = it.artist || "";
      if ($("sp-art").getAttribute("src") !== (it.art || "")) $("sp-art").setAttribute("src", it.art || "");
    }
  } catch (e) { console.warn(e); }
}

async function spotify(action) {
  if (cfg.show_spotify === false) return;
  await requestJSON(`/api/spotify/${action}`, { method: "POST", headers: writeHeaders() }).catch(console.warn);
  setTimeout(loadSpotify, 700);
}

document.querySelectorAll("#sp-controls [data-act]").forEach((b) => b.onclick = () => spotify(b.dataset.act));
$("sp-toggle").onclick = () => spotify(playing ? "pause" : "play");

// ---------- packages ----------

const PK_ICON = { "Out for delivery": "fa-truck-fast", "Delayed": "fa-triangle-exclamation", "Delivered": "fa-circle-check", "Ordered": "fa-receipt" };
const PK_MAX = 10;  // rows that fit in the sidebar

function pkStatus(p) {
  if (p.status === "Delivered")
    return `Delivered ${new Date(p.status_at * 1000).toLocaleDateString(undefined, { weekday: "short" })}`;
  if (!["Shipped", "Delayed", "Ordered"].includes(p.status) || !p.eta) return p.status;
  const [y, m, d] = p.eta.split("-").map(Number);
  const eta = new Date(y, m - 1, d), now = new Date();
  const days = Math.round((eta - new Date(now.getFullYear(), now.getMonth(), now.getDate())) / DAY);
  if (days < 0) return p.status;  // the date has passed without a newer email
  const when = days === 0 ? "today" : days === 1 ? "tomorrow"
    : days < 7 ? eta.toLocaleDateString(undefined, { weekday: "short" }) : `${MONTHS[eta.getMonth()]} ${eta.getDate()}`;
  return { Delayed: `Delayed to ${when}`, Ordered: `Ordered, due ${when}` }[p.status] || `Arrives ${when}`;
}
async function loadPackages() {
  try {
    const { data, changed } = await getJSON("packages", "/api/packages");
    if (data.error) console.warn("packages:", data.error);
    if (!changed) return;
    const list = data.packages;
    $("packages").hidden = !list.length && !data.error;
    const rows = list.slice(0, PK_MAX).map((p) => {
      // Links only off the wall display, where a tap would navigate the kiosk away from the board.
      const row = el(IS_KIOSK ? "div" : "a", "pk" + ({ "Out for delivery": " out", Ordered: " ordered" }[p.status] || ""));
      if (!IS_KIOSK) { row.href = p.link; row.target = "_blank"; row.rel = "noopener"; }
      row.append(el("i", `fa-solid ${PK_ICON[p.status] || "fa-box"}`), el("span", "pk-label", p.label),
        el("span", "pk-status", pkStatus(p)));
      return row;
    });
    if (list.length > PK_MAX) rows.push(el("div", "pk-more", `+${list.length - PK_MAX} more`));
    if (data.error) rows.push(el("div", "pk-more", `Not updating: ${data.error}`));
    $("pk-list").replaceChildren(...rows);
  } catch (e) { console.warn(e); }
}

// ---------- sleep ----------

// Only the wall display itself (its kiosk opens http://localhost:8080) follows the
// schedule; the board stays visible when opened from another device.
const kioskParam = new URLSearchParams(location.search).get("kiosk");
const IS_KIOSK = kioskParam === "1" || (kioskParam !== "0" && ["localhost", "127.0.0.1"].includes(location.hostname));
if (IS_KIOSK) document.body.classList.add("kiosk");

let asleep = false;
async function loadSleep() {
  if (!IS_KIOSK) return;
  try {
    const { data } = await getJSON("sleep", "/api/sleep");
    if (data.asleep === asleep) return;
    asleep = data.asleep;
    $("sleep").hidden = !asleep;
    document.body.classList.toggle("weather-paused-sleep",asleep);
    if (asleep) {
      clearDeviceMaintenance();
      $("weather-radar-dialog").close();
      stopCameraEmbed();
      stopFrame();
    }
    else resetIdle();
    if (!asleep) { loadCalendar(true); loadWeather(true); loadFitbit(); loadSpotify(); loadPackages(); }
  } catch (e) { console.warn(e); }
}
// Skip the network-heavy pollers while the screen is dark.
const whenAwake = (fn) => () => { if (!asleep) fn(); };

// ---------- boot ----------

async function refreshDisplay() {
  try {
    const {data,changed} = await getJSON("display","/api/config");
    if (!changed) return;
    const stepsWereHidden = cfg.show_steps === false, spotifyWasHidden = cfg.show_spotify === false;
    const oldReturnMinutes = returnMinutes();
    cfg = { clock_24h:true, ...data };
    updateCameraShortcut(cfg.blue_iris_url);
    if (oldReturnMinutes !== returnMinutes()) resetMonthIdle();
    updateWeatherMotion();
    $("steps").hidden = cfg.show_steps === false;
    $("spotify").hidden = cfg.show_spotify === false;
    applyFamilyLayout(cfg.dashboard_layout);
    if (stepsWereHidden && cfg.show_steps !== false) {
      delete last.fitbit;
      loadFitbit();
    }
    if (spotifyWasHidden && cfg.show_spotify !== false) {
      delete last.spotify;
      loadSpotify();
    }
    const mode = cfg.background_mode || (cfg.background ? "image" : "plain");
    const image = mode === "image" && !!cfg.background;
    document.documentElement.dataset.theme = cfg.theme || "legacy";
    document.documentElement.dataset.accent = cfg.accent || "default";
    applySeasonalTheme(new Date());
    document.documentElement.dataset.image = String(image);
    document.documentElement.dataset.backgroundMode = mode;
    document.documentElement.dataset.weatherPalette = weatherBackgroundOptions(cfg.weather_background).palette;
    $("bg").style.backgroundImage = image ? `url("${cfg.background}")` : "";
    $("bg").style.setProperty("--dim", cfg.background_dim ?? 0.15);
    $("frame-open").hidden = !cfg.screensaver?.enabled;
    $("photo-preview").hidden = !cfg.screensaver?.enabled;
    const weatherFrame = cfg.screensaver?.mode === "weather";
    $("frame-open").textContent = weatherFrame ? "Weather screensaver" : "Photo frame";
    $("photo-preview").textContent = weatherFrame ? "Preview screensaver" : "Play slideshow";
    if (!frame.hidden && (!cfg.screensaver?.enabled || frame.dataset.mode !== (weatherFrame ? "weather" : "photos"))) stopFrame();
    refreshWeatherBackdrops();
    resetIdle();
    tick();
    renderCalendar();
  } catch (e) { console.warn(e); }
}

(async () => {
  try {
    if (!await initHousehold()) return;
  } catch (e) {
    $("board").textContent = "Unable to connect to Homeboard. Reload to retry.";
    console.warn(e);
    return;
  }
  await refreshDisplay();
  setupFrame();
  setupWeatherRadar();
  setupMonthNavigation();
  tick();
  setInterval(tick, 1000);
  setInterval(refreshDisplay, 60000);
  loadCalendar(); setInterval(loadCalendar, 5 * 60000);
  loadWeather();  setInterval(loadWeather, 5 * 60000);
  loadFitbit();   setInterval(whenAwake(loadFitbit), 5 * 60000);
  loadSpotify();  setInterval(whenAwake(loadSpotify), 10000);
  loadPackages(); setInterval(whenAwake(loadPackages), 5 * 60000);
  loadSleep();    setInterval(loadSleep, 30000);
})();
