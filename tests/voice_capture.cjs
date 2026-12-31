const assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm"),path=require("node:path");
const source=fs.readFileSync(path.join(__dirname,"../static/family.js"),"utf8");
const nodes={};
const $=id=>nodes[id]??={hidden:false,disabled:false,value:"",open:true,options:[],
  pause(){},load(){},removeAttribute(name){delete this[name]},
  replaceChildren(...options){this.options=options;},add(option){this.options.push(option);}};
let recorder,posts=0,stops=0,released=0,chosen;
class Recorder{
  static isTypeSupported(){return true;}
  constructor(stream,options){this.state="inactive";this.mimeType=options.mimeType;recorder=this;}
  start(){this.state="recording";}
  stop(){this.state="inactive";this.ondataavailable({data:new Blob(["voice"],{type:this.mimeType})});this.pending=this.onstop();}
}
const track={label:"TONOR test",stop(){stops++;}};
const ctx=vm.createContext({$,window:{MediaRecorder:Recorder},MediaRecorder:Recorder,Blob,
  navigator:{mediaDevices:{
    async getUserMedia(options){chosen=options.audio.deviceId?.exact;return {getTracks:()=>[track],getAudioTracks:()=>[track]};},
    async enumerateDevices(){return [{kind:"audioinput",deviceId:"mic",label:"TONOR test"}];}}},
  localStorage:{getItem(){return null;}},
  Option:class{constructor(label,value){this.label=label;this.value=value;}},
  URL:{createObjectURL:()=>"blob:test",revokeObjectURL(){released++;}},
  requestJSON:async(url,opts)=>{posts++;assert.equal(url,"/api/voice");assert.equal(opts.body.size,5);return {text:"Set a timer",diagnostics:{seconds:1,peak_dbfs:-18,rms_dbfs:-25,gain:1}};},
  writeHeaders:()=>({}),setTimeout:()=>1,clearTimeout(){},clearInterval(){}});
vm.runInContext(source.slice(source.indexOf("let voiceRecorder="),source.indexOf("function parseKitchenDuration")),ctx);
(async()=>{
  $("voice-device").value="mic";
  await vm.runInContext("recordVoice()",ctx);
  assert.equal(chosen,"mic");assert.equal(recorder.state,"recording");
  await vm.runInContext("recordVoice()",ctx);
  await recorder.pending;
  assert.equal(posts,1);assert.equal($("voice-text").value,"Set a timer");
  assert.equal($("voice-playback").hidden,false);
  assert.equal($("voice-download").download,"microphone-test.webm");
  assert.equal($("voice-record").disabled,false);
  await vm.runInContext("recordVoice()",ctx);
  $("voice-dialog").open=false;
  vm.runInContext("cancelVoice()",ctx);
  await recorder.pending;
  assert.equal(posts,1);assert.ok(stops>=2);assert.ok(released>=1);
  console.log("Voice capture, replay, device selection and cancellation passed");
})().catch(error=>{console.error(error);process.exitCode=1;});
