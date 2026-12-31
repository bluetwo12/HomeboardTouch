// Exercise the current-weather condition mapping and settings without a browser.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname,"../static/app.js"),"utf8");
const nodes = {"weather-scene":{dataset:{}},"weather-condition":{textContent:""}};
const ctx = vm.createContext({$:id=>nodes[id],cfg:{}});
vm.runInContext(source.slice(source.indexOf("function weatherScene"),source.indexOf("async function loadWeather")),ctx);
const run=code=>vm.runInContext(code,ctx);
for (const [codes,kind] of [
  [[0],"clear"],[[1,2],"partly"],[[3],"cloudy"],[[45,48],"fog"],
  [[51,53,55],"drizzle"],[[56,57,66,67],"ice"],[[61,63,65,80,81,82],"rain"],
  [[71,73,75,77,85,86],"snow"],[[95,96,99],"storm"],[[null,999],"unknown"]
]) for (const code of codes) {
  for (const day of [0,1]) {
    run(`renderWeatherScene({weather_code:${code},is_day:${day}})`);
    assert.equal(nodes["weather-scene"].dataset.kind,kind);
    assert.equal(nodes["weather-scene"].dataset.day,String(Boolean(day)));
    assert.ok(nodes["weather-condition"].textContent);
  }
}
assert.equal(run("weatherScene(0,0).label"),"Clear night");
assert.equal(run("weatherScene(0,1).label"),"Sunny");
run("updateWeatherMotion()");
assert.equal(nodes["weather-scene"].dataset.animate,"true");
run("cfg.animate_weather=false; updateWeatherMotion()");
assert.equal(nodes["weather-scene"].dataset.animate,"false");
run("renderWeatherScene({weather_code:63,is_day:1})");
assert.equal(nodes["weather-scene"].dataset.animate,"false");
assert.equal(nodes["weather-scene"].dataset.kind,"rain");
run("cfg.animate_weather=true; updateWeatherMotion()");
assert.equal(nodes["weather-scene"].dataset.animate,"true");
console.log("Weather scene logic passed");
run('renderWeatherScene({weather_code:0,is_day:1,description:"Fair"})');
assert.equal(nodes["weather-condition"].textContent,"Fair");
assert.equal(run('weatherSourceLabel({current_source:"NWS",timezone:"America/New_York",current:{station:"KUDG",time:"2026-12-30T18:15:00+00:00"}})').includes("NWS · KUDG"),true);
assert.match(run('weatherSourceLabel({current_source:"Open-Meteo",weather_fallback:true,current:{time:"2026-12-30T13:00"}})'),/Fallback/);
