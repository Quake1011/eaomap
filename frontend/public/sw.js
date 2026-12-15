const BUILD_VERSION = "__EAO_BUILD_VERSION__";
const CACHE_SEQUENCE = "__EAO_CACHE_SEQUENCE__";
const SHELL_CACHE = `eao-map-shell-v11-${CACHE_SEQUENCE}`;
const ASSET_CACHE = `eao-map-assets-v11-${CACHE_SEQUENCE}`;
const APP_SHELL = [
  "/", "/static/modern/manifest.webmanifest", "/static/modern/favicon.ico",
  "/static/modern/icons/eao.svg?v=2", "/static/modern/icons/eao-32.png", "/static/modern/icons/apple-touch-icon.png",
  "/icons/eao-192.png?v=2", "/icons/eao-512.png?v=2", "/icons/eao-maskable-512.png",
];
const ASSET_PREFIX = "/static/modern/assets/";
const PRECACHE_MANIFEST = "/static/modern/precache-manifest.json";
const CLIENT_ROUTES = new Set(["/", "/modern", "/modern/", "/results", "/results/", "/privacy", "/privacy/"]);

async function shellResponse(status) {
  const shell = await caches.match("/");
  if (!shell) return Response.error();

  const headers = new Headers(shell.headers);
  headers.set("Cache-Control", "no-store");
  return new Response(await shell.arrayBuffer(), {
    status,
    statusText: status === 404 ? "Not Found" : "OK",
    headers,
  });
}

async function cacheEntryAssets(shellCache) {
  const shell = await shellCache.match("/");
  if (!shell) return;

  const html = await shell.text();
  const htmlAssetUrls = [...html.matchAll(/(?:src|href)=["']([^"']*\/static\/modern\/assets\/[^"']+)["']/g)]
    .map((match) => match[1]);
  const manifestResponse = await fetch(PRECACHE_MANIFEST, { cache: "no-store" });
  if (!manifestResponse.ok) throw new Error("The production asset manifest could not be loaded.");
  const manifestAssets = await manifestResponse.json();
  if (!Array.isArray(manifestAssets)) throw new Error("The production asset manifest is invalid.");

  const assetUrls = [...new Set([...htmlAssetUrls, ...manifestAssets])]
    .map((asset) => new URL(asset, self.location.origin))
    .filter((asset) => asset.origin === self.location.origin && asset.pathname.startsWith(ASSET_PREFIX))
    .map((asset) => asset.href);
  if (!assetUrls.length) throw new Error("The public application assets could not be identified.");

  const assetCache = await caches.open(ASSET_CACHE);
  await assetCache.addAll([...new Set(assetUrls)]);
}

async function currentAppVersion() {
  return BUILD_VERSION;
}

async function broadcastAppVersion() {
  const version = await currentAppVersion();
  if (!version) return;
  const clients = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  for (const client of clients) client.postMessage({ type: "EAO_APP_VERSION", version });
}

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const shellCache = await caches.open(SHELL_CACHE);
    await shellCache.addAll(APP_SHELL);
    await cacheEntryAssets(shellCache);
  })());
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    const previousAssetCaches = keys
      .filter((key) => key.startsWith("eao-map-assets-v") && key !== ASSET_CACHE)
      .sort((first, second) => Number(second.match(/-v\d+-(\d+)-/)?.[1] || 0) - Number(first.match(/-v\d+-(\d+)-/)?.[1] || 0))
      .slice(0, 2);
    const retainedCaches = new Set([SHELL_CACHE, ASSET_CACHE, ...previousAssetCaches]);
    await Promise.all(keys
      .filter((key) => key.startsWith("eao-map-") && !retainedCaches.has(key))
      .map((key) => caches.delete(key)));
    await self.clients.claim();
    await broadcastAppVersion();
  })());
});

self.addEventListener("message", (event) => {
  if (event.data?.type !== "EAO_GET_APP_VERSION") return;
  event.waitUntil(currentAppVersion().then((version) => {
    if (version) event.source?.postMessage({ type: "EAO_APP_VERSION", version });
  }));
});

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;

  // All API and map-tile responses stay network-only. The app never stores civic
  // submissions, account data, or geographic tile coverage for offline use.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/npm/")) return;
  if (url.pathname === "/admin" || url.pathname.startsWith("/admin/")) return;
  if (url.pathname === "/legacy" || url.pathname.startsWith("/legacy/")) return;

  if (request.mode === "navigate") {
    event.respondWith((async () => {
      try {
        const response = await fetch(request);
        const contentType = response.headers.get("content-type") || "";
        if (response.status === 404 && contentType.includes("text/html")) {
          return shellResponse(404);
        }
        return response;
      } catch {
        return shellResponse(CLIENT_ROUTES.has(url.pathname) ? 200 : 404);
      }
    })());
    return;
  }

  if (APP_SHELL.includes(url.pathname + url.search)) {
    event.respondWith(caches.open(SHELL_CACHE).then(async cache => (await cache.match(request)) || fetch(request)));
    return;
  }
  if (!url.pathname.startsWith(ASSET_PREFIX)) return;
  event.respondWith((async () => {
    const cache = await caches.open(ASSET_CACHE);
    const cached = await cache.match(request);
    if (cached) {
      event.waitUntil(fetch(request).then(async (response) => {
        if (response.ok && response.type === "basic") await cache.put(request, response.clone());
      }).catch(() => undefined));
      return cached;
    }
    const previousAssetCaches = (await caches.keys())
      .filter((key) => key.startsWith("eao-map-assets-v") && key !== ASSET_CACHE)
      .sort((first, second) => Number(second.match(/-v\d+-(\d+)-/)?.[1] || 0) - Number(first.match(/-v\d+-(\d+)-/)?.[1] || 0));
    for (const cacheName of previousAssetCaches) {
      const previous = await (await caches.open(cacheName)).match(request);
      if (previous) return previous;
    }
    const response = await fetch(request);
    if (response.ok && response.type === "basic") await cache.put(request, response.clone());
    return response;
  })());
});
