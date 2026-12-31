const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../static/meals.js'),'utf8');
const select={value:'',hidden:true,options:[],replaceChildren(...options){this.options=options;this.value='';}};
const more={hidden:true,textContent:''},note={textContent:''};
const row={walmartProducts:Array.from({length:20},(_,i)=>({title:`Product ${i+1}`,product:String(i+1)})),querySelector(selector){return {'.walmart-candidates':select,'.walmart-more':more,'.walmart-search-status':note}[selector];}};
function Option(title,value){this.title=title;this.value=value;}
const ctx=vm.createContext({row,Option});
vm.runInContext(source.slice(source.indexOf('function renderWalmartCandidates('),source.indexOf('async function findWalmartMatches(')),ctx);
vm.runInContext('renderWalmartCandidates(row)',ctx);
assert.equal(select.options.length,6);assert.equal(more.hidden,false);assert.equal(more.textContent,'Show more (15)');
select.value='3';vm.runInContext('renderWalmartCandidates(row,true)',ctx);
assert.equal(select.options.length,21);assert.equal(select.value,'3');assert.equal(more.hidden,true);
row.walmartProducts=[];vm.runInContext('renderWalmartCandidates(row)',ctx);
assert.equal(select.hidden,true);assert.equal(more.hidden,true);
console.log('Walmart result expansion passed');
