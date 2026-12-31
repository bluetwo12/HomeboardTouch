const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const family=fs.readFileSync(path.join(__dirname,"../static/family.js"),"utf8");
const ctx=vm.createContext({});
vm.runInContext(family.slice(family.indexOf("function parseKitchenDuration"),family.indexOf("function reviewVoice")),ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname,"../static/wake.js"),"utf8"),ctx);
function command(text){return JSON.parse(JSON.stringify(vm.runInContext("classifyAssistant("+JSON.stringify(text)+")",ctx)));}
assert.deepEqual(command("Set a timer for five minutes."),{kind:"timer",seconds:300});
assert.deepEqual(command("Hey Jarvis, start timer for 1 hour and 30 minutes"),{kind:"timer",seconds:5400});
assert.deepEqual(command("Add milk to my grocery list."),{kind:"grocery",title:"milk"});
assert.deepEqual(command("next cooking step"),{kind:"view",target:"next"});
assert.deepEqual(command("show weather radar"),{kind:"view",target:"radar-open"});
assert.equal(command("delete all calendar entries").kind,"question");
assert.equal(command("How do I set a timer for 5 minutes?").kind,"question");
assert.equal(command("set a timer for five minutes tomorrow").kind,"question");
assert.equal(command("add a chore wash dishes").kind,"review");
assert.equal(command("what's for dinner?").kind,"question");
assert.equal(command("can you add milk to groceries?").kind,"question");
console.log("Unified assistant command routing passed");
