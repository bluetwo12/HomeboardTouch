const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
function node() {
  return {hidden:true,open:false,events:{},attrs:{},value:"SOUTHEAST",
    addEventListener(name,fn){this.events[name]=fn;},
    setAttribute(name,value){this.attrs[name]=value;},
    removeAttribute(name){delete this[name];},
    showModal(){this.open=true;},
    close(){this.open=false;this.events.close();}};
}
const ids=["weather-radar-dialog","radar-image","radar-area","radar-status","radar-animation","radar-open","radar-refresh"];
const nodes=Object.fromEntries(ids.map(id=>[id,node()]));
const dialog=nodes["weather-radar-dialog"],image=nodes["radar-image"],toggle=nodes["radar-animation"],area=nodes["radar-area"];
let intervals=new Set(), next=0, resets=0;
const doc=node();doc.hidden=false;
const ctx=vm.createContext({$:id=>nodes[id],document:doc,window:{matchMedia:()=>({matches:false})},
  setInterval:(fn,ms)=>{assert.equal(ms,300000);intervals.add(++next);return next;},
  clearInterval:id=>intervals.delete(id),resetIdle:()=>resets++});
vm.runInContext(fs.readFileSync(path.join(__dirname,"../static/weather-radar.js"),"utf8"),ctx);
const run=code=>vm.runInContext(code,ctx);
assert.equal(run('weatherRadarUrl("SOUTHEAST", true, 42)'),"https://radar.weather.gov/ridge/standard/SOUTHEAST_loop.gif?t=42");
assert.equal(run('weatherRadarUrl("KCAE", false, 42)'),"https://radar.weather.gov/ridge/standard/KCAE_0.gif?t=42");
assert.match(run('weatherRadarUrl("https://evil.example", false, 42)'),/SOUTHEAST_0.gif/);
run("setupWeatherRadar()");
assert.equal(image.src,undefined);
assert.equal(intervals.size,0);
nodes["radar-open"].events.click();
assert.equal(dialog.open,true);
assert.match(image.src,/SOUTHEAST_loop.gif/);
assert.equal(intervals.size,1);
image.onload();
assert.equal(image.hidden,false);
area.value="KCAE";area.events.change();
assert.match(image.src,/KCAE_loop.gif/);
toggle.events.click();assert.match(image.src,/KCAE_0.gif/);
image.onerror();assert.match(nodes["radar-status"].textContent,/unavailable/);
nodes["radar-refresh"].events.click();image.onload();
doc.hidden=true;doc.events.visibilitychange();
assert.equal(image.src,undefined);assert.equal(intervals.size,0);
doc.hidden=false;doc.events.visibilitychange();assert.equal(intervals.size,1);
dialog.close();assert.equal(image.src,undefined);assert.equal(intervals.size,0);assert.equal(resets,1);
console.log("Weather radar logic passed");
