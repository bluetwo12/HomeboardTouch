const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const code = fs.readFileSync("static/keyboard.js","utf8");
const begin = code.indexOf("  function insertValue(");
const end = code.indexOf("\n  function hide()",begin);
const context = vm.createContext({});
vm.runInContext(code.slice(begin,end),context);
function edit(value,start,end,key,limit=-1) {
  return JSON.parse(JSON.stringify(context.insertValue(value,start,end,key,limit)));
}
assert.deepEqual(edit("abd",2,2,"c"),{value:"abcd",caret:3});
assert.deepEqual(edit("abc",0,2,"Z"),{value:"Zc",caret:1});
assert.deepEqual(edit("abc",3,3,"Backspace"),{value:"ab",caret:2});
assert.deepEqual(edit("a😀",3,3,"Backspace"),{value:"a",caret:1});
assert.deepEqual(edit("abc",0,0,"Backspace"),{value:"abc",caret:0});
assert.deepEqual(edit("abc",3,3,"d",3),{value:"abc",caret:3});
assert.deepEqual(edit("abc",1,2,"\n"),{value:"a\nc",caret:2});
console.log("Touch keyboard editing tests passed");
