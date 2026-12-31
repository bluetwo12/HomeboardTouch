// Google is authoritative; all credentials and API calls stay server-side.
let googleStatus = {configured:false,accounts:[]};
let selectedEvent = null;
let editingEvent = null;
const googleWrite = (action,data) => requestJSON("/api/google/"+action,{method:"POST",headers:writeHeaders(),body:JSON.stringify(data)});

function writableCalendars() {
  return googleStatus.accounts.flatMap(account => account.connected ? (account.selected||[]).filter(c=>["writer","owner"].includes(c.role)).map(c=>({...c,account:account.id,accountName:account.name})) : []);
}
async function refreshGoogleStatus() {
  if (!sessionInfo.authenticated) return;
  googleStatus = await requestJSON("/api/google");
  const available = googleStatus.configured && writableCalendars().length>0;
  $("new-event").hidden = !available;
  $("new-agenda-event").hidden = !available;
}
async function loadGoogleSettings(version) {
  $("google-panel").hidden = !sessionInfo.authenticated;
  if (!sessionInfo.authenticated) return;
  $("google-status").textContent = "Loading accounts…";
  $("google-accounts").replaceChildren();
  try {
    await refreshGoogleStatus();
    if (version!==viewVersion) return;
    const outcome=new URLSearchParams(location.search).get("google");
    $("google-status").textContent = !googleStatus.configured ? "Set up Google OAuth credentials on your server first. See docs/GOOGLE-CALENDAR.md." :
      outcome==="failed" ? "Google sign-in did not complete. Try connecting again." :
      outcome==="connected" ? "Google account connected. Choose which calendars to display." :
      "Connect each account separately, then select its calendars.";
    if (!googleStatus.configured) return;
    for (const account of googleStatus.accounts) {
      const card=el("div","google-account");
      card.append(el("h3",null,account.name));
      if (account.connected) card.append(el("p",null,account.identity || "Connected"));
      const status=el("p",null,""); status.setAttribute("role","status");
      const connect=el("button","secondary",account.connected?"Reconnect Google":"Connect Google");
      connect.type="button";
      connect.onclick=async()=>{
        connect.disabled=true;
        try {
          const result=await googleWrite("connect",{account:account.id});
          const url=new URL(result.url);
          if (url.origin!=="https://accounts.google.com") throw new Error("Invalid authorization URL.");
          location.assign(url.href);
        } catch(e) { status.textContent=e.message; connect.disabled=false; }
      };
      card.append(connect,status);
      $("google-accounts").append(card);
      if (!account.connected) continue;
      const disconnect=el("button","secondary","Disconnect");
      disconnect.type="button";
      disconnect.onclick=async()=>{
        if (!confirm("Disconnect this Google account from Homeboard? Google events will not be deleted.")) return;
        try { await googleWrite("disconnect",{account:account.id}); await loadGoogleSettings(version); await loadCalendar(true); }
        catch(e) { status.textContent=e.message; }
      };
      card.append(disconnect);
      try {
        const data=await requestJSON("/api/google/calendars?"+new URLSearchParams({account:account.id}));
        if (version!==viewVersion) return;
        const rows=el("div","google-calendar-list");
        const entries=[];
        for (const calendar of data.calendars) {
          const line=el("div","google-calendar-row");
          const label=el("label","check-line");
          const checked=el("input");checked.type="checkbox";checked.checked=calendar.selected;
          label.append(checked,el("span",null,calendar.name+(calendar.role==="reader"?" (read-only)":"")));
          const color=el("input");color.type="color";color.value=calendar.color;color.setAttribute("aria-label","Color for "+calendar.name);
          line.append(label,color);rows.append(line);entries.push({calendar,checked,color});
        }
        card.append(rows);
        const save=el("button","primary","Save calendars");save.type="button";
        save.onclick=async()=>{
          save.disabled=true;
          try {
            await googleWrite("select",{account:account.id,calendars:entries.filter(e=>e.checked.checked).map(e=>({id:e.calendar.id,color:e.color.value}))});
            status.textContent="Calendar selection saved.";await refreshGoogleStatus();await loadCalendar(true);
          } catch(e) { status.textContent=e.message; } finally { save.disabled=false; }
        };
        card.append(save);
      } catch(e) { status.textContent=e.message; }
    }
  } catch(e) { if(version===viewVersion)$("google-status").textContent=e.message; }
}

function configureGoogleEvent(event) {
  selectedEvent=event;
  $("google-event-actions").hidden=!(sessionInfo.authenticated && event.source==="google" && event.editable);
  $("event-action-status").textContent="";
}

function localTimeValue(d) { return dateKey(d)+"T"+pad(d.getHours())+":"+pad(d.getMinutes()); }
function localEndDate(d) { const value=new Date(d);value.setDate(value.getDate()-1);return dateKey(value); }
function setupEventDates(allDay,start,end) {
  $("google-event-start").type=$("google-event-end").type=allDay?"date":"datetime-local";
  $("google-event-end-label").textContent=allDay?"(last day)":"";
  $("google-event-start").value=allDay?dateKey(start):localTimeValue(start);
  $("google-event-end").value=allDay?localEndDate(end):localTimeValue(end);
}
function openGoogleEvent(event=null) {
  editingEvent=event;
  $("google-event-heading").textContent=event?(event.recurring?"Edit this occurrence":"Edit event"):"New event";
  $("google-event-status").textContent="";
  const select=$("google-event-calendar");select.replaceChildren();
  const calendars=event?[{id:event.calendarId,account:event.account,name:event.calendar}]:writableCalendars();
  calendars.forEach(c=>{const option=el("option",null,c.accountName?c.accountName+" · "+c.name:c.name);option.value=JSON.stringify([c.account,c.id]);select.append(option);});
  select.disabled=!!event;
  $("google-event-title").value=event?.title||"";
  const allDay=!!event?.allDay;$("google-event-all-day").checked=allDay;
  // For existing events, preserve the original all-day vs timed type.
  $("google-event-all-day").disabled=!!event;
  const hour=new Date();hour.setMinutes(0,0,0);hour.setHours(hour.getHours()+1);
  setupEventDates(allDay,event?.s||hour,event?.e||new Date(hour.getTime()+3600000));
  if($("event-dialog").open)$("event-dialog").close();
  $("google-event-dialog").showModal();
}
function initGoogleEvents() {
  $("new-event").onclick=$("new-agenda-event").onclick=()=>openGoogleEvent();
  $("edit-event").onclick=()=>openGoogleEvent(selectedEvent);
  $("cancel-google-event").onclick=()=>$("google-event-dialog").close();
  $("google-event-all-day").onchange=()=>{
    const start=new Date(),end=new Date(start);end.setDate(end.getDate()+1);
    setupEventDates($("google-event-all-day").checked,start,end);
  };
  $("delete-event").onclick=async()=>{
    const ev=selectedEvent;
    if(!ev||!confirm(ev.recurring?"Delete this occurrence from Google Calendar?":"Delete this event from Google Calendar?"))return;
    $("delete-event").disabled=true;
    try {
      await googleWrite("event",{action:"delete",account:ev.account,calendarId:ev.calendarId,eventId:ev.eventId,etag:ev.etag});
      $("event-dialog").close();await loadCalendar(true);
    } catch(e){$("event-action-status").textContent=e.message;}
    finally{$("delete-event").disabled=false;}
  };
  $("google-event-form").onsubmit=async e=>{
    e.preventDefault();$("save-google-event").disabled=true;
    try{
      const [account,calendarId]=JSON.parse($("google-event-calendar").value);
      const allDay=$("google-event-all-day").checked;
      const start=$("google-event-start").value,end=$("google-event-end").value;
      const exclusive=allDay?localDate(end):null;
      if(exclusive) exclusive.setDate(exclusive.getDate()+1);
      const fields={title:$("google-event-title").value,allDay,start:allDay?start:new Date(start).toISOString(),end:allDay?dateKey(exclusive):new Date(end).toISOString()};
      await googleWrite("event",{action:editingEvent?"update":"create",account,calendarId,
        ...(editingEvent?{eventId:editingEvent.eventId,etag:editingEvent.etag}:{}),fields});
      $("google-event-dialog").close();await loadCalendar(true);
    }catch(error){$("google-event-status").textContent=error.message;}
    finally{$("save-google-event").disabled=false;}
  };
}
