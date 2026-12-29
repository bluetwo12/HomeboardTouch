// Small, dependency-free household extras. No network requests for conversions or moon estimates.
const KITCHEN_UNITS={
  volume:{"US cup":236.5882365,"US tbsp":14.78676478125,"US tsp":4.92892159375,"US fl oz":29.5735295625,"mL":1,"L":1000,"US pint":473.176473,"US quart":946.352946,"US gallon":3785.411784},
  mass:{"g":1,"kg":1000,"oz (weight)":28.349523125,"lb":453.59237},
  temperature:{"°F":1,"°C":1}
};
function kitchenConvert(value,kind,from,to){
  if(!Number.isFinite(value)||!Object.hasOwn(KITCHEN_UNITS,kind)||!Object.hasOwn(KITCHEN_UNITS[kind],from)||!Object.hasOwn(KITCHEN_UNITS[kind],to)||kind!=="temperature"&&value<0)return null;
  if(kind==="temperature")return from===to?value:from==="°F"?(value-32)*5/9:value*9/5+32;
  const result=value*KITCHEN_UNITS[kind][from]/KITCHEN_UNITS[kind][to];
  return Number.isFinite(result)?result:null;
}
function updateConverter(){
  const amount=$("convert-amount").valueAsNumber,kind=$("convert-kind").value,from=$("convert-from").value,to=$("convert-to").value;
  const value=kitchenConvert(amount,kind,from,to);
  $("convert-result").textContent=value===null?"Enter a valid amount.":new Intl.NumberFormat(undefined,{maximumSignificantDigits:8}).format(value)+" "+to;
}
function conversionUnits(){
  const keys=Object.keys(KITCHEN_UNITS[$("convert-kind").value]);
  for(const id of ["convert-from","convert-to"])$(id).replaceChildren(...keys.map(x=>new Option(x,x)));
  $("convert-to").selectedIndex=1;updateConverter();
}
function seasonalTheme(date,mode){
  if(mode!=="auto")return ["spring","summer","autumn","winter","halloween","christmas","newyear"].includes(mode)?mode:"off";
  const m=date.getMonth()+1,d=date.getDate();
  if(m===12&&d>=26||m===1&&d<=3)return "newyear";
  if(m===12)return "christmas";
  if(m===10)return "halloween";
  if(m>=3&&m<=5)return "spring";
  if(m>=6&&m<=8)return "summer";
  if(m>=9&&m<=11)return "autumn";
  return "winter";
}
function applySeasonalTheme(date){
  const theme=seasonalTheme(date,cfg.seasonal_theme);
  document.documentElement.dataset.season=theme;
  setSeasonalBackdrop($("seasonal-background"),theme,cfg.seasonal_decorations!==false);
  $("seasonal-mark").textContent=({spring:"🌷",summer:"☀",autumn:"🍁",winter:"❄",halloween:"🎃",christmas:"🎄",newyear:"✨"})[theme]||"⌂";
}
const SYNODIC_MONTH=29.530588853, NEW_MOON_EPOCH=Date.UTC(2000,0,6,18,14);
function lunarEstimate(date){
  const age=(((date.getTime()-NEW_MOON_EPOCH)/86400000)%SYNODIC_MONTH+SYNODIC_MONTH)%SYNODIC_MONTH;
  const fraction=age/SYNODIC_MONTH;
  const phases=["New moon","First quarter","Full moon","Last quarter"];
  const milestones=phases.map((name,i)=>{
    let days=(i/4-fraction+1)%1*SYNODIC_MONTH;
    if(days<1e-7)days=SYNODIC_MONTH;
    return {name,date:new Date(date.getTime()+days*86400000),days};
  }).sort((a,b)=>a.days-b.days);
  return {age,fraction,lit:Math.round((1-Math.cos(fraction*2*Math.PI))*50),milestones};
}
function sunTime(value){
  if(typeof value!=="string"||!/^\d{4}-\d\d-\d\dT\d\d:\d\d/.test(value))return "Unavailable";
  const [h,m]=value.slice(11,16).split(":").map(Number);
  return fmtTime(new Date(2000,0,1,h,m));
}
function skyDate(utc,clock=false){
  const date=new Date(utc),options={month:"short",day:"numeric",...(clock?{hour:"numeric",minute:"2-digit"}:{})};
  try{return new Intl.DateTimeFormat(undefined,{...options,...(wx?.timezone?{timeZone:wx.timezone}:{})}).format(date);}
  catch{return date.toLocaleString();}
}
function renderAstronomy(data=null){
  const now=new Date(),moon=lunarEstimate(now),box=$("astronomy-details");
  const lunar=el("div","lunar-card");
  const icon=el("span","lunar-icon",["🌑","🌒","🌓","🌔","🌕","🌖","🌗","🌘"][data?.moon.phase_index??Math.floor(moon.fraction*8+.5)%8]);
  icon.setAttribute("aria-hidden","true");
  const text=el("div");text.append(el("h3",null,data?.moon.phase||moonPhase(now)),el("p",null,(data?.moon.illumination??moon.lit)+"% illuminated"+(data?"":" · estimated")));
  lunar.append(icon,text);box.replaceChildren(lunar);
  const daily=wx?.daily,idx=daily?.time?.indexOf(dateKey(now))??-1;
  const sun=el("div","sky-times");
  const rise=idx>=0?daily.sunrise?.[idx]:null,set=idx>=0?daily.sunset?.[idx]:null;
  for(const [label,value] of [["Sunrise",sunTime(rise)],["Sunset",sunTime(set)]]){const cell=el("div");cell.append(el("small",null,label),el("strong",null,value));sun.append(cell);}
  box.append(sun,el("h3",null,"Upcoming lunar milestones"));
  for(const phase of data?.milestones||moon.milestones){const row=el("div","sky-phase");row.append(el("span",null,phase.name),el("strong",null,phase.utc?skyDate(phase.utc,true):phase.date.toLocaleDateString(undefined,{month:"short",day:"numeric"})));box.append(row);}
  if(data){
    box.append(el("h3",null,"Potential planet sightings · next 24 hours"));
    for(const p of data.planets){
      const dir=["N","NE","E","SE","S","SW","W","NW"][Math.round(p.azimuth/45)%8];
      const row=el("div","sky-phase");row.append(el("span",null,p.name+" · "+dir+" "+p.altitude+"° above horizon"),el("strong",null,skyDate(p.utc,true)));box.append(row);
    }
    if(!data.planets.length)box.append(el("p",null,"No bright planets meet the dark-sky and altitude criteria in the next 24 hours."));
    if(data.season){const row=el("div","sky-phase");row.append(el("span",null,data.season.name),el("strong",null,skyDate(data.season.utc,true)));box.append(el("h3",null,"Next seasonal event"),row);}
    box.append(el("p","extra-note","Locally calculated with Astronomy Engine at your weather location. Planet times are approximate best 30-minute samples after civil twilight, with at least 10° altitude; clouds, light pollution and obstructions can prevent sightings. Times: "+(wx?.timezone||"device time zone")+"."));
  }else box.append(el("p","extra-note","Sun times are from the configured weather location. Fallback lunar dates and illumination are approximate."));
}
let skyRequest=0;
async function openAstronomy(){
  const seq=++skyRequest,dialog=$("astronomy-dialog");
  renderAstronomy();dialog.showModal();
  $("astronomy-details").append(el("p",null,"Calculating local planet positions…"));
  try{
    const data=await requestJSON("/api/astronomy");
    if(dialog.open&&seq===skyRequest)renderAstronomy(data);
  }catch(e){
    if(dialog.open&&seq===skyRequest){renderAstronomy();$("astronomy-details").append(el("p",null,"Detailed sky calculations unavailable: "+e.message));}
  }
}
let cookingSession=null;
function openGuidedCooking(recipe,ingredients){
  if(!recipe.steps?.length)return;
  cookingSession={title:recipe.title,steps:[...recipe.steps],ingredients:[...ingredients],index:0};
  $("cooking-title").textContent=recipe.title;
  $("cooking-ingredients").replaceChildren(...ingredients.map(i=>el("li",null,i)));
  $("cooking-note").textContent="Directions are shown as saved; scaled ingredients do not automatically change cook times.";
  renderCooking();$("cooking-dialog").showModal();
}
function renderCooking(){
  if(!cookingSession)return;
  const {steps,index}=cookingSession,done=index===steps.length;
  $("cooking-progress").textContent=done?"Recipe complete":`Step ${index+1} of ${steps.length}`;
  $("cooking-step").textContent=done?"Enjoy your meal!":steps[index];
  $("cooking-prev").disabled=index===0;
  $("cooking-next").textContent=done?"Finish":index===steps.length-1?"Complete":"Next step";
}
function moveCooking(direction){
  if(!cookingSession)return;
  if(direction>0&&cookingSession.index===cookingSession.steps.length){$("cooking-dialog").close();return;}
  cookingSession.index=Math.min(cookingSession.steps.length,Math.max(0,cookingSession.index+direction));renderCooking();
}
function openCookingTimer(){
  const instruction=cookingSession?.steps[cookingSession.index]||"";
  // A saved step may list multiple durations or a range: do not add or guess them.
  const matches=instruction.match(/\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty|forty|sixty)\s*(?:hours?|minutes?|seconds?)\b/gi)||[];
  const seconds=matches.length===1&&!/\d\s*[-–—.]\s*\d|\d\s+to\s+\d/i.test(instruction)?parseKitchenDuration(matches[0]):0;
  if(!kitchenTimer||kitchenTimer.deadline<=Date.now()){
    if(seconds>0&&seconds<=86400){$("timer-minutes").value=Math.floor(seconds/60);$("timer-seconds").value=seconds%60;}
  }
  enableTimerAudio();$("timer-dialog").showModal();
}
function renderRewards(){
  if(!familyData)return;
  const panel=$("family-rewards");panel.replaceChildren();
  const header=el("div","family-group-header");header.append(el("h2",null,"Points & rewards"),familyButton("+ Reward",()=>openFamilyEditor("reward")));panel.append(header);
  const balances=el("div","reward-balances");
  for(const p of familyData.profiles){const card=el("div","reward-balance");card.append(el("span",null,[p.avatar,p.title].filter(Boolean).join(" ")),el("strong",null,(p.points||0)+" pts"));balances.append(card);}
  panel.append(balances);
  if(!familyData.profiles.length)panel.append(el("p",null,"Add a family member, then assign chores with point values."));
  for(const r of familyData.rewards||[]){
    const row=el("div","family-row"),content=el("div","family-content");
    content.append(el("strong",null,r.title),el("small",null,r.cost+" points"));
    const members=el("select");members.setAttribute("aria-label","Redeem "+r.title+" for");
    members.append(new Option("Choose member",""),...familyData.profiles.map(p=>new Option(p.title+" · "+(p.points||0)+" pts",p.id)));
    const redeem=familyButton("Redeem",()=>{if(members.value&&confirm("Spend "+r.cost+" points on "+r.title+"?"))familyChange({action:"redeem",kind:"rewards",id:r.id,member:members.value});});
    redeem.disabled=true;members.onchange=()=>redeem.disabled=!members.value||(familyProfile(members.value)?.points||0)<r.cost;
    row.append(content,members,redeem,familyButton("Edit",()=>openFamilyEditor("reward",r)),familyButton("Delete",()=>{if(confirm("Delete "+r.title+"?"))familyChange({action:"delete",kind:"rewards",id:r.id});}));panel.append(row);
  }
  const log=el("details"),summary=el("summary",null,"Recent points activity");log.append(summary);
  for(const item of familyData.point_history||[]){const name=familyProfile(item.member)?.title||"Former member";log.append(el("p",null,`${name} · ${item.title} · ${item.points>0?"+":""}${item.points} pts · ${item.date}`));}
  panel.append(log);
}
let assistantRequest=0;
function openLocalAssistant(){
  if(!sessionInfo.authenticated)return;
  $("voice-status").textContent="";$("voice-text").value="";$("assistant-answer").hidden=true;
  $("assistant-context").checked=false;$("voice-dialog").showModal();
  prepareVoiceDialog();
}
function assistantContext(){
  const today=dateKey(new Date()),parts=[];
  // Include only data already shown on this board, no URLs, account details or credentials.
  const events=(cal?.events||[]).filter(e=>e.allDay?e.startDate<=today&&e.endDate>today:typeof e.start==="string"&&dateKey(new Date(e.start))<=today&&dateKey(new Date(e.end||e.start))>=today);
  parts.push("Today: "+today+"\nLoaded events: "+(events.length?events.slice(0,25).map(e=>e.title).join("; "):"none loaded"));
  if(wx?.current)parts.push("Current weather: "+weatherScene(wx.current.weather_code,wx.current.is_day).label+" "+wx.current.temperature_2m+" "+(wx.current_units?.temperature_2m||""));
  if(cookingSession&&$("cooking-dialog").open)parts.push("Cooking "+cookingSession.title+". Step: "+(cookingSession.steps[cookingSession.index]||"Complete"));
  return parts.join("\n").slice(0,6000);
}
async function askLocalAssistant(){
  const question=$("voice-text").value.trim();
  if(!question){$("voice-status").textContent="Enter or record a question first.";return;}
  const id=++assistantRequest;
  $("assistant-ask").disabled=true;$("assistant-answer").hidden=true;$("voice-status").textContent="Asking local Ollama…";
  try{
    const data=await requestJSON("/api/assistant",{method:"POST",headers:writeHeaders(),body:JSON.stringify({question,context:$("assistant-context").checked?assistantContext():""})});
    if(id!==assistantRequest||!$("voice-dialog").open)return;
    $("assistant-answer").textContent=data.answer;$("assistant-answer").hidden=false;$("voice-status").textContent="Local AI response · verify important details.";
  }catch(e){if(id===assistantRequest)$("voice-status").textContent=e.message;}
  finally{if(id===assistantRequest)$("assistant-ask").disabled=false;}
}
function handleExtraCommand(text){
  const cmd=text.toLowerCase().trim().replace(/[.!?]+$/,"");
  if(["show radar","open radar","show the weather radar","show weather radar"].includes(cmd)){
    $("voice-dialog").close();$("radar-open").click();return true;
  }
  if(["show astronomy","open astronomy","show the sky","sky tonight","show space","open space"].includes(cmd)){
    $("voice-dialog").close();$("astronomy-open").click();return true;
  }
  if(["open converter","show converter","open unit converter"].includes(cmd)){
    $("voice-dialog").close();$("converter-open").click();return true;
  }
  if(["next step","next cooking step","previous step","previous cooking step"].includes(cmd)){
    if(!$("cooking-dialog").open){$("voice-status").textContent="Open guided cooking first.";return true;}
    $("voice-dialog").close();moveCooking(cmd.startsWith("next")?1:-1);return true;
  }
  return false;
}
function initExtras(){
  $("convert-kind").onchange=conversionUnits;conversionUnits();
  for(const id of ["convert-from","convert-to","convert-amount"])$(id).oninput=updateConverter;
  $("converter-open").onclick=()=>{updateConverter();$("converter-dialog").showModal();};
  $("astronomy-open").onclick=openAstronomy;
  $("cooking-next").onclick=()=>moveCooking(1);$("cooking-prev").onclick=()=>moveCooking(-1);
  $("cooking-close").onclick=()=>$("cooking-dialog").close();
  $("cooking-dialog").addEventListener("close",()=>{if(!$("cooking-dialog").open)cookingSession=null;});
  $("cooking-convert").onclick=()=>$("converter-open").click();$("cooking-timer").onclick=openCookingTimer;
  $("cooking-voice").hidden=!sessionInfo.authenticated;$("cooking-voice").onclick=openLocalAssistant;
  $("assistant-ask").onclick=askLocalAssistant;
  $("voice-dialog").addEventListener("close",()=>{assistantRequest++;$("assistant-ask").disabled=false;$("assistant-answer").hidden=true;$("assistant-answer").textContent="";});
}

// One independent decoration layer, shared by the real dashboard and settings preview.
const SEASON_PARTICLES=Object.freeze({spring:10,summer:6,autumn:10,winter:10,halloween:8,christmas:12,newyear:12});
function setSeasonalBackdrop(target,theme,enabled){
  const count=enabled&&Object.hasOwn(SEASON_PARTICLES,theme)?SEASON_PARTICLES[theme]:0;
  target.hidden=!count;
  if(!count)return;
  if(target.dataset.season===theme&&target.childElementCount===count)return;
  target.dataset.season=theme;
  target.replaceChildren();
  for(let i=0;i<count;i++){
    const particle=document.createElement("i");
    particle.style.setProperty("--x",((i*37+5)%98)+"%");
    particle.style.setProperty("--y",((i*47+8)%92)+"%");
    particle.style.setProperty("--delay",(-((i*79)%210)/10)+"s");
    particle.style.setProperty("--duration",(16+(i*17)%17)+"s");
    particle.style.setProperty("--scale",String(.65+(i%4)*.22));
    particle.style.setProperty("--sway",((i%2?1:-1)*(24+i%4*8))+"px");
    target.append(particle);
  }
}
