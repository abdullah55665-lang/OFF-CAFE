// Minimal service worker: makes SALMA installable. It never caches API data,
// so every number on screen always comes from the server.
self.addEventListener("install", (e) => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
