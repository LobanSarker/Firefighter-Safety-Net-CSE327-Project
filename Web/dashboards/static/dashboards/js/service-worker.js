const CACHE_NAME = "firefighter-safety-net-offline-v1";
const OFFLINE_SHELL = "/static/dashboards/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.add(OFFLINE_SHELL))
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const cacheNames = await caches.keys();
    await Promise.all(cacheNames.filter((name) => name.startsWith("firefighter-safety-net-offline-") && name !== CACHE_NAME)
      .map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET" || request.mode !== "navigate") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname === OFFLINE_SHELL) {
    event.respondWith(caches.open(CACHE_NAME).then((cache) => cache.match(OFFLINE_SHELL)).then((cached) => cached || fetch(request)));
    return;
  }
  if (!["/dispatch/", "/dispatch/log/"].includes(url.pathname)) return;

  // Never cache or replay authenticated HTML; provide a static shell only on network failure.
  event.respondWith(fetch(request).catch(async () => {
    const cache = await caches.open(CACHE_NAME);
    return await cache.match(OFFLINE_SHELL) || new Response("Offline briefing unavailable.", {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8" },
    });
  }));
});
