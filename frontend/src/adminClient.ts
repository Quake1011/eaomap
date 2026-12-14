import { useEffect, useState } from "react";

// Keep the anti-forgery value in this tab, never in URLs or local storage.
let csrf = "";
let pending = 0;
const updates = new EventTarget();
const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("eao-admin-session") : null;
function invalidate() {
  csrf = "";
  updates.dispatchEvent(new Event("expired"));
}
channel?.addEventListener("message", invalidate);

export function resetTeamSession() {
  channel?.postMessage("changed");
  invalidate();
}

export async function adminFetch(path: string, init: RequestInit = {}) {
  const headers = new Headers(init.headers);
  const writing = !["GET","HEAD"].includes((init.method || "GET").toUpperCase());
  const silent = path === "/api/admin/notifications" || path === "/api/admin/session/touch";
  if (writing) headers.set("X-CSRF-Token", csrf);
  if (!silent) {
    pending++;
    updates.dispatchEvent(new Event("activity"));
  }
  try {
    const response = await fetch(path, {...init, headers, cache:"no-store", credentials:"same-origin"});
    if (response.ok && (path === "/api/admin/session" || path === "/api/admin/login")) {
      csrf = (await response.clone().json()).csrf;
    }
    if (response.ok && (path === "/api/admin/login" || path === "/api/admin/logout")) {
      channel?.postMessage("changed");
      if (path === "/api/admin/logout") invalidate();
    }
    if ((response.status === 401 && path !== "/api/admin/login") ||
      (response.status === 403 && (await response.clone().json().catch(() => null))?.error === "csrf_invalid")) {
      invalidate();
    }
    return response;
  } finally {
    if (!silent) {
      pending--;
      updates.dispatchEvent(new Event("activity"));
    }
  }
}

export function useSessionGeneration() {
  const [generation, setGeneration] = useState(0);
  useEffect(() => {
    const clear = () => setGeneration(value => value + 1);
    const restore = (event: PageTransitionEvent) => { if (event.persisted) clear(); };
    updates.addEventListener("expired", clear);
    window.addEventListener("pageshow", restore);
    return () => {
      updates.removeEventListener("expired", clear);
      window.removeEventListener("pageshow", restore);
    };
  }, []);
  return generation;
}

export function useAdminActivity(active: boolean) {
  const [loading, setLoading] = useState(false);
  const [warning, setWarning] = useState(false);
  useEffect(() => {
    if (!active) return;
    let timer: number | undefined;
    const refresh = () => {
      window.clearTimeout(timer);
      if (!pending) setLoading(false);
      else timer = window.setTimeout(() => setLoading(true), 220);
    };
    let lastInput = Date.now();
    let lastTouch = lastInput;
    const touch = () => {
      lastTouch = Date.now();
      void adminFetch("/api/admin/session/touch", { method:"POST" }).catch(() => undefined);
    };
    const interact = (event: Event) => {
      if (event.target instanceof Element && event.target.closest(".session-warning")) return;
      if (Date.now() - lastInput >= 30*60_000) { invalidate(); return; }
      lastInput = Date.now();
      setWarning(false);
      if (lastInput - lastTouch >= 60_000) touch();
    };
    const resumed = () => { lastTouch = lastInput = Date.now(); };
    updates.addEventListener("resume", resumed);
    const tick = () => {
      const idle = Date.now() - lastInput;
      if (idle >= 30*60_000) invalidate();
      else setWarning(idle >= 27*60_000);
    };
    const events = ["keydown","pointerdown","wheel","touchstart"];
    events.forEach(name => window.addEventListener(name, interact, {passive:true}));
    updates.addEventListener("activity", refresh);
    window.addEventListener("focus", tick);
    const interval = window.setInterval(tick, 10_000);
    refresh();
    return () => {
      events.forEach(name => window.removeEventListener(name, interact));
      window.removeEventListener("focus", tick);
      updates.removeEventListener("activity", refresh);
      updates.removeEventListener("resume", resumed);
      window.clearInterval(interval);
      window.clearTimeout(timer);
    };
  }, [active]);
  const resume = () => {
    updates.dispatchEvent(new Event("resume"));
    setWarning(false);
    void adminFetch("/api/admin/session/touch", { method:"POST" }).catch(() => setWarning(true));
  };
  return {loading, warning, resume};
}
