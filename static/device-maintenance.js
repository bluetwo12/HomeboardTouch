// Maintenance commands stay on the kiosk device; never send the PIN to Unraid.
const MAINTENANCE_URL = "http://127.0.0.1:8767";
let maintenancePending = "", maintenanceBusy = false, maintenanceGeneration = 0;
const maintenanceButtons = ["maintenance-status-button","maintenance-reload","maintenance-exit","maintenance-reboot"];
function maintenanceAvailable() {
  return IS_KIOSK && sessionInfo.authenticated && activeView === "settings" && !document.hidden && !asleep && $("photo-frame").hidden;
}
function maintenanceMessage(message) { $("maintenance-message").textContent = message; }
function clearDeviceMaintenance() {
  maintenanceGeneration++;
  maintenancePending = "";
  $("maintenance-pin").value = "";
  $("maintenance-confirm").hidden = true;
  $("maintenance-data").hidden = true;
  maintenanceMessage("");
}
function maintenanceSetBusy(busy) {
  maintenanceBusy = busy;
  for (const id of maintenanceButtons) $(id).disabled = busy;
  $("maintenance-confirm-yes").disabled = busy;
}
function renderMaintenanceStatus(data) {
  const show = (id, value) => $(id).textContent = value ?? "Unavailable";
  show("maintenance-temperature",Number.isFinite(data.temperature_c) ? `${data.temperature_c.toFixed(1)} °C` : null);
  show("maintenance-memory",Number.isFinite(data.memory_used_mb) && Number.isFinite(data.memory_total_mb) ? `${data.memory_used_mb} / ${data.memory_total_mb} MiB` : null);
  show("maintenance-wifi",data.wifi?.ssid);
  show("maintenance-signal",Number.isFinite(data.wifi?.signal_dbm) ? `${data.wifi.signal_dbm} dBm` : null);
  show("maintenance-frequency",Number.isFinite(data.wifi?.frequency_mhz) ? `${data.wifi.frequency_mhz} MHz` : null);
  show("maintenance-ip",data.ip);
  $("maintenance-data").hidden = false;
}
async function runMaintenance(action) {
  if (!maintenanceAvailable() || maintenanceBusy || !["status","reload","exit","reboot"].includes(action)) return;
  let pin = $("maintenance-pin").value;
  if (!/^[0-9]{8}$/.test(pin)) return maintenanceMessage("Enter your eight-digit Pi maintenance PIN.");
  const generation = ++maintenanceGeneration;
  $("maintenance-pin").value = "";
  $("maintenance-confirm").hidden = true;
  maintenancePending = "";
  maintenanceSetBusy(true);
  maintenanceMessage("Contacting this Pi…");
  try {
    const response = await fetch(MAINTENANCE_URL + "/" + (action === "reload" ? "status" : action), {
      method:"POST", mode:"cors", credentials:"omit", cache:"no-store",
      targetAddressSpace:"loopback", headers:{"Content-Type":"application/json","X-Homeboard-Maintenance-Pin":pin},
      body:"{}", signal:AbortSignal.timeout(12000)
    });
    pin = "";
    const result = await response.json();
    if (generation !== maintenanceGeneration || !maintenanceAvailable()) return;
    if (!response.ok) throw new Error(result.error || "Maintenance request failed.");
    if (action === "status" || action === "reload") {
      if (!result.device) throw new Error("Unexpected Pi response.");
      if (action === "reload") { location.reload(); return; }
      renderMaintenanceStatus(result.device);
      maintenanceMessage("Device status updated.");
    } else {
      if (!result.ok) throw new Error("Unexpected Pi response.");
      maintenanceMessage(action === "exit" ? "Closing kiosk…" : "The Pi is restarting…");
    }
  } catch (error) {
    if (generation === maintenanceGeneration) {
      const advice = action === "exit" || action === "reboot" ? " Check whether the action already occurred before trying again." : " Check that the Pi maintenance helper is running and allow local network access if prompted.";
      maintenanceMessage((error.message || "Pi unavailable.") + advice);
    }
  } finally { pin = ""; maintenanceSetBusy(false); }
}
function confirmMaintenance(action) {
  if (!maintenanceAvailable() || maintenanceBusy) return;
  if (!/^[0-9]{8}$/.test($("maintenance-pin").value)) return maintenanceMessage("Enter your eight-digit Pi maintenance PIN.");
  const messages = {
    reload:"Reload the dashboard? Unsaved edits and active timers may be interrupted.",
    exit:"Close the kiosk browser and return to the Pi desktop? Tap the HomeBoardTouch desktop shortcut to return.",
    reboot:"Restart this Raspberry Pi? The dashboard and active timers will be interrupted. This does not restart Unraid."
  };
  if (!messages[action]) return;
  maintenancePending = action;
  $("maintenance-confirm-message").textContent = messages[action];
  $("maintenance-confirm").hidden = false;
  maintenanceMessage("");
}
function initDeviceMaintenance() {
  $("device-maintenance").hidden = !(IS_KIOSK && sessionInfo.authenticated);
  $("maintenance-status-button").onclick = () => runMaintenance("status");
  $("maintenance-reload").onclick = () => confirmMaintenance("reload");
  $("maintenance-exit").onclick = () => confirmMaintenance("exit");
  $("maintenance-reboot").onclick = () => confirmMaintenance("reboot");
  $("maintenance-confirm-yes").onclick = () => runMaintenance(maintenancePending);
  $("maintenance-confirm-no").onclick = () => { maintenancePending = ""; $("maintenance-confirm").hidden = true; $("maintenance-pin").value = ""; };
  document.addEventListener("visibilitychange", () => { if(document.hidden) clearDeviceMaintenance(); });
  window.addEventListener("pagehide",clearDeviceMaintenance);
}
