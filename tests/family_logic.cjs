const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const source=fs.readFileSync(path.join(__dirname,"../static/family.js"),"utf8");
const ctx=vm.createContext({});
vm.runInContext(source.slice(source.indexOf("function parseKitchenDuration"),source.indexOf("function reviewVoice")),ctx);
for(const [text,seconds] of [["set a timer for five minutes",300],["1 hour 30 minutes",5400],["10 seconds",10],["no duration",0],["set a timer for twenty minutes",1200]])assert.equal(vm.runInContext("parseKitchenDuration("+JSON.stringify(text)+")",ctx),seconds);
console.log("Kitchen voice command duration tests passed");
