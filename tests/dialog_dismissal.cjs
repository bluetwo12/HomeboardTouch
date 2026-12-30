const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const path=require("node:path");
const root=path.join(__dirname,"../static");
const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
const css=fs.readFileSync(path.join(root,"dialogs.css"),"utf8");
const dialogs=[...html.matchAll(/<dialog([^>]*)>([\s\S]*?)<\/dialog>/g)];
assert.ok(dialogs.length>=17);
for(const [,attrs,body] of dialogs){
  assert.match(attrs,/dialog-dismissible/);
  assert.equal((body.match(/data-dialog-dismiss/g)||[]).length,1);
  assert.match(body,/class="dialog-header"/);
  assert.match(body,/type="button" data-dialog-dismiss aria-label=/);
  assert.match(attrs,/aria-label(?:ledby)?=/);
}
assert.match(css,/position:sticky/);
assert.match(css,/width:44px/);

let now=0,controls={},observers=[];
class Node {
  constructor(){this.handlers={};this.disabled=false;}
  addEventListener(name,fn){(this.handlers[name]??=[]).push(fn);}
  dispatchEvent(e){for(const fn of this.handlers[e.type]||[])fn(e);return !e.defaultPrevented;}
}
class Dialog extends Node {
  constructor(id=""){super();this.open=true;this.dataset={dismissBlockedBy:id};this.button=new Node();this.closes=0;}
  querySelector(){return this.button;}
  getBoundingClientRect(){return {left:100,right:500,top:100,bottom:700};}
  close(){this.open=false;this.closes++;this.dispatchEvent(new Event("close"));}
}
const ctx=vm.createContext({Event,performance:{now:()=>now},document:{getElementById:id=>controls[id]},MutationObserver:class {
  constructor(fn){this.fn=fn;observers.push(fn);}observe(){}
}});
vm.runInContext(fs.readFileSync(path.join(root,"dialogs.js"),"utf8"),ctx);
function add(id){const d=new Dialog(id);ctx.dialog=d;vm.runInContext("setupDialogDismissal(dialog)",ctx);return d;}
function event(d,type,x=70,y=90,pointerType="touch",target=d){
  const e={type,target,clientX:x,clientY:y,button:0,isPrimary:true,pointerId:1,pointerType,defaultPrevented:false,
    preventDefault(){this.defaultPrevented=true;},stopPropagation(){}};
  d.dispatchEvent(e);return e;
}
function tap(d,x=70,y=90,type="touch",target=d){
  event(d,"pointerdown",x,y,type,target);
  event(d,"pointerup",x,y,type,target);
  return event(d,"click",x,y,type,target);
}
let d=add();
assert.equal(tap(d).defaultPrevented,true);
assert.equal(d.open,true,"one tap won't dismiss");
now+=180;tap(d);
assert.equal(d.open,false,"two touch taps dismiss");
d=add();tap(d,70,90,"mouse");now+=200;tap(d,70,90,"mouse");assert.equal(d.open,false,"mouse double-click");
d=add();tap(d);now+=501;tap(d);assert.equal(d.open,true,"slow taps remain open");
d=add();tap(d);now+=100;tap(d,550,750);assert.equal(d.open,true,"widely separated taps remain open");
d=add();tap(d);now+=100;tap(d,150,150);now+=100;tap(d);assert.equal(d.open,true,"interior click resets sequence");
d=add();tap(d);event(d,"pointerdown",70,90);event(d,"pointerup",70,160);event(d,"click",70,160);assert.equal(d.open,true,"drag is not a tap");
d=add();tap(d);event(d,"pointercancel");now+=100;tap(d);assert.equal(d.open,true,"cancelled touch resets gesture");
d=add();d.button.dispatchEvent(new Event("click"));assert.equal(d.open,false,"X closes");
d=add();d.addEventListener("cancel",e=>e.preventDefault());d.button.dispatchEvent(new Event("click"));assert.equal(d.open,true,"native cancel guard honored");
controls.saving=new Node();controls.saving.disabled=true;d=add("saving");assert.equal(d.button.disabled,true);
tap(d);now+=100;tap(d);assert.equal(d.open,true,"busy state cannot dismiss");
controls.saving.disabled=false;observers.forEach(fn=>fn());assert.equal(d.button.disabled,false);d.button.dispatchEvent(new Event("click"));assert.equal(d.open,false);
d=add();d.requestClose=()=>{d.requested=true;d.close();};d.button.dispatchEvent(new Event("click"));assert.equal(d.requested,true,"uses native requestClose when supported");
const parent=add(),child=add();tap(child);now+=100;tap(child);assert.equal(parent.open,true);assert.equal(child.open,false);
console.log("All dialog headers, touch/mouse dismissal, cancel guards and nested dialog logic passed");
