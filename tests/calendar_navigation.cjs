// Run without Chromium: exercise the real month navigation logic with a fake clock.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const source = fs.readFileSync(path.join(__dirname,"../static/app.js"),"utf8");
const pending = [];
let now = 1000000, timer = null, timerDelay = 0;
const ctx = vm.createContext({
  console,
  Date: class extends Date { static now() { return now; } },
  setTimeout(fn,ms) { timer=fn; timerDelay=ms; return 1; },
  clearTimeout() { timer=null; },
  requestJSON(url) { return new Promise(resolve=>pending.push({url,resolve})); }
});
vm.runInContext(source.slice(0,source.indexOf("async function getJSON")) +
  source.slice(source.indexOf("const MAX_MONTH_OFFSET"),source.indexOf("function renderCalendar()")) +
  '\nfunction renderCalendar() {}\ncal = {month:"2026-12-01"};',ctx);
const run = code=>vm.runInContext(code,ctx);
// Shared dashboard, calendar, sunrise and screensaver clock format.
run("cfg.clock_24h=false");
for (const [h,m,expected] of [[0,0,"12:00 AM"],[9,5,"9:05 AM"],[12,0,"12:00 PM"],[23,59,"11:59 PM"]]) {
  assert.equal(run(`fmtTime(new Date(2026,11,28,${h},${m}))`),expected);
}
run("cfg.clock_24h=true");
assert.equal(run("fmtTime(new Date(2026,11,28,0,5))"),"00:05");
assert.equal(run("fmtTime(new Date(2026,11,28,23,59))"),"23:59");
(async()=>{
  run("moveMonth(1)");
  assert.equal(run("browsedMonth"),"2027-01");
  assert.equal(timerDelay,180000);
  run("moveMonth(1)");
  assert.equal(run("browsedMonth"),"2027-02");
  assert.equal(pending[1].url,"/api/calendar?month=2027-02");
  pending[1].resolve({month:"2027-02-01",errors:[]});
  await new Promise(setImmediate);
  pending[0].resolve({month:"2027-01-01",errors:[]});
  await new Promise(setImmediate);
  assert.equal(run("browseCal.month"),"2027-02-01");
  now+=120000;
  run("checkMonthActivity()");
  assert.equal(timerDelay,180000);
  assert.equal(run("browsedMonth"),"2027-02");
  now+=180001;
  timer();
  assert.equal(run("browsedMonth"),null);
  assert.equal(run("browseCal"),null);
  run("cfg.calendar_return_minutes=1; moveMonth(-1)");
  assert.equal(timerDelay,60000);
  assert.equal(run("browsedMonth"),"2026-11");
  now+=60001;
  // If a sleeping/hidden tab delays a callback, renewed interaction still returns home.
  run("checkMonthActivity()");
  assert.equal(run("browsedMonth"),null);
  pending[2].resolve({month:"2026-11-01",errors:[]});
  await new Promise(setImmediate);
  assert.equal(run("browseCal"),null);
  run("browsedMonth='2028-12'; moveMonth(1)");
  assert.equal(run("browsedMonth"),"2028-12");
  run("returnToCurrentMonth()");
  assert.equal(run("browsedMonth"),null);
  console.log("Calendar navigation logic passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
