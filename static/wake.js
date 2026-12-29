// Pair with the helper on this browser's own machine, never the remote Homeboard server.
const WAKE_HELPER="http://127.0.0.1:8765";
let wakeEnabled=false,wakeKey="",wakeOwner="",wakePollTimer=null,wakeGeneration=0,wakeBusy=false,wakeOwnedDialog=false,wakeInFlight=false,assistantBusy=false,wakePhrase="",wakeSpeaking=null,wakeSpeechAbort=null,wakeState="paused";

// Strict allowlist: model output is never interpreted as a command.
function classifyAssistant(input){
  const text=String(input||"").trim().replace(/^(?:hey homeboard|hey jarvis)[, ]+/i,"").replace(/^please\s+/i,"").replace(/[.!]+$/,"").trim();
  const lower=text.toLowerCase();
  const duration="(?:\\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|sixty)\\s*(?:hours?|minutes?|seconds?)";
  const timer=new RegExp("^(?:(?:set|start|create)\\s+(?:a\\s+)?timer(?:\\s+for)?|timer(?:\\s+for)?)\\s+("+duration+"(?:(?:\\s+and\\s+|\\s*,?\\s+)"+duration+")*)$","i");
  const t=text.match(timer);
  if(t){const seconds=parseKitchenDuration(t[1]);return {kind:"timer",seconds};}
  const grocery=text.match(/^add\s+(.+?)\s+to\s+(?:the\s+|my\s+)?(?:grocery(?: list)?|groceries|shopping list)$/i);
  if(grocery&&!/[?\r\n]/.test(grocery[1])&&grocery[1].length<=300)return {kind:"grocery",title:grocery[1]};
  const task=text.match(/^(?:add|create)\s+(?:a\s+)?(task|chore|reminder)\s*[:,-]?\s*(.+)$/i);
  if(task&&!/[?\r\n]/.test(task[2]))return {kind:"review",category:task[1].toLowerCase()==="task"?"todo":task[1].toLowerCase(),title:task[2]};
  const commands={
    "show radar":"radar-open","open radar":"radar-open","show weather radar":"radar-open","show the weather radar":"radar-open",
    "show space":"astronomy-open","open space":"astronomy-open","show astronomy":"astronomy-open","open astronomy":"astronomy-open","show the sky":"astronomy-open","sky tonight":"astronomy-open",
    "show converter":"converter-open","open converter":"converter-open","open unit converter":"converter-open",
    "show calendar":"calendar","open calendar":"calendar","show groceries":"groceries","open groceries":"groceries","show recipes":"recipes",
    "next step":"next","next cooking step":"next","previous step":"previous","previous cooking step":"previous"
  };
  if(Object.hasOwn(commands,lower))return {kind:"view",target:commands[lower]};
  return {kind:"question",text:input.trim()};
}
function formatSpokenTimer(seconds){
  const parts=[];
  for(const [unit,n] of [["hour",3600],["minute",60],["second",1]]){const count=Math.floor(seconds/n);if(count)parts.push(count+" "+unit+(count===1?"":"s"));seconds%=n;}
  return parts.join(" ");
}
function wakeStatus(text){
  $("wake-status").textContent=text;
  $("wake-indicator").textContent=wakeBusy?"Assistant working…":wakeEnabled?(wakeState==="listening"?"Mic on · "+(wakePhrase||"wake word"):"Mic · "+wakeState):"Hands-free";
}
function speakOnDevice(){return $("wake-speech").checked;}
async function speakAssistant(text){
  if(!speakOnDevice()||!text)return;
  if(wakeSpeechAbort)wakeSpeechAbort.abort();
  wakeSpeechAbort=new AbortController();
  const controller=wakeSpeechAbort;
  try{
    enableTimerAudio();
    if(timerAudio?.state==="suspended")await Promise.race([timerAudio.resume(),new Promise(resolve=>setTimeout(resolve,2000))]);
    if(!timerAudio||timerAudio.state!=="running")throw new Error("Tap Enable hands-free or Test spoken response to unlock audio.");
    const response=await fetch("/api/assistant/speech",{method:"POST",headers:writeHeaders(),body:JSON.stringify({text:text.slice(0,600)}),signal:controller.signal,cache:"no-store"});
    if(!response.ok){const err=await response.json().catch(()=>({}));throw new Error(err.error||"Local speech unavailable.");}
    const buffer=await timerAudio.decodeAudioData(await response.arrayBuffer());
    if(controller.signal.aborted)return;
    await new Promise((resolve,reject)=>{
      const source=timerAudio.createBufferSource();source.buffer=buffer;source.connect(timerAudio.destination);
      wakeSpeaking=source;source.onended=()=>{if(wakeSpeaking===source)wakeSpeaking=null;resolve();};
      try{source.start();}catch(e){wakeSpeaking=null;reject(e);}
    });
  }catch(e){
    if(!controller.signal.aborted){wakeStatus("Response shown on screen. Speech: "+e.message);if($("voice-dialog").open)$("voice-status").textContent="Speech unavailable: "+e.message;}
  }finally{if(wakeSpeechAbort===controller)wakeSpeechAbort=null;}
}
function closeAssistantDialog(){
  if($("voice-dialog").open)$("voice-dialog").close();
}
async function runAssistant(input,includeContext){
  const command=classifyAssistant(input);
  if(command.kind==="timer"){
    if(!Number.isSafeInteger(command.seconds)||command.seconds<1||command.seconds>86400)return "Choose a timer duration from one second to 24 hours.";
    if(kitchenTimer?.deadline>Date.now())return "A timer is already running. Open Timer to replace it.";
    startKitchenTimer(command.seconds);return "Started a "+formatSpokenTimer(command.seconds)+" timer.";
  }
  if(command.kind==="grocery"){
    const current=await requestJSON("/api/groceries");
    await mealPost("/api/groceries",{week:current.week,action:"add",text:command.title});
    if(activeView==="groceries")await loadGroceries(viewVersion,true);
    return "Added "+command.title+" to the grocery list.";
  }
  if(command.kind==="review"){
    closeAssistantDialog();openFamilyEditor(command.category,null,command.title);return "Review and save your "+command.category+".";
  }
  if(command.kind==="view"){
    const target=command.target;
    if(target==="next"||target==="previous"){
      if(!$("cooking-dialog").open)return "Open guided cooking first.";
      closeAssistantDialog();moveCooking(target==="next"?1:-1);
      return $("cooking-dialog").open?$("cooking-step").textContent:"Cooking complete.";
    }
    closeAssistantDialog();
    if(["calendar","groceries","recipes"].includes(target))selectView(target);
    else $(target).click();
    return "Opened "+(({"radar-open":"weather radar","astronomy-open":"Space","converter-open":"the converter"})[target]||target)+".";
  }
  const result=await requestJSON("/api/assistant",{method:"POST",headers:writeHeaders(),body:JSON.stringify({question:command.text,context:includeContext?assistantContext():""})});
  return result.answer;
}
async function sendAssistant(fromWake=false){
  if(assistantBusy)return;
  const question=$("voice-text").value.trim();
  if(!question){$("voice-status").textContent="Enter or record a question first.";return;}
  assistantBusy=true;const id=++assistantRequest;
  $("assistant-ask").disabled=true;$("voice-record").disabled=true;$("assistant-answer").hidden=true;
  $("voice-status").textContent="Working locally…";
  try{
    const answer=await runAssistant(question,fromWake?$("wake-context").checked:$("assistant-context").checked);
    if(id===assistantRequest&&$("voice-dialog").open){$("assistant-answer").textContent=answer;$("assistant-answer").hidden=false;$("voice-status").textContent="Done.";}
    // Speak command confirmations and general answers, even if navigation closed the dialog.
    if(wakeEnabled&&(id===assistantRequest||classifyAssistant(question).kind!=="question"))await speakAssistant(answer);
  }catch(e){if(id===assistantRequest)$("voice-status").textContent=e.message;if(fromWake&&wakeEnabled)await speakAssistant("I couldn't complete that request.");}
  finally{assistantBusy=false;$("assistant-ask").disabled=false;$("voice-record").disabled=false;}
}
async function wakeRequest(path,listen,key=wakeKey,owner=wakeOwner){
  const response=await fetch(WAKE_HELPER+path,{method:"POST",mode:"cors",credentials:"omit",cache:"no-store",
    targetAddressSpace:"loopback",headers:{"Content-Type":"application/json","X-Homeboard-Wake-Key":key},
    body:JSON.stringify({owner,listen}),signal:AbortSignal.timeout(4000)});
  const data=await response.json();if(!response.ok)throw new Error(data.error||"Wake helper unavailable.");return data;
}
function disableWake(){
  const key=wakeKey,owner=wakeOwner;
  wakeEnabled=false;wakeGeneration++;clearTimeout(wakePollTimer);wakePollTimer=null;
  wakeKey="";wakePhrase="";wakeOwnedDialog=false;wakeBusy=false;wakeState="paused";
  if(wakeSpeechAbort)wakeSpeechAbort.abort();if(wakeSpeaking){try{wakeSpeaking.stop();}catch{}}
  $("wake-enable").disabled=false;$("wake-disable").disabled=true;$("wake-indicator").hidden=true;
  $("wake-key").disabled=false;
  wakeStatus("Hands-free is off.");
  if(key&&owner)wakeRequest("/release",false,key,owner).catch(()=>{});
}
async function pauseWakeForManual(){
  wakeOwnedDialog=false;
  if(wakeEnabled){
    // Stop the helper's audio device before Chromium opens its own capture.
    await wakeRequest("/poll",false).catch(()=>{});
    await new Promise(resolve=>setTimeout(resolve,200));
  }
}
function clipFromWake(encoded){
  if(typeof encoded!=="string"||encoded.length>800000)throw new Error("Invalid wake recording.");
  const bytes=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));
  return new Blob([bytes],{type:"audio/wav"});
}
async function receiveWake(data,generation){
  wakeBusy=true;wakeState="processing";wakeStatus("Wake phrase detected · transcribing…");
  try{
    const result=await requestJSON("/api/voice",{method:"POST",headers:{...writeHeaders(false),"Content-Type":"audio/wav"},body:clipFromWake(data.audio)});
    if(!wakeEnabled||wakeGeneration!==generation||document.hidden)return;
    if(typeof frame!=="undefined"&&!frame.hidden)stopFrame();
    // No actions on empty / suspicious transcription; user can review it.
    if(!$("voice-dialog").open)openLocalAssistant();
    wakeOwnedDialog=true;
    $("voice-text").value=result.text||"";
    if(result.warning||!result.text){
      $("voice-status").textContent=result.warning||"No speech recognized. Try again.";
      await speakAssistant("I didn't catch that. Please try again.");
      return;
    }
    await sendAssistant(true);
  }catch(e){if(wakeEnabled&&wakeGeneration===generation){wakeStatus(e.message);await speakAssistant("I couldn't hear that. Please try again.");}}
  finally{if(wakeGeneration===generation){wakeBusy=false;wakeState="paused";$("wake-indicator").textContent="Mic · paused";}}
}
async function pollWake(){
  if(!wakeEnabled||wakeInFlight)return;
  const generation=wakeGeneration;wakeInFlight=true;
  try{
    const listen=!document.hidden&&!wakeBusy&&!assistantBusy&&!wakeSpeaking&&!wakeSpeechAbort&&
      !($("voice-dialog").open&&!wakeOwnedDialog)&&!voiceStream&&!asleep;
    const data=await wakeRequest("/poll",listen);
    if(generation!==wakeGeneration||!wakeEnabled)return;
    wakePhrase=data.phrase||"wake phrase";wakeState=data.state;
    if(data.audio&&listen&&!document.hidden&&!($("voice-dialog").open&&!wakeOwnedDialog)&&!assistantBusy&&!voiceStream)await receiveWake(data,generation);
    else wakeStatus(data.state==="recording"?"Listening to your command…":data.state==="listening"?"Say "+wakePhrase+".":data.state==="microphone unavailable"?"Microphone unavailable on the Pi. Check helper device selection.":"Hands-free "+data.state+".");
  }catch(e){if(generation===wakeGeneration&&wakeEnabled){wakeState="offline";wakeStatus("Wake helper: "+e.message+" · retrying.");}}
  finally{wakeInFlight=false;if(wakeEnabled){clearTimeout(wakePollTimer);wakePollTimer=setTimeout(pollWake,900);}}
}
async function enableWake(){
  if(wakeEnabled)return;
  const key=$("wake-key").value.trim();
  if(key.length<24){wakeStatus("Enter the pairing key shown on your Pi.");return;}
  enableTimerAudio();wakeKey=key;wakeOwner=crypto.randomUUID?.()||String(Math.random())+Date.now();
  wakeEnabled=true;wakeGeneration++;$("wake-enable").disabled=true;$("wake-disable").disabled=false;$("wake-key").disabled=true;$("wake-indicator").hidden=false;
  wakeState="connecting";wakeStatus("Connecting to the local Pi helper…");pollWake();
}
function initWake(){
  if(!sessionInfo.authenticated)return;
  $("wake-settings").hidden=false;$("wake-enable").onclick=enableWake;$("wake-disable").onclick=disableWake;$("wake-indicator").onclick=disableWake;
  $("wake-test-speech").onclick=async()=>{enableTimerAudio();if(wakeEnabled)await wakeRequest("/poll",false).catch(()=>{});await speakAssistant("Homeboard local speech is working.");};
  $("voice-dialog").addEventListener("close",()=>{wakeOwnedDialog=false;});
  document.addEventListener("visibilitychange",()=>{if(wakeEnabled&&document.hidden){wakeState="paused";wakeStatus("Paused while this page is hidden.");wakeRequest("/poll",false).catch(()=>{});}});
  window.addEventListener("pagehide",()=>{if(wakeEnabled)disableWake();});
}
