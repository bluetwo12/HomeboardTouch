const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const ctx=vm.createContext({});vm.runInContext(fs.readFileSync(path.join(__dirname,"../static/extras.js"),"utf8"),ctx);
const run=x=>vm.runInContext(x,ctx);
for(const [expr,expected] of [
 ['kitchenConvert(1,"volume","US cup","US tbsp")',16],
 ['kitchenConvert(1,"volume","US tbsp","US tsp")',3],
 ['kitchenConvert(16,"mass","oz (weight)","lb")',1],
 ['kitchenConvert(212,"temperature","°F","°C")',100],
 ['kitchenConvert(-40,"temperature","°C","°F")',-40],
 ['kitchenConvert(1,"volume","US cup","g")',null],
 ['kitchenConvert(-1,"mass","g","kg")',null]
]){const result=run(expr);if(expected===null)assert.equal(result,null);else assert.ok(Math.abs(result-expected)<1e-8,expr);}
for(const [date,season] of [["2026-10-15","halloween"],["2026-12-24","christmas"],["2026-12-28","newyear"],["2027-01-12","winter"],["2027-05-05","spring"],["2027-07-05","summer"]])assert.equal(run(`seasonalTheme(new Date("${date}T12:00:00"),"auto")`),season);
assert.equal(run('seasonalTheme(new Date(),"off")'),"off");
assert.equal(run('lunarEstimate(new Date(NEW_MOON_EPOCH)).lit'),0);
assert.equal(run('lunarEstimate(new Date(NEW_MOON_EPOCH+SYNODIC_MONTH*86400000/2)).lit'),100);
assert.ok(run('lunarEstimate(new Date()).milestones.every(x=>x.days>0&&x.days<=SYNODIC_MONTH)'));
console.log("Kitchen conversion, seasonal, and lunar logic passed");
const nodes={};
function fake(id){return nodes[id]??=( {textContent:"",disabled:false,children:[],open:false,
  replaceChildren(...children){this.children=children;},showModal(){this.open=true;},close(){this.open=false;} });}
ctx.$=fake;ctx.el=(tag,cls,text)=>({textContent:text});
run('openGuidedCooking({title:"Test meal",steps:["First","Second"]},["2 cups flour"])');
assert.equal(fake("cooking-step").textContent,"First");assert.equal(fake("cooking-prev").disabled,true);
assert.equal(fake("cooking-ingredients").children[0].textContent,"2 cups flour");
run("moveCooking(1)");assert.equal(fake("cooking-step").textContent,"Second");
run("moveCooking(-1)");assert.equal(fake("cooking-step").textContent,"First");
run("moveCooking(1);moveCooking(1)");assert.equal(fake("cooking-progress").textContent,"Recipe complete");
run("moveCooking(1)");assert.equal(fake("cooking-dialog").open,false);
console.log("Guided cooking step navigation passed");
