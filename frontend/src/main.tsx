import React from "react";
import ReactDOM from "react-dom/client";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import "ol/ol.css";
import App from "./App";
import "./style.css";
import "./admin.css";
import PrivacyInfo from "./PrivacyInfo";
import PublicResults from "./PublicResults";
import NotFoundPage from "./NotFoundPage";
import "./atlas.css";
import "./mapInteraction.css";
import "./mapAppearance.css";
import { BrandLoader } from "./BrandLoader";
import "./workspace.css";
import "./theme.css";
import "./directions.css";

const AdminApp = lazy(() => import("./AdminApp"));
const pathname = window.location.pathname;
const isAdmin = pathname === "/admin" || pathname === "/admin/" || pathname.startsWith("/admin/modern");
const isPrivacyInfo = pathname === "/privacy" || pathname === "/privacy/";
const isPublicResults = pathname === "/results" || pathname === "/results/";
const isMapPage = pathname === "/" || pathname === "/modern" || pathname === "/modern/";

function AppUpdateNotice() {
  const [updateAvailable, setUpdateAvailable] = useState(false);
  const [availableVersion, setAvailableVersion] = useState("");
  const dismissedVersion = useRef("");

  useEffect(() => {
    if (!import.meta.env.PROD || !("serviceWorker" in navigator)) return;

    let active = true;
    let registration: ServiceWorkerRegistration | undefined;
    const pageVersion = document.querySelector<HTMLMetaElement>('meta[name="eao-build-version"]')?.content || "";
    const onMessage = (event: MessageEvent<{ type?: string; version?: string }>) => {
      if (event.data?.type !== "EAO_APP_VERSION" || !event.data.version || !pageVersion) return;
      if (event.data.version === pageVersion) {
        setAvailableVersion("");
        setUpdateAvailable(false);
        dismissedVersion.current = "";
        return;
      }
      if (event.data.version !== pageVersion) {
        setAvailableVersion(event.data.version);
        if (dismissedVersion.current !== event.data.version) setUpdateAvailable(true);
      }
    };
    const onFocus = () => {
      if (registration) void registration.update().catch(() => undefined);
    };

    navigator.serviceWorker.addEventListener("message", onMessage);
    window.addEventListener("focus", onFocus);
    void navigator.serviceWorker.register("/sw.js", { scope: "/" }).then((nextRegistration) => {
      if (!active) return;
      registration = nextRegistration;
      void registration.update().catch(() => undefined);
      registration.active?.postMessage({ type: "EAO_GET_APP_VERSION" });
    }).catch(() => undefined);

    return () => {
      active = false;
      navigator.serviceWorker.removeEventListener("message", onMessage);
      window.removeEventListener("focus", onFocus);
    };
  }, []);

  if (!updateAvailable) return null;
  return (
    <aside className="app-update-notice" role="status" aria-live="polite">
      <div className="app-update-copy">
        <strong>Доступна новая версия</strong>
        <span>Обнови страницу, чтобы увидеть последние изменения.</span>
      </div>
      <div className="app-update-actions">
        <button className="app-update-button" type="button" onClick={() => window.location.reload()}>Обновить</button>
        <button className="app-update-dismiss" type="button" onClick={() => { dismissedVersion.current = availableVersion; setUpdateAvailable(false); }}>Позже</button>
      </div>
    </aside>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <>
      {isAdmin
      ? <Suspense fallback={<BrandLoader full label="Загрузка панели" />}><AdminApp /></Suspense>
      : isPrivacyInfo
        ? <PrivacyInfo />
        : isPublicResults
          ? <PublicResults />
          : isMapPage
            ? <App />
            : <NotFoundPage />}
      <AppUpdateNotice />
    </>
  </React.StrictMode>,
);
