// NOAA's public low-bandwidth radar images; loaded only while the dialog is visible.
const RADAR_AREAS = Object.freeze({
  SOUTHEAST: "Southeast US", KCAE: "Columbia, SC", KLTX: "Wilmington area", CONUS: "Continental US"
});
const RADAR_REFRESH_MS = 5 * 60 * 1000;

function weatherRadarUrl(area, animated, now = Date.now()) {
  const region = Object.hasOwn(RADAR_AREAS, area) ? area : "SOUTHEAST";
  return `https://radar.weather.gov/ridge/standard/${region}_${animated ? "loop" : "0"}.gif?t=${now}`;
}

function setupWeatherRadar() {
  const dialog = $("weather-radar-dialog"), image = $("radar-image");
  const area = $("radar-area"), status = $("radar-status"), toggle = $("radar-animation");
  let timer = null, animated = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  let request = 0;
  function updateToggle() {
    toggle.setAttribute("aria-pressed", String(animated));
    toggle.textContent = animated ? "Loop: on" : "Loop: off";
  }
  function stop() {
    clearInterval(timer);
    timer = null;
    request++;
    image.onload = image.onerror = null;
    image.removeAttribute("src");
    image.hidden = true;
  }
  function refresh() {
    if (!dialog.open || document.hidden) return;
    const token = ++request;
    const region = Object.hasOwn(RADAR_AREAS, area.value) ? area.value : "SOUTHEAST";
    image.hidden = true;
    status.textContent = "Loading radar…";
    image.alt = `NOAA precipitation radar — ${RADAR_AREAS[region]}`;
    image.onload = () => {
      if (token !== request || !dialog.open) return;
      image.hidden = false;
      status.textContent = `Retrieved at ${new Date().toLocaleTimeString([], {hour:"numeric",minute:"2-digit"})} · Refreshes every 5 minutes. Image shows its observation time.`;
    };
    image.onerror = () => {
      if (token !== request || !dialog.open) return;
      image.hidden = true;
      status.textContent = "Radar unavailable. Try Refresh or open the interactive NOAA radar below.";
    };
    image.src = weatherRadarUrl(region, animated);
  }
  function start() {
    stop();
    refresh();
    if (dialog.open && !document.hidden) timer = setInterval(refresh, RADAR_REFRESH_MS);
  }
  updateToggle();
  $("radar-open").addEventListener("click", () => {
    if (!dialog.open) { dialog.showModal(); start(); }
  });
  dialog.addEventListener("close", () => { if (!dialog.open) { stop(); resetIdle(); } });
  document.addEventListener("visibilitychange", () => {
    if (dialog.open && !document.hidden) start();
    else stop();
  });
  area.addEventListener("change", refresh);
  toggle.addEventListener("click", () => { animated = !animated; updateToggle(); refresh(); });
  $("radar-refresh").addEventListener("click", refresh);
}
