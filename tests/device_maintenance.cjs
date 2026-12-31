const assert = require("node:assert/strict"), fs=require("node:fs"), vm=require("node:vm");
const elems = {}, requests=[];
const context=vm.createContext({
  IS_KIOSK:true, sessionInfo:{authenticated:true}, activeView:"settings", asleep:false,
  document:{hidden:false,addEventListener(){}}, window:{addEventListener(){}},
  location:{reload(){requests.push("reload")}}, AbortSignal,
  $(id){return elems[id] ||= {hidden:true,value:"",textContent:""};},
  fetch:async(url,options)=>{requests.push({url,options});return {ok:true,json:async()=>url.endsWith("/status")?{device:{temperature_c:42,memory_used_mb:512,memory_total_mb:4096,wifi:{signal_dbm:-63,frequency_mhz:2412,ssid:"LAN"}}}:{ok:true}};}
});
const run=code=>vm.runInContext(code,context);
run(fs.readFileSync(require("node:path").join(__dirname,"../static/device-maintenance.js"),"utf8"));
(async()=>{
  run("initDeviceMaintenance()");
  assert.equal(elems["device-maintenance"].hidden,false);
  await run('runMaintenance("exit")');
  assert.equal(requests.length,0);
  elems["maintenance-pin"].value="01234567";
  run('confirmMaintenance("exit")');
  assert.equal(elems["maintenance-confirm"].hidden,false);
  assert.equal(requests.length,0);
  elems["maintenance-confirm-no"].onclick();
  assert.equal(elems["maintenance-pin"].value,"");
  elems["maintenance-pin"].value="01234567";
  await run('runMaintenance("status")');
  assert.equal(requests[0].url,"http://127.0.0.1:8767/status");
  assert.equal(requests[0].options.headers["X-Homeboard-Maintenance-Pin"],"01234567");
  assert.equal(elems["maintenance-pin"].value,"");
  assert.equal(elems["maintenance-signal"].textContent,"-63 dBm");
  elems["maintenance-pin"].value="01234567";
  run('confirmMaintenance("reboot")');
  await elems["maintenance-confirm-yes"].onclick();
  assert.equal(requests[1].url,"http://127.0.0.1:8767/reboot");
  elems["maintenance-pin"].value="01234567";
  run('activeView="calendar"; clearDeviceMaintenance()');
  await run('runMaintenance("exit")');
  assert.equal(elems["maintenance-pin"].value,"");
  assert.equal(requests.length,2);
  run("IS_KIOSK=false; initDeviceMaintenance()");
  assert.equal(elems["device-maintenance"].hidden,true);
  console.log("Pi maintenance UI local-only PIN and confirmation tests passed");
})().catch(err=>{console.error(err);process.exitCode=1;});
