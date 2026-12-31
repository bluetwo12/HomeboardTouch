const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const source=fs.readFileSync(require("node:path").join(__dirname,"../static/household.js"),"utf8");
const elements={};
const context=vm.createContext({URL,location:{origin:"https://homeboard.example"},sessionInfo:{authenticated:true},IS_KIOSK:false,activeView:"calendar",document:{hidden:false,addEventListener(){}},window:{addEventListener(){}},asleep:false,$(id){return elements[id] ||= {hidden:true,removeAttribute(attr){delete this[attr]}};}});
vm.runInContext(source.slice(source.indexOf("// Blue Iris stays responsible")),context);
const run=code=>vm.runInContext(code,context);
assert.equal(run('safeCameraShortcut("https://camera.example/ui3.htm")'),"https://camera.example/ui3.htm");
for(const invalid of ["http://camera.example","javascript:alert(1)","https://u:p@camera.example","https://homeboard.example/ui3.htm","https://camera.example/?session=secret"]){
  assert.equal(run("safeCameraShortcut("+JSON.stringify(invalid)+")"),"");
}
run('updateCameraShortcut("https://camera.example/ui3.htm"); initCameraShortcut()');
assert.equal(elements["camera-tab"].hidden,false);
assert.equal(elements["camera-external"].hidden,false);
run('IS_KIOSK=true; updateCameraShortcut("https://camera.example/ui3.htm"); initCameraShortcut()');
assert.equal(elements["camera-external"].hidden,true);
assert.equal(elements["camera-external"].href,undefined);
run('IS_KIOSK=false; updateCameraShortcut("https://camera.example/ui3.htm")');
assert.equal(elements["camera-external"].hidden,false);
elements["camera-embed"].onclick();
assert.equal(elements["camera-frame"].src,"https://camera.example/ui3.htm");
assert.equal(elements["camera-frame"].hidden,false);
elements["camera-embed"].onclick();
assert.equal(elements["camera-frame"].src,undefined);
run('updateCameraShortcut("")');
assert.equal(elements["camera-tab"].hidden,true);
console.log("Blue Iris shortcut validation and lifecycle passed");
