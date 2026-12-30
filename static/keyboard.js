/* Device-local touchscreen keyboard. Never store or transmit keystrokes. */
(() => {
  "use strict";
  const storageKey = "homeboard.touchKeyboard";
  const query = new URLSearchParams(location.search);
  const kiosk = query.get("kiosk") === "1" || query.get("next") === "/?kiosk=1";
  let enabled = kiosk;
  try {
    const saved = localStorage.getItem(storageKey);
    if (saved !== null) enabled = saved === "1";
  } catch (_) {}
  const toggle = document.getElementById("touch-keyboard-enabled");
  const supported = new Set(["text","password","search","url","email","tel","number"]);
  const eligible = el => !!el && !el.disabled && !el.readOnly &&
    (el.tagName === "TEXTAREA" || (el.tagName === "INPUT" && supported.has(el.type)));
  const panel = document.createElement("section");
  panel.id = "touch-keyboard";
  panel.setAttribute("aria-label", "On-screen keyboard");
  panel.setAttribute("popover", "manual");
  panel.hidden = true;
  document.body.append(panel);
  let target = null, host = null, previousMode = null, shift = false, symbols = false, numberBuffer = "", dirty = false;

  function insertValue(value, start, end, key, limit = -1) {
    if (key === "Backspace") {
      // Don't split a surrogate pair when deleting emoji.
      const before = Array.from(value.slice(0, start));
      const from = start === end ? start - (before.pop() || "").length : start;
      return {value: value.slice(0,from) + value.slice(end), caret:from};
    }
    const result = value.slice(0,start) + key + value.slice(end);
    return limit >= 0 && result.length > limit ? {value,caret:start} : {value:result,caret:start + key.length};
  }

  function hide() {
    if (!target) return;
    const field = target;
    if (previousMode === null) target.removeAttribute("inputmode");
    else target.setAttribute("inputmode", previousMode);
    if (typeof panel.hidePopover === "function" && panel.matches(":popover-open")) panel.hidePopover();
    panel.hidden = true;
    host?.classList.remove("touch-keyboard-dialog");
    document.body.classList.remove("touch-keyboard-open");
    document.body.append(panel);
    target = host = null;
    shift = symbols = false;
    numberBuffer = "";
    if (dirty) field.dispatchEvent(new Event("change",{bubbles:true}));
    dirty = false;
  }

  function send(key) {
    if (!eligible(target) || !target.isConnected) return hide();
    if (key === "Done") return hide();
    if (key === "Shift") { shift = !shift; return render(); }
    if (key === "Symbols") { symbols = !symbols; shift = false; return render(); }
    if (key === "Enter" && target.tagName !== "TEXTAREA") return hide();
    const el = target;
    const text = key === "Enter" ? "\n" : key;
    const before = el.value;
    if (key === "Clear") {
      el.value = ""; numberBuffer = "";
    } else if (el.type === "number") {
      // Native number inputs have no selection API and reject incomplete decimals.
      const next = key === "Backspace" ? numberBuffer.slice(0,-1) : numberBuffer + text;
      if (!/^-?\d*(?:\.\d*)?$/.test(next)) return;
      numberBuffer = next;
      if (next === "") el.value = "";
      else if (/^-?(?:\d+(?:\.\d*)?|\.\d+)$/.test(next)) el.value = String(Number(next));
    } else {
      const start = el.selectionStart ?? before.length, end = el.selectionEnd ?? before.length;
      const edit = insertValue(before,start,end,text,el.maxLength);
      el.value = edit.value;
      if (el.selectionStart !== null) el.setSelectionRange(edit.caret,edit.caret);
    }
    if (el.value !== before) { dirty = true; el.dispatchEvent(new Event("input",{bubbles:true})); }
    if (shift && !symbols) { shift = false; render(); }
  }

  function render() {
    const numeric = target.type === "number";
    const rows = numeric ? [
      ["7","8","9","Backspace"],["4","5","6","-"],["1","2","3","."],["Clear","0","Done"]
    ] : symbols ? [
      ["1","2","3","4","5","6","7","8","9","0","Backspace"],
      ["!","@","#","$","%","^","&","*","(",")"],
      ["-","_","=","+","[","]","{","}","\\","|"],
      ["Symbols","~","`",":",";","\"","'","<",">","?","/"],
      [",",".","Space","Enter","Done"]
    ] : [
      ["1","2","3","4","5","6","7","8","9","0","Backspace"],
      [..."qwertyuiop"],[..."asdfghjkl"],
      ["Shift",..."zxcvbnm","-","@"],
      ["Symbols",",",".","Space","/","Enter","Done"]
    ];
    panel.replaceChildren();
    const heading = document.createElement("div");
    heading.className = "touch-keyboard-heading";
    heading.textContent = "On-screen keyboard";
    panel.append(heading);
    for (const row of rows) {
      const line = document.createElement("div");
      line.className = "touch-keyboard-row";
      for (const raw of row) {
        const key = shift && /^[a-z]$/.test(raw) ? raw.toUpperCase() : raw;
        const button = document.createElement("button");
        button.type = "button";
        button.dataset.key = key;
        button.textContent = ({Backspace:"⌫",Shift:"⇧ Shift",Symbols:symbols?"ABC":"!#?",Space:"Space",Clear:"Clear",Enter:"↵",Done:"✓ Done"})[key] || key;
        button.setAttribute("aria-label",key);
        if (["Backspace","Shift","Symbols","Space","Enter","Done","Clear"].includes(key)) button.classList.add("touch-keyboard-special");
        if (key === "Space") button.classList.add("touch-keyboard-space");
        if (key === "Shift") button.setAttribute("aria-pressed",String(shift));
        line.append(button);
      }
      panel.append(line);
    }
  }

  function show(el) {
    if (!enabled || !eligible(el)) return;
    if (target === el && !panel.hidden) return;
    hide();
    target = el;
    previousMode = el.getAttribute("inputmode");
    el.setAttribute("inputmode","none");
    numberBuffer = el.value;
    host = el.closest("dialog[open]");
    (host || document.body).append(panel);
    host?.classList.add("touch-keyboard-dialog");
    document.body.classList.add("touch-keyboard-open");
    render();
    panel.hidden = false;
    if (typeof panel.showPopover === "function") panel.showPopover();
    requestAnimationFrame(() => {
      if (target === el) el.scrollIntoView({block:"nearest",inline:"nearest"});
    });
  }
  panel.addEventListener("pointerdown", e => e.preventDefault());
  panel.addEventListener("click", e => {
    const key = e.target.closest("button[data-key]")?.dataset.key;
    if (!key) return;
    e.preventDefault();
    e.stopPropagation();
    send(key === "Space" ? " " : key);
  });
  document.addEventListener("pointerdown", e => {
    if (eligible(e.target)) show(e.target);
  },true);
  document.addEventListener("focusin", e => {
    if (eligible(e.target)) show(e.target);
  });
  document.addEventListener("click", e => {
    if (!panel.contains(e.target) && e.target !== target && !eligible(e.target) &&
        !(e.target.closest("label")?.control === target)) hide();
  });
  document.addEventListener("input", e => {
    if (e.target === target && target.type === "number" && e.isTrusted) numberBuffer = target.value;
  });
  document.addEventListener("close", e => { if (e.target === host) hide(); },true);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && target) hide(); });
  if (toggle) {
    toggle.checked = enabled;
    toggle.addEventListener("change", () => {
      enabled = toggle.checked;
      try { localStorage.setItem(storageKey,enabled ? "1" : "0"); } catch (_) {}
      if (!enabled) hide();
    });
  }
  if (eligible(document.activeElement)) show(document.activeElement);
})();
