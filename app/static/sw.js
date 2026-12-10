/* Equipment Inspection Manager service worker.
 *
 * Scope: application shell and static assets only.
 * Authenticated HTML responses are NOT cached, because inspection data is
 * site-scoped and must never be served to the wrong signed-in user.
 * Offline inspection capture is explicitly not supported in this release.
 */
const VERSION = "eim-v1.0.0";
const APP_SHELL = `${VERSION}-shell`;
const STATIC_CACHE = `${VERSION}-static`;

const PRECACHE_URLS = [
  "/offline",
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/manifest.webmanifest",
  "/static/img/logo.png",
  "/static/img/icon-192.png",
  "/static/img/icon-512.png",
  "/static/img/apple-touch-icon.png",
  "/static/img/favicon.ico",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(APP_SHELL)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
      .catch(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key !== APP_SHELL && key !== STATIC_CACHE)
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const request = event.request;

  if (request.method !== "GET") {
    return;
  }

  const url = new URL(request.url);

  if (url.origin !== self.location.origin) {
    return;
  }

  // Never cache authenticated application routes or media.
  if (
    url.pathname.startsWith("/media/") ||
    url.pathname.startsWith("/branding/") ||
    url.pathname.startsWith("/reports/") ||
    url.pathname.startsWith("/auth/") ||
    url.pathname === "/healthz"
  ) {
    return;
  }

  // Static assets: cache-first, refresh in the background.
  if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request).then((cached) => {
        const network = fetch(request)
          .then((response) => {
            if (response && response.ok) {
              const copy = response.clone();
              caches.open(STATIC_CACHE).then((cache) => cache.put(request, copy));
            }
            return response;
          })
          .catch(() => cached);
        return cached || network;
      })
    );
    return;
  }

  // Navigations: network-first, fall back to the offline page only.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match("/offline").then((cached) => cached || Response.error())
      )
    );
    return;
  }

  // Other same-origin GETs: straight to the network, no caching.
});
