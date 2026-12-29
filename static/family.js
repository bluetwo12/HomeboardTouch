// Family tools use the same household sign-in, not separate private accounts.
let familyData = null, familyEditing = null, familyFilter = "", familyBusy = false, layoutDraft=null, familyRequest=0;
const widgetNames = {clock:"Clock and date",now:"Current weather",astro:"Sunrise, moon & space",steps:"Steps",packages:"Deliveries",spotify:"Spotify","family-summary":"Family summary","timer-widget":"Kitchen timer"};
const familyPost = data => requestJSON("/api/family",{method:"POST",headers:writeHeaders(),body:JSON.stringify(data)});
function familyCalendarMatch(event) {
  if (!familyFilter) return true;
  const profile=familyData?.profiles.find(p=>p.id===familyFilter);
  if (!profile) return true;
  if (event.source==="meal") return true;
  return (event.calendarSources||[event.calendarId||event.calendar]).some(id=>profile.calendars.includes(id));
}
function familyCalendarColor(event) {
  const sources=event.calendarSources||[event.calendarId||event.calendar];
  const matches=familyData?.profiles.filter(p=>p.calendars.some(id=>sources.includes(id)))||[];
  const selected=matches.find(p=>p.id===familyFilter);
  return selected?.color || (matches.length===1?matches[0].color:event.color);
}
function familyWidget(id) { return $(id==="clock"?"clock-widget":id); }
function applyFamilyLayout(layout) {
  if (!Array.isArray(layout)) return;
  for(const item of layout) {
    const node = familyWidget(item.id);
    if (!node) continue;
    node.classList.toggle("widget-disabled",!item.visible);
    node.classList.toggle("widget-compact",item.size==="compact");
    node.classList.toggle("widget-large",item.size==="large");
    $("side").append(node);
  }
}
function familyButton(text,fn,cls="secondary") {
  const b=el("button",cls,text); b.type="button"; b.onclick=fn;return b;
}
function familyProfile(id) { return familyData?.profiles.find(p=>p.id===id); }
function dayCount(value) {
  const a=localDate(value),b=localDate(familyData?.today||dateKey(new Date()));
  return Math.round((a-b)/86400000);
}
function countdownLabel(value) {
  const days=dayCount(value);
  return days===0?"Today":days>0?days+" day"+(days===1?"":"s")+" left":Math.abs(days)+" day"+(days===-1?"":"s")+" ago";
}
function renderFamilySummary() {
  if (!familyData) return;
  const container=$("family-summary");
  const pending=familyData.tasks.filter(t=>!t.done&&(!t.due||t.due<=familyData.today));
  container.replaceChildren(el("strong",null,"Family"));
  container.append(el("p",null,pending.length+" open task"+(pending.length===1?"":"s")));
  for(const a of familyData.announcements.slice(-2).reverse()) container.append(el("p",null,a.title+(a.body?" · "+a.body:"")));
  for(const c of familyData.countdowns.filter(c=>dayCount(c.date)>=0).sort((a,b)=>a.date.localeCompare(b.date)).slice(0,2)) container.append(el("p",null,c.title+" · "+countdownLabel(c.date)));
  container.append(familyButton("Open family",()=>selectView("family")));
  container.hidden=false;
}
function renderFamilyFilter() {
  const select=$("family-calendar-filter");
  const profiles=familyData?.profiles.filter(p=>p.calendars.length)||[];
  if(!profiles.some(p=>p.id===familyFilter)) familyFilter="";
  select.replaceChildren(new Option("Everyone",""),...profiles.map(p=>new Option(p.title,p.id)));
  select.value=familyFilter; select.hidden=!profiles.length;
}
function renderFamilyLayout() {
  const target=$("family-layout"); target.replaceChildren();
  if (!layoutDraft) return;
  layoutDraft.forEach((widget,index)=>{
    const row=el("div","widget-row"),label=el("label","check-line"),check=el("input");
    row.dataset.widget=widget.id;
    check.type="checkbox";check.checked=widget.visible;check.onchange=()=>widget.visible=check.checked;
    label.append(check,widgetNames[widget.id]||widget.id);
    const size=el("select");size.setAttribute("aria-label","Size of "+widgetNames[widget.id]);
    for(const value of ["compact","normal","large"]) size.add(new Option(value,value));
    size.value=widget.size;size.onchange=()=>widget.size=size.value;
    const move=direction=>{[layoutDraft[index],layoutDraft[index+direction]]=[layoutDraft[index+direction],layoutDraft[index]];renderFamilyLayout();};
    const up=familyButton("↑",()=>move(-1)),down=familyButton("↓",()=>move(1));
    up.disabled=index===0;down.disabled=index===layoutDraft.length-1;
    up.setAttribute("aria-label","Move "+widgetNames[widget.id]+" up");down.setAttribute("aria-label","Move "+widgetNames[widget.id]+" down");
    row.append(label,size,up,down);target.append(row);
  });
}
function renderFamily() {
  if (!familyData) return;
  const target=$("family-lists");target.replaceChildren();renderRewards();
  const groups=[
    ["Family members","profile","profiles",familyData.profiles],
    ["Chores","chore","tasks",familyData.tasks.filter(x=>x.category==="chore")],
    ["To-do lists","todo","tasks",familyData.tasks.filter(x=>x.category==="todo").sort((a,b)=>a.list.localeCompare(b.list))],
    ["Reminders","reminder","tasks",familyData.tasks.filter(x=>x.category==="reminder")],
    ["Announcements","announcement","announcements",familyData.announcements],
    ["Countdowns","countdown","countdowns",familyData.countdowns]
  ];
  for(const [heading,type,kind,items] of groups) {
    const group=el("section","family-group"),header=el("div","family-group-header");
    header.append(el("h2",null,heading),familyButton("+ Add",()=>openFamilyEditor(type)));
    group.append(header);
    if(!items.length) group.append(el("p",null,"No items yet."));
    for(const item of items) {
      const row=el("div","family-row"),content=el("div","family-content");
      if(kind==="tasks"){
        const check=el("input");check.type="checkbox";check.checked=item.done;check.setAttribute("aria-label","Complete "+item.title);
        check.onchange=()=>familyChange({action:"complete",kind,id:item.id,done:check.checked});row.append(check);
      }
      const title=el("strong",item.done?"done":"",kind==="profiles"&&item.avatar?item.avatar+" "+item.title:item.title);
      if(kind==="profiles"){const dot=el("span","dot");dot.style.background=item.color;dot.style.display="inline-block";dot.style.width="12px";dot.style.height="12px";dot.style.marginRight="7px";content.append(dot);}
      content.append(title);
      const member=familyProfile(item.assignee);
      const details=kind==="tasks"?[item.list,member?.title,item.recurrence,item.points?item.points+" pts":"",item.due?"Due "+item.due:""].filter(Boolean).join(" · "):
        kind==="countdowns"?countdownLabel(item.date)+" · "+item.date:kind==="announcements"?item.body:kind==="profiles"?item.calendars.length+" calendars · "+(item.points||0)+" pts":"";
      if(details){const meta=el("small",null,details);if(member)meta.style.borderLeft="3px solid "+member.color; if(member)meta.style.paddingLeft="6px";content.append(meta);}
      row.append(content,familyButton("Edit",()=>openFamilyEditor(type,item)),familyButton("Delete",()=>{if(confirm("Delete "+item.title+"?"))familyChange({action:"delete",kind,id:item.id});}));
      group.append(row);
    }
    target.append(group);
  }
}
function acceptFamily(data) {
  familyData=data;renderFamilyFilter();renderFamilySummary();
  if(activeView==="family")renderFamily();
  if(cal)renderCalendar();
}
async function loadDashboardLayout(version=viewVersion) {
  if(!sessionInfo.authenticated)return;
  $("family-layout-section").hidden=false;
  $("family-layout-save").disabled=true;
  $("family-layout-status").textContent="Loading dashboard layout…";
  try {
    const data=await requestJSON("/api/family");
    if(version!==viewVersion||activeView!=="settings")return;
    layoutDraft=JSON.parse(JSON.stringify(data.layout));renderFamilyLayout();
    $("family-layout-save").disabled=false;$("family-layout-status").textContent="";
  }catch(e){if(version===viewVersion)$("family-layout-status").textContent=e.message;}
}
async function loadFamily() {
  if(!sessionInfo.authenticated||familyBusy)return;
  const seq=++familyRequest;
  try {
    const data=await requestJSON("/api/family");
    if(familyBusy||seq!==familyRequest)return;
    if(JSON.stringify(data)!==JSON.stringify(familyData))acceptFamily(data);
    if(activeView==="family")$("family-status").textContent="";
  }catch(e){if(activeView==="family")$("family-status").textContent=e.message;}
}
async function familyChange(data,throwError=false){
  if(familyBusy){if(throwError)throw new Error("Please wait.");return;}
  familyBusy=true;
  ++familyRequest;
  try{const result=await familyPost(data);acceptFamily(result);$("family-status").textContent="Saved.";}
  catch(e){$("family-status").textContent=e.message;if(familyData)renderFamily();if(throwError)throw e;}
  finally{familyBusy=false;}
}
function editFamilyFields(){
  const kind=$("family-kind").value,task=["todo","chore","reminder"].includes(kind);
  $("family-task-fields").hidden=!task;
  $("family-date-label").hidden=!(task||kind==="countdown");
  $("family-date").required=kind==="countdown";
  $("family-profile-fields").hidden=kind!=="profile";
  $("family-body-label").hidden=kind!=="announcement";
  $("family-cost-label").hidden=kind!=="reward";
}
function openFamilyEditor(type="todo",item=null,title=""){
  familyEditing=item;
  $("family-kind").value=type;$("family-kind").disabled=!!item;
  $("family-title").value=item?.title||title;
  $("family-list-name").value=item?.list||"Household";
  $("family-repeat").value=item?.recurrence||(type==="chore"?"daily":"once");
  $("family-points").value=item?.points??(type==="chore"?10:0);$("family-cost").value=item?.cost??50;
  $("family-date").value=item?.date||item?.due||"";
  $("family-avatar").value=item?.avatar||"";$("family-color").value=item?.color||"#a8d4ff";
  $("family-body").value=item?.body||"";
  $("family-assignee").replaceChildren(new Option("Anyone",""),...(familyData?.profiles||[]).map(p=>new Option(p.title,p.id)));
  $("family-assignee").value=item?.assignee||"";
  const choices=$("family-calendar-choices");choices.replaceChildren();
  const calendars=new Map();
  for(const account of googleStatus.accounts||[])for(const c of account.selected||[])calendars.set(c.id,c.name);
  for(const id of item?.calendars||[])if(!calendars.has(id))calendars.set(id,id);
  for(const [id,name] of calendars){const l=el("label","check-line"),input=el("input");input.type="checkbox";input.value=id;input.checked=!!item?.calendars?.includes(id);l.append(input,name);choices.append(l);}
  if(!calendars.size)choices.append(el("p",null,"Connect and select Google calendars in Settings."));
  $("family-editor-status").textContent="";editFamilyFields();$("family-editor").showModal();
}
async function submitFamily(e){
  e.preventDefault();const type=$("family-kind").value,title=$("family-title").value.trim(),date=$("family-date").value;
  $("family-submit").disabled=true;
  try{
    if(type==="event"){
      if(!writableCalendars().length)throw new Error("Connect a writable Google calendar first.");
      $("family-editor").close();openGoogleEvent();$("google-event-title").value=title;return;
    }
    if(type==="grocery"){
      const current=await requestJSON("/api/groceries");
      await mealPost("/api/groceries",{week:current.week,action:"add",text:title});
      if(activeView==="groceries")await loadGroceries();
    }else{
      const kind=type==="profile"?"profiles":type==="announcement"?"announcements":type==="countdown"?"countdowns":type==="reward"?"rewards":"tasks";
      const item={title};
      if(kind==="profiles")Object.assign(item,{color:$("family-color").value,avatar:$("family-avatar").value,calendars:[...$("family-calendar-choices").querySelectorAll("input:checked")].map(x=>x.value)});
      if(kind==="tasks")Object.assign(item,{category:type,list:$("family-list-name").value,recurrence:$("family-repeat").value,due:date,assignee:$("family-assignee").value,points:Number($("family-points").value)});
      if(kind==="announcements")item.body=$("family-body").value;
      if(kind==="countdowns")item.date=date;
      if(kind==="rewards")item.cost=Number($("family-cost").value);
      await familyChange({action:"save",kind,id:familyEditing?.id,item},true);
    }
    $("family-editor").close();
  }catch(err){$("family-editor-status").textContent=err.message;}
  finally{$("family-submit").disabled=false;}
}

// Local kitchen timer: absolute deadline survives navigation, reloads and background throttling.
let kitchenTimer=null,timerAudio=null,timerRang=false;
try { kitchenTimer=JSON.parse(localStorage.getItem("homeboard-timer")||"null"); timerRang=!!kitchenTimer?.notified; if(kitchenTimer&&!Number.isFinite(kitchenTimer.deadline))kitchenTimer=null; } catch {}
function saveTimer(){try{localStorage.setItem("homeboard-timer",JSON.stringify(kitchenTimer));}catch{}}
function enableTimerAudio(){try{timerAudio=timerAudio||new (window.AudioContext||window.webkitAudioContext)();timerAudio.resume().catch(()=>{});}catch{}}
function ringTimer(){
  if(!timerAudio||timerAudio.state!=="running")return;
  for(let i=0;i<3;i++){
    const o=timerAudio.createOscillator(),g=timerAudio.createGain(),at=timerAudio.currentTime+i*.55;
    o.frequency.value=760;g.gain.setValueAtTime(.12,at);g.gain.exponentialRampToValueAtTime(.001,at+.3);
    o.connect(g);g.connect(timerAudio.destination);o.start(at);o.stop(at+.32);
  }
}
function timerFormat(seconds){return Math.floor(seconds/60)+":"+String(seconds%60).padStart(2,"0");}
function updateKitchenTimer(){
  const remaining=kitchenTimer?Math.max(0,Math.ceil((kitchenTimer.deadline-Date.now())/1000)):0;
  const done=!!kitchenTimer&&!remaining;
  $("timer-readout").textContent=kitchenTimer?timerFormat(remaining):"00:00";
  $("timer-open").textContent=done?"Timer done":kitchenTimer?timerFormat(remaining):"Timer";
  $("timer-open").classList.toggle("timer-done",done);
  $("timer-widget").hidden=!kitchenTimer;$("timer-widget-time").textContent=done?"Time’s up!":timerFormat(remaining);
  $("timer-status").textContent=done?"Time’s up!":remaining?"Timer running":"";
  const cookingTimer=$("cooking-timer-state");const cookStatus=done?"Timer: Time’s up!":remaining?"Timer: "+timerFormat(remaining):"";
  if(cookingTimer.textContent!==cookStatus)cookingTimer.textContent=cookStatus;
  if(done&&!timerRang){timerRang=true;kitchenTimer.notified=true;saveTimer();ringTimer();if(!frame.hidden)stopFrame();if(!document.querySelector("dialog[open]"))$("timer-dialog").showModal();}
}
function startKitchenTimer(seconds){
  if(!Number.isSafeInteger(seconds)||seconds<1||seconds>86400)throw new Error("Choose a duration from one second to 24 hours.");
  if(kitchenTimer?.deadline>Date.now()&&!confirm("Replace the running kitchen timer?"))throw new Error("Existing timer kept.");
  enableTimerAudio();kitchenTimer={deadline:Date.now()+seconds*1000};timerRang=false;saveTimer();updateKitchenTimer();
}
let voiceRecorder=null,voiceStream=null,voiceStop=null,voiceMeterTimer=null,voiceAudioContext=null,voicePlaybackURL=null,voiceSession=0;
const voiceControls=busy=>{ $("voice-run").disabled=busy; $("assistant-ask").disabled=busy; $("voice-device").disabled=busy; };
function cleanupVoiceMeter(){
  clearInterval(voiceMeterTimer);voiceMeterTimer=null;
  const ctx=voiceAudioContext;voiceAudioContext=null;
  if(ctx&&ctx.state!=="closed")ctx.close().catch(()=>{});
  $("voice-meter").value=0;
}
function stopVoice(){
  clearTimeout(voiceStop);
  if(voiceRecorder?.state==="recording")voiceRecorder.stop();
  else voiceStream?.getTracks().forEach(t=>t.stop());
  cleanupVoiceMeter();
}
function clearVoicePlayback(){
  const audio=$("voice-audio");audio.pause();audio.removeAttribute("src");audio.load();
  if(voicePlaybackURL)URL.revokeObjectURL(voicePlaybackURL);
  voicePlaybackURL=null;$("voice-download").removeAttribute("href");$("voice-playback").hidden=true;$("voice-diagnostics").textContent="";
}
function cancelVoice(){
  ++voiceSession;stopVoice();voiceStream?.getTracks().forEach(t=>t.stop());voiceRecorder=null;voiceStream=null;
  clearVoicePlayback();$("voice-record").disabled=false;$("voice-record").textContent="Start listening";
  $("voice-level").textContent="Not recording";voiceControls(false);
}
async function listVoiceDevices(){
  if(!navigator.mediaDevices?.enumerateDevices)return;
  const select=$("voice-device"),session=voiceSession;
  let preferred=select.value;
  try{if(!preferred)preferred=localStorage.getItem("homeboard-voice-device")||"";}catch{}
  try{
    const devices=await navigator.mediaDevices.enumerateDevices();
    if(session!==voiceSession||!$("voice-dialog").open)return;
    select.replaceChildren(new Option("System default microphone",""));
    for(const [i,d] of devices.filter(d=>d.kind==="audioinput"&&d.deviceId&&d.deviceId!=="default").entries())
      select.add(new Option(d.label||"Microphone "+(i+1),d.deviceId));
    select.value=[...select.options].some(o=>o.value===preferred)?preferred:"";
  }catch{}
}
function prepareVoiceDialog(){
  $("voice-level").textContent="Not recording";clearVoicePlayback();listVoiceDevices();
}
function startVoiceMeter(stream,session){
  try{
    const Audio=window.AudioContext||window.webkitAudioContext;
    if(!Audio)return;
    const ctx=new Audio();voiceAudioContext=ctx;
    const analyser=ctx.createAnalyser();analyser.fftSize=1024;
    ctx.createMediaStreamSource(stream).connect(analyser);ctx.resume().catch(()=>{});
    const samples=new Float32Array(analyser.fftSize);
    voiceMeterTimer=setInterval(()=>{
      if(session!==voiceSession||!$("voice-dialog").open)return;
      analyser.getFloatTimeDomainData(samples);
      const rms=Math.sqrt(samples.reduce((sum,v)=>sum+v*v,0)/samples.length);
      const db=Math.max(-90,20*Math.log10(Math.max(rms,1e-6)));
      $("voice-meter").value=Math.max(0,Math.min(100,(db+60)/60*100));
      $("voice-level").textContent=(ctx.state==="running"?Math.round(db)+" dBFS":"Meter unavailable")+" · "+(stream.getAudioTracks()[0]?.label||"Microphone");
    },120);
  }catch{ $("voice-level").textContent="Live level unavailable; use recording playback."; }
}
async function recordVoice(){
  if(voiceRecorder?.state==="recording"){stopVoice();return;}
  if($("assistant-ask").disabled)return;
  if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){$("voice-status").textContent="Microphone access needs HTTPS or localhost and a supported browser.";return;}
  const session=++voiceSession,selected=$("voice-device").value;
  const current=()=>session===voiceSession&&$("voice-dialog").open;
  $("voice-record").disabled=true;voiceControls(true);clearVoicePlayback();
  $("voice-text").value="";$("assistant-answer").hidden=true;
  $("voice-status").textContent="Opening microphone…";
  let stream;
  try{
    stream=await navigator.mediaDevices.getUserMedia({audio:{...(selected?{deviceId:{exact:selected}}:{}),
      echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    if(!current()){stream.getTracks().forEach(t=>t.stop());return;}
    voiceStream=stream;listVoiceDevices();
    const preferred=["audio/webm;codecs=opus","audio/ogg;codecs=opus","audio/mp4"].find(type=>MediaRecorder.isTypeSupported?.(type));
    const recorder=preferred?new MediaRecorder(stream,{mimeType:preferred}):new MediaRecorder(stream);
    const chunks=[];voiceRecorder=recorder;
    recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data);};
    recorder.onerror=()=>{
      if(!current())return;
      cancelVoice();$("voice-status").textContent="Microphone recording failed. Select another microphone and retry.";
    };
    recorder.onstop=async()=>{
      stream.getTracks().forEach(t=>t.stop());
      if(!current())return;
      voiceRecorder=null;voiceStream=null;clearTimeout(voiceStop);cleanupVoiceMeter();
      $("voice-record").disabled=true;$("voice-record").textContent="Start listening";
      $("voice-level").textContent="Recording finished";
      try{
        const blob=new Blob(chunks,{type:recorder.mimeType||chunks[0]?.type||"audio/webm"});
        if(!blob.size)throw new Error("No microphone audio was captured. Try again.");
        voicePlaybackURL=URL.createObjectURL(blob);$("voice-audio").src=voicePlaybackURL;
        const download=$("voice-download");download.href=voicePlaybackURL;
        const extension=blob.type.startsWith("audio/mp4")?"m4a":blob.type.startsWith("audio/ogg")?"ogg":blob.type.startsWith("audio/wav")?"wav":"webm";
        download.download="microphone-test."+extension;
        $("voice-playback").hidden=false;$("voice-status").textContent="Transcribing locally…";
        const result=await requestJSON("/api/voice",{method:"POST",headers:{...writeHeaders(false),"Content-Type":blob.type},body:blob});
        if(!current())return;
        $("voice-text").value=result.text;
        const d=result.diagnostics;
        if(d)$("voice-diagnostics").textContent=`${d.seconds}s · peak ${d.peak_dbfs} dBFS · average ${d.rms_dbfs} dBFS${d.gain>1?" · adjusted gain "+d.gain+"×":""}`;
        $("voice-status").textContent=result.warning||"Review the transcript before continuing.";
      }catch(err){if(current())$("voice-status").textContent=err.message;}
      finally{if(current()){voiceControls(false);$("voice-record").disabled=false;}}
    };
    recorder.start();startVoiceMeter(stream,session);
    $("voice-record").textContent="Stop listening";$("voice-status").textContent="Listening for up to 10 seconds… Speak clearly and watch the meter.";
    voiceStop=setTimeout(stopVoice,10000);
    $("voice-record").disabled=false;
  }catch(e){
    stream?.getTracks().forEach(t=>t.stop());
    if(current()){cleanupVoiceMeter();voiceRecorder=null;voiceStream=null;$("voice-status").textContent=e.message;voiceControls(false);$("voice-record").disabled=false;}
  }
}
function parseKitchenDuration(text){
  const words={one:1,two:2,three:3,four:4,five:5,six:6,seven:7,eight:8,nine:9,ten:10,fifteen:15,twenty:20,thirty:30,forty:40,sixty:60};
  let seconds=0;for(const m of text.toLowerCase().matchAll(/(\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|sixty)\s*(hours?|minutes?|seconds?)/g)) seconds+=(Number(m[1])||words[m[1]])*(m[2].startsWith("hour")?3600:m[2].startsWith("minute")?60:1);
  return seconds;
}
function reviewVoice(){
  const text=$("voice-text").value.trim().replace(/^hey homeboard[, ]*/i,"");
  if(handleExtraCommand(text))return;
  if(/^(?:set|start|create)\s+(?:a\s+)?(?:\w+\s+)?timer\b/i.test(text)||/^timer\b/i.test(text)){
    const seconds=parseKitchenDuration(text);
    if(!seconds||seconds>86400){$("voice-status").textContent="Say a duration such as five minutes.";return;}
    $("voice-dialog").close();$("timer-minutes").value=Math.floor(seconds/60);$("timer-seconds").value=seconds%60;$("timer-dialog").showModal();return;
  }
  let m=text.match(/^add\s+(.+?)\s+to\s+(?:the\s+|my\s+)?(?:grocery(?: list)?|groceries|shopping list)[.!]?$/i);
  if(m){$("voice-dialog").close();openFamilyEditor("grocery",null,m[1]);return;}
  m=text.match(/^(?:add|create)\s+(?:a\s+)?(?:task|chore|reminder)\s*[:,-]?\s*(.+)$/i);
  if(m){$("voice-dialog").close();openFamilyEditor(/\bchore\b/i.test(text)?"chore":/\breminder\b/i.test(text)?"reminder":"todo",null,m[1]);return;}
  $("voice-status").textContent="Try a timer, adding groceries or tasks, show radar, show space, or next cooking step. For questions use Ask AI.";
}
function initFamily(){
  $("quick-add").hidden=!sessionInfo.authenticated;$("voice-open").hidden=!sessionInfo.authenticated;
  document.querySelector('[data-view="family"]').hidden=!sessionInfo.authenticated;
  $("quick-add").onclick=()=>openFamilyEditor();
  $("family-new").onclick=()=>openFamilyEditor();
  $("family-kind").onchange=editFamilyFields;$("family-form").onsubmit=submitFamily;
  $("family-cancel").onclick=()=>$("family-editor").close();
  $("family-calendar-filter").onchange=e=>{familyFilter=e.target.value;renderCalendar();};
  $("family-layout-save").onclick=async()=>{
    const button=$("family-layout-save"),status=$("family-layout-status");
    if(!layoutDraft)return;
    button.disabled=true;status.textContent="Saving…";
    try{
      await familyChange({action:"layout",layout:layoutDraft},true);
      await refreshDisplay();status.textContent="Layout saved.";
    }catch(e){status.textContent=e.message;}
    finally{button.disabled=false;}
  };
  $("timer-open").onclick=$("timer-widget-open").onclick=()=>{enableTimerAudio();$("timer-dialog").showModal();};
  $("timer-close").onclick=()=>$("timer-dialog").close();
  $("timer-cancel").onclick=()=>{kitchenTimer=null;timerRang=false;saveTimer();updateKitchenTimer();};
  $("timer-form").onsubmit=e=>{e.preventDefault();try{startKitchenTimer(Number($("timer-minutes").value)*60+Number($("timer-seconds").value));$("timer-dialog").close();}catch(err){$("timer-status").textContent=err.message;}};
  document.querySelectorAll(".timer-presets button").forEach(b=>b.onclick=()=>{$("timer-minutes").value=b.dataset.minutes;$("timer-seconds").value=0;});
  $("voice-open").onclick=openLocalAssistant;
  $("voice-close").onclick=()=>$("voice-dialog").close();
  $("voice-dialog").addEventListener("close",cancelVoice);
  $("voice-device").onchange=()=>{try{localStorage.setItem("homeboard-voice-device",$("voice-device").value);}catch{}};$("voice-record").onclick=recordVoice;$("voice-run").onclick=reviewVoice;
  updateKitchenTimer();setInterval(updateKitchenTimer,500);
  loadFamily();setInterval(()=>{if(!document.hidden&&!$("family-editor").open)loadFamily();},30000);
}
