// Shared local scene renderer for the calendar, settings preview and screensaver.
// A fixed budget of particles; no animation loop, remote asset, or additional API call.
const WEATHER_PARTICLE_COUNTS = {subtle:12, moderate:24, immersive:36};
function weatherBackgroundOptions(value={}) {
  value = value || {};
  return {
    intensity: Object.hasOwn(WEATHER_PARTICLE_COUNTS,value.intensity) ? value.intensity : "subtle",
    speed: ["slow","normal","fast"].includes(value.speed) ? value.speed : "slow",
    day_night: value.day_night !== false,
    palette: value.palette === "dark" ? "dark" : "light"
  };
}
function setWeatherBackdrop(target, enabled, options, current, dim=0.15) {
  target.hidden = !enabled;
  if (!enabled) return;
  const settings = weatherBackgroundOptions(options);
  const scene = weatherScene(current?.weather_code, current?.is_day);
  target.dataset.kind = scene.kind;
  target.dataset.palette = settings.palette;
  target.dataset.day = String(!settings.day_night || scene.day);
  target.dataset.intensity = settings.intensity;
  target.dataset.speed = settings.speed;
  target.style.setProperty("--weather-dim",Math.max(0,Math.min(.9, Number(dim)||0)));
  // Build only once per surface; hidden excess particles have no running animation.
  if (!target.childElementCount) {
    for (const name of ["sky-glow","sky-cloud cloud-one","sky-cloud cloud-two","sky-fog","sky-particles"]) {
      const item = document.createElement("span");
      item.className = name;
      target.append(item);
    }
    const particles = target.lastElementChild;
    for (let i=0;i<36;i++) {
      const particle = document.createElement("i");
      particle.style.setProperty("--x",((i*37+11)%101)+"%");
      particle.style.setProperty("--y",((i*53+7)%94)+"%");
      particle.style.setProperty("--delay",(-((i*17)%43)/10)+"s");
      particle.style.setProperty("--variation",String(.75+((i*13)%7)/10));
      particles.append(particle);
    }
  }
  const count = WEATHER_PARTICLE_COUNTS[settings.intensity];
  const previewCount = target.id === "weather-preview" ? Math.min(12,count) : count;
  [...target.lastElementChild.children].forEach((particle,i)=>particle.hidden = i>=previewCount);
}
