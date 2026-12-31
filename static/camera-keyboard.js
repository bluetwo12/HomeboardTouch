// Only the explicit, paired Pi helper receives camera text, over loopback.
const CAMERA_KEYBOARD_URL = "http://127.0.0.1:8766";
let cameraKeyboardKey = "", cameraKeyboardTimer = null, cameraKeyboardGeneration = 0;
let cameraKeyboardBusy = false;
function cameraKeyboardAvailable() {
  return sessionInfo.authenticated && IS_KIOSK && activeView === "cameras" &&
    !document.hidden && !asleep && !$("camera-frame").hidden;
}
function cameraKeyboardStatus(message) { $("camera-keyboard-status").textContent = message; }
function cameraKeyboardShowControls() {
  $("camera-keyboard-open").hidden = !cameraKeyboardAvailable();
  $("camera-keyboard-open").disabled = cameraKeyboardBusy;
  $("camera-keyboard-pair").hidden = !!cameraKeyboardKey;
  $("camera-keyboard-entry").hidden = !cameraKeyboardKey;
}
function cancelCameraTyping(message = "") {
  cameraKeyboardGeneration++;
  clearTimeout(cameraKeyboardTimer);
  cameraKeyboardTimer = null;
  cameraKeyboardBusy = false;
  $("camera-keyboard-panel").hidden = true;
  $("camera-keyboard-text").value = "";
  $("camera-keyboard-key").value = "";
  $("camera-keyboard-cancel").hidden = true;
  cameraKeyboardStatus(message);
  cameraKeyboardShowControls();
}
async function cameraKeyboardRequest(path, data, key = cameraKeyboardKey) {
  const response = await fetch(CAMERA_KEYBOARD_URL + path, {
    method:"POST", mode:"cors", credentials:"omit", cache:"no-store",
    targetAddressSpace:"loopback", headers:{"Content-Type":"application/json","X-Homeboard-Keyboard-Key":key},
    body:JSON.stringify(data), signal:AbortSignal.timeout(6500)
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Pi keyboard unavailable.");
  return result;
}
async function pairCameraKeyboard() {
  if (!cameraKeyboardAvailable() || cameraKeyboardBusy) return;
  const candidate = $("camera-keyboard-key").value.trim();
  if (candidate.length < 24) return cameraKeyboardStatus("Enter the keyboard helper pairing key from your Pi.");
  const generation = ++cameraKeyboardGeneration;
  cameraKeyboardBusy = true;
  $("camera-keyboard-connect").disabled = true;
  cameraKeyboardStatus("Connecting to the Pi…");
  try {
    const result = await cameraKeyboardRequest("/check", {}, candidate);
    if (generation !== cameraKeyboardGeneration || !cameraKeyboardAvailable()) return;
    if (!result.ready) throw new Error("Unexpected keyboard helper response.");
    cameraKeyboardKey = candidate;
    $("camera-keyboard-key").value = "";
    cameraKeyboardStatus("Paired. Enter the text you want to type into Blue Iris.");
  } catch (error) {
    if (generation === cameraKeyboardGeneration) cameraKeyboardStatus("Keyboard helper: " + error.message);
  } finally {
    $("camera-keyboard-connect").disabled = false;
    if (generation === cameraKeyboardGeneration) {
      cameraKeyboardBusy = false;
      cameraKeyboardShowControls();
    }
  }
}
function scheduleCameraTyping() {
  if (!cameraKeyboardAvailable() || !cameraKeyboardKey || cameraKeyboardBusy) return;
  let text = $("camera-keyboard-text").value;
  if (!text || text.length > 256 || /[\x00-\x1f\x7f-\x9f]/.test(text)) {
    return cameraKeyboardStatus("Enter up to 256 printable characters.");
  }
  $("camera-keyboard-text").value = "";
  $("camera-keyboard-panel").hidden = true;
  $("camera-keyboard-cancel").hidden = false;
  const generation = ++cameraKeyboardGeneration;
  cameraKeyboardBusy = true;
  cameraKeyboardShowControls();
  let remaining = 5;
  function tick() {
    if (generation !== cameraKeyboardGeneration || !cameraKeyboardAvailable()) {text = "";return;}
    if (remaining > 0) {
      cameraKeyboardStatus("Tap the desired Blue Iris input now. Typing in " + remaining-- + "…");
      cameraKeyboardTimer = setTimeout(tick, 1000);
      return;
    }
    if (document.activeElement !== $("camera-frame") || !document.hasFocus()) {
      text = "";
      return cancelCameraTyping("Cancelled: tap a Blue Iris input during the countdown.");
    }
    cameraKeyboardStatus("Typing locally…");
    $("camera-keyboard-cancel").hidden = true;
    const request = cameraKeyboardRequest("/type", {text});
    text = "";
    request.then(result => {
      if (generation === cameraKeyboardGeneration) cancelCameraTyping(result.typed ? "Text sent. Tap the Blue Iris sign-in button when ready." : "Unexpected reply. Check the Blue Iris field.");
    }).catch(error => {
      if (generation === cameraKeyboardGeneration) cancelCameraTyping("Keyboard helper: " + error.message + " Check the field before retrying.");
    });
  }
  tick();
}
function initCameraKeyboard() {
  $("camera-keyboard-open").onclick = () => {
    if (!cameraKeyboardAvailable() || cameraKeyboardBusy) return;
    $("camera-keyboard-panel").hidden = !$("camera-keyboard-panel").hidden;
    if ($("camera-keyboard-panel").hidden) cancelCameraTyping();
    else cameraKeyboardShowControls();
  };
  $("camera-keyboard-connect").onclick = pairCameraKeyboard;
  $("camera-keyboard-send").onclick = scheduleCameraTyping;
  $("camera-keyboard-hide").onclick = () => cancelCameraTyping();
  $("camera-keyboard-cancel").onclick = () => cancelCameraTyping("Typing cancelled.");
  cameraKeyboardShowControls();
}
