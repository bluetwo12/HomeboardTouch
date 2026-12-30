// Shared, touch-friendly dialog dismissal. Keep native close and cancel events.
const DIALOG_DOUBLE_TAP_MS = 500;
const DIALOG_TAP_DISTANCE = 48;
const DIALOG_DRAG_DISTANCE = 12;

function outsideDialog(dialog, event) {
  const rect = dialog.getBoundingClientRect();
  return event.target === dialog && (event.clientX < rect.left || event.clientX >= rect.right ||
    event.clientY < rect.top || event.clientY >= rect.bottom);
}

function tapDistance(a, b) {
  return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
}

function dismissDialog(dialog) {
  if (!dialog.open || dialog.querySelector("[data-dialog-dismiss]")?.disabled) return;
  // requestClose honors the same cancel listeners as Escape, and still fires close.
  if (typeof dialog.requestClose === "function") dialog.requestClose();
  else if (dialog.dispatchEvent(new Event("cancel", {cancelable:true}))) dialog.close();
}

function setupDialogDismissal(dialog) {
  const button = dialog.querySelector("[data-dialog-dismiss]");
  if (!button) return;
  const blocked = (dialog.dataset.dismissBlockedBy || "").split(" ").filter(Boolean)
    .map(id => document.getElementById(id)).filter(Boolean);
  const update = () => { button.disabled = blocked.some(control => control.disabled); };
  if (blocked.length) {
    const observer = new MutationObserver(update);
    blocked.forEach(control => observer.observe(control, {attributes:true,attributeFilter:["disabled"]}));
    dialog.addEventListener("cancel", e => { if (blocked.some(control => control.disabled)) e.preventDefault(); });
    update();
  }
  button.addEventListener("click", () => dismissDialog(dialog));
  let down = null, last = null;
  const reset = () => { down = null; last = null; };
  dialog.addEventListener("close", reset);
  dialog.addEventListener("pointercancel", reset);
  dialog.addEventListener("pointerdown", e => {
    if (e.button !== 0 || e.isPrimary === false || !outsideDialog(dialog,e)) { reset(); return; }
    down = {clientX:e.clientX,clientY:e.clientY,pointerType:e.pointerType,pointerId:e.pointerId};
  });
  dialog.addEventListener("pointerup", e => {
    if (!down || down.pointerId !== e.pointerId || !outsideDialog(dialog,e) ||
        tapDistance(down,e) > DIALOG_DRAG_DISTANCE) reset();
  });
  dialog.addEventListener("click", e => {
    if (!down || !outsideDialog(dialog,e) || tapDistance(down,e) > DIALOG_DRAG_DISTANCE) { reset(); return; }
    // Backdrop clicks must never activate underlying controls. A single tap is ignored.
    e.preventDefault();
    e.stopPropagation();
    const now = performance.now();
    const tap = {...down,clientX:e.clientX,clientY:e.clientY,time:now};
    down = null;
    if (last && last.pointerType === tap.pointerType && now - last.time <= DIALOG_DOUBLE_TAP_MS &&
        tapDistance(last,tap) <= DIALOG_TAP_DISTANCE) {
      last = null;
      dismissDialog(dialog);
    } else last = tap;
  });
}

function initDialogDismissal() {
  document.querySelectorAll("dialog.dialog-dismissible").forEach(setupDialogDismissal);
}
