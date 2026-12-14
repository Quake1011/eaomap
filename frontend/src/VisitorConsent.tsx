import { useEffect, useRef, useState } from "react";
import "./visitor-consent.css";

const STORAGE_KEY = "eao-map-visitor-count-v1";
type Choice = "accepted" | "declined" | "unknown";

function readChoice(): Choice {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    return stored === "accepted" || stored === "declined" ? stored : "unknown";
  } catch {
    return "unknown";
  }
}

function VisitorConsent({ layout = "map" }: { layout?: "map" | "inline" }) {
  const [choice, setChoice] = useState<Choice>(readChoice);
  const sent = useRef(false);

  useEffect(() => {
    if (choice !== "accepted" || sent.current) return;
    sent.current = true;
    void fetch("/api/engagement/visit", {
      method: "POST",
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    }).catch(() => undefined);
  }, [choice]);

  const choose = (next: Exclude<Choice, "unknown">) => {
    try { window.localStorage.setItem(STORAGE_KEY, next); } catch { /* The choice still applies for this page view. */ }
    setChoice(next);
  };

  if (choice !== "unknown") return null;
  return (
    <aside className={`visitor-consent visitor-consent-${layout}`} aria-label="Подсчёт посещений">
      <div><strong>Учитывать ваш визит?</strong><p>Сохраним случайный код браузера без IP и данных обращений. <a className="visitor-consent-more" href="/privacy">Подробнее</a></p></div>
      <div className="visitor-consent-actions"><button type="button" className="visitor-consent-accept" onClick={() => choose("accepted")}>Разрешить</button><button type="button" className="visitor-consent-decline" onClick={() => choose("declined")}>Не считать</button></div>
    </aside>
  );
}

export default VisitorConsent;
