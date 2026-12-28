"use strict";
const next = new URLSearchParams(location.search).get("next");
const shareHash = location.hash.startsWith("#recipe-import=") && location.hash.length <= 6500 ? location.hash : "";
const destination = (["/", "/?kiosk=1", "/?kiosk=0"].includes(next) ? next : "/") + shareHash;
const form = document.getElementById("login-form");
const status = document.getElementById("login-status");
const submit = document.getElementById("login-submit");
async function session() {
  const response = await fetch("/api/session", {cache:"no-store"});
  if (!response.ok) throw new Error("Unable to contact Homeboard.");
  return response.json();
}
async function check() {
  try {
    const info = await session();
    if (!info.enabled || info.authenticated) location.replace(destination);
  } catch (e) { status.textContent = e.message; }
}
if ("serviceWorker" in navigator && window.isSecureContext) navigator.serviceWorker.register("/sw.js").catch(console.warn);
check();
setInterval(check, 30000); // keep the legacy local kiosk watchdog alive during sign-in
form.addEventListener("submit", async (e) => {
  e.preventDefault();
  submit.disabled = true;
  status.textContent = "Signing in…";
  try {
    const response = await fetch("/api/login", {method:"POST",
      headers:{"Content-Type":"application/json","X-Homeboard-Request":"1"},
      body:JSON.stringify({password:document.getElementById("password").value})});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "Unable to sign in.");
    if (!(await session()).authenticated) throw new Error("Your browser did not accept the session cookie. Check that you are using the configured HTTPS address.");
    location.replace(destination);
  } catch (error) {
    status.textContent = error.message;
  } finally {
    document.getElementById("password").value = "";
    submit.disabled = false;
  }
});
