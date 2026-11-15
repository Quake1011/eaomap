import { useEffect, useState } from "react";
import { DownloadSimple } from "@phosphor-icons/react";

type InstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
};

function isStandalone(): boolean {
  return window.matchMedia("(display-mode: standalone)").matches
    || Boolean((navigator as Navigator & { standalone?: boolean }).standalone);
}

function InstallAppButton() {
  const [installPrompt, setInstallPrompt] = useState<InstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(isStandalone);

  useEffect(() => {
    const onBeforeInstall = (event: Event) => {
      event.preventDefault();
      setInstallPrompt(event as InstallPromptEvent);
    };
    const onInstalled = () => {
      setInstalled(true);
      setInstallPrompt(null);
    };
    window.addEventListener("beforeinstallprompt", onBeforeInstall);
    window.addEventListener("appinstalled", onInstalled);
    return () => {
      window.removeEventListener("beforeinstallprompt", onBeforeInstall);
      window.removeEventListener("appinstalled", onInstalled);
    };
  }, []);

  const install = () => {
    if (!installPrompt) return;
    const prompt = installPrompt;
    void prompt.prompt()
      .then(() => prompt.userChoice)
      .catch(() => undefined)
      .finally(() => setInstallPrompt(null));
  };

  if (installed || !installPrompt) return null;
  return (
    <button className="install-link" type="button" onClick={install} aria-label="Установить карту как приложение">
      <DownloadSimple size={17} /> <span>Установить</span>
    </button>
  );
}

export default InstallAppButton;
