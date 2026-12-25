/* ROYAL GYM Owner PWA Service Worker */
const CACHE_NAME = "royal-gym-owner-v1";
const PRECACHE_URLS = [
  "/",
  "/attendance",
  "/members",
  "/alerts",
  "/audit",
  "/forecast",
  "/settings",
  "/payments",
  "/reports",
  "/quotes",
  "/knowledge",
  "/analytics",
  "/merchandise",
  "/fonts/*",
  "/brand/*",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(PRECACHE_URLS);
    }),
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((cacheNames) => {
      return Promise.all(
        cacheNames.map((name) => {
          if (name !== CACHE_NAME) {
            return caches.delete(name);
          }
        }),
      );
    }),
  );
  self.clients.claim();
});

self.addEventListener("fetch", (event) => {
  // Skip non-GET requests and full URLs
  if (event.request.method !== "GET") {
    return;
  }

  // Try cache first, then network
  event.respondWith(
    caches.match(event.request).then((cachedResponse) => {
      if (cachedResponse) {
        return cachedResponse;
      }

      return fetch(event.request).then((networkResponse) => {
        // Don't cache non-200 responses or non-GET requests
        if (!networkResponse || networkResponse.status !== 200 || networkResponse.type !== "basic") {
          return networkResponse;
        }

        // Clone the response for caching
        const responseToCache = networkResponse.clone();
        caches.open(CACHE_NAME).then((cache) => {
          cache.put(event.request, responseToCache);
        });

        return networkResponse;
      });
    }),
  );
});