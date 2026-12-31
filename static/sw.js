// Network-only service worker: never cache household photos, calendars or API responses.
self.addEventListener("fetch", event => {
  const request = event.request;
  if (request.mode !== "navigate" || new URL(request.url).origin !== self.location.origin) return;
  event.respondWith(fetch(request, {cache:"no-store"}).catch(() => new Response(
    '<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Homeboard offline</title><body><main><h1>Homeboard is offline</h1><p>Reconnect to your home network or VPN, then reload.</p><a href="/">Try again</a></main></body></html>',
    {status:503, headers:{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"}}
  )));
});
