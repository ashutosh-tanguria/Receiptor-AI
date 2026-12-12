/* global self, caches, clients */
const SHELL = "receiptor-offline-v1";
const OFFLINE = "/offline.html";
const MAX_FILE = 10 * 1024 * 1024;
const MAX_BODY = MAX_FILE + 32_768;
const pending = new Map();

self.addEventListener("install", event => {
  event.waitUntil(caches.open(SHELL).then(cache => cache.add(OFFLINE)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(
    keys.filter(key => key.startsWith("receiptor-offline-") && key !== SHELL).map(key => caches.delete(key)),
  )).then(() => clients.claim()));
});

function redirect(fragment) {
  return Response.redirect(new URL(`/#${fragment}`, self.location.origin), 303);
}

async function receiveShare(request) {
  if (!request.body || !request.headers.get("Content-Type")?.startsWith("multipart/form-data")) return redirect("capture=unavailable");
  const reader = request.body.getReader();
  const parts = [];
  let size = 0;
  try {
    for (;;) {
      const {done, value} = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_BODY) {
        await reader.cancel();
        return redirect("capture=oversized");
      }
      parts.push(value);
    }
    const form = await new Response(new Blob(parts), {headers: {"Content-Type": request.headers.get("Content-Type")}}).formData();
    const file = form.get("receipt");
    if (!(file instanceof File) || !file.size || file.size > MAX_FILE ||
      !["image/jpeg", "image/png", "application/pdf"].includes(file.type) && !/\.(?:jpe?g|png|pdf)$/i.test(file.name)) {
      return redirect("capture=unsupported");
    }
    for (const [id, item] of pending) if (item.expires <= Date.now()) pending.delete(id);
    if (pending.size >= 3) pending.delete(pending.keys().next().value);
    const token = crypto.randomUUID();
    pending.set(token, {file, expires: Date.now() + 120_000});
    return redirect(`capture=${token}`);
  } catch {
    return redirect("capture=unavailable");
  } finally {
    reader.releaseLock();
  }
}

self.addEventListener("fetch", event => {
  const url = new URL(event.request.url);
  if (url.origin !== self.location.origin || event.request.mode !== "navigate") return;
  if (url.pathname === "/share/receipt" && event.request.method === "POST") {
    event.respondWith(receiveShare(event.request));
    return;
  }
  if (url.pathname === "/" && event.request.method === "GET") {
    event.respondWith(fetch(event.request).catch(() => caches.match(OFFLINE)));
  }
});

self.addEventListener("message", event => {
  if (event.data?.kind !== "receiptor-capture" || !event.ports[0] || !event.source?.url) return;
  const caller = new URL(event.source.url);
  if (caller.origin !== self.location.origin || caller.pathname !== "/") return;
  const item = pending.get(event.data.token);
  pending.delete(event.data.token);
  event.ports[0].postMessage(item?.expires > Date.now() ? item.file : null);
});
