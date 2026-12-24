/* Lets the till open with no network. The page stores its own files in this cache after loading. */
const CACHE = "pos-v1";
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));
self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin) return;
  const isFile = url.pathname.startsWith("/_next/static/");
  const isTill = request.mode === "navigate" && url.pathname === "/pos";
  if (!isFile && !isTill) return;
  event.respondWith((async () => {
    const cache = await caches.open(CACHE);
    const stored = await cache.match(isTill ? "/pos" : request);
    if (isFile && stored) return stored; // build files never change under one name
    try {
      const response = await fetch(request);
      if (response.ok) await cache.put(isTill ? "/pos" : request, response.clone());
      return response;
    } catch (error) {
      if (stored) return stored;
      throw error;
    }
  })());
});
