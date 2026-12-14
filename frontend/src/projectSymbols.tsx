import { useEffect, useRef, useState } from "react";
import { CalendarBlank, CheckCircle, HardHat, PauseCircle, SquaresFour, X } from "@phosphor-icons/react";
import { normalizeCategoryLabel, type StatusGroup } from "./mapPresentation";

type SymbolInfo = { name: string; label: string; color: string; path: string };

// One set of strokes for both the OpenLayers canvas and the catalogue.
const themes: SymbolInfo[] = [
  { name: "Дороги", label: "Дороги", color: "#425ba9", path: "M8 3 3 21 M16 3 21 21 M12 4v2 M12 10v3 M12 17v3" },
  { name: "ЖКХ", label: "ЖКХ", color: "#087f9b", path: "M2 10 12 2l10 8 M5 8v13h14V8 M12 9c-1 2-3 4-3 6a3 3 0 0 0 6 0c0-2-2-4-3-6Z" },
  { name: "Здравоохранение", label: "Медицина", color: "#d33150", path: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6Z" },
  { name: "Культура", label: "Культура", color: "#8644ba", path: "M2 9 12 3l10 6H2Z M5 12v5 M12 12v5 M19 12v5 M3 20h18" },
  { name: "Образование", label: "Образование", color: "#126cce", path: "M1.5 9 12 4l10.5 5L12 14Z M5 11v6q7 6 14 0v-6 M22 9v7" },
  { name: "Общественные пространства", label: "Благоустройство", color: "#10835f", path: "M12 22V12m-3 1 3 3 3-3 M12 2a6 6 0 0 1 6 6c6 4 2 12-6 10C4 20 0 12 6 8a6 6 0 0 1 6-6Z" },
  { name: "Спорт", label: "Спорт", color: "#c75b0a", path: "M3 9v6 M6 6v12 M6 12h12 M18 6v12 M21 9v6" },
];
const fallback = { color: "#556880", path: "M12 22s8-8 8-13a8 8 0 1 0-16 0c0 5 8 13 8 13Z M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z" };
const byName = new Map(themes.map(theme => [normalizeCategoryLabel(theme.name), theme]));
export function symbolFor(name: string): SymbolInfo {
  return byName.get(normalizeCategoryLabel(name)) ?? { ...fallback, name, label: name || "Без категории" };
}

export function CategoryIcon({ name, size = 22 }: { name: string; size?: number }) {
  const { path, color } = symbolFor(name);
  return (
    <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24" fill="none"
      stroke={color} strokeWidth="2.1" strokeLinejoin="round" strokeLinecap="round">
      <path d={path} />
    </svg>
  );
}

export function CategoryBadge({ name }: { name: string }) {
  return <span className="category-badge" title={name || "Без категории"} style={{ backgroundColor: symbolFor(name).color + "15" }}>
    <CategoryIcon name={name} />
  </span>;
}

const statuses = { done: CheckCircle, active: HardHat, paused: PauseCircle, planned: CalendarBlank, all: SquaresFour };
export function StatusIcon({ status }: { status: StatusGroup | "" }) {
  const Mark = statuses[status || "all"];
  return <Mark className={"status-icon is-" + status} size={17} weight="fill" aria-hidden="true" />;
}

export function CategoryBar({ categories, active, countFor, allStatusesCount, onChange, showAllStatuses }: {
  categories: string[];
  active: string;
  countFor: (category: string) => number;
  allStatusesCount: (category: string) => number;
  onChange: (category: string) => void;
  showAllStatuses: (category: string) => void;
}) {
  const [hint, setHint] = useState("");
  const dock = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const available = hint ? allStatusesCount(hint) : 0;
  useEffect(() => {
    if (!hint) return;
    const outside = (event: PointerEvent) => {
      if (!dock.current?.contains(event.target as Node)) setHint("");
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [hint]);
  function dismiss() {
    setHint("");
    trigger.current?.focus({ preventScroll: true });
  }
  if (!categories.length) return null;
  return (
    <div className="category-dock" role="group" aria-label="Быстрый выбор направления" ref={dock}
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setHint(""); }}
      onKeyDown={event => { if (hint && event.key === "Escape") { event.preventDefault(); dismiss(); } }}>
      <div className="category-strip">
        {categories.map(name => {
          const info = symbolFor(name);
          const chosen = normalizeCategoryLabel(active) === normalizeCategoryLabel(name);
          const count = countFor(name);
          const title = chosen ? "Показать все направления" : name + " · " + count;
          return <button type="button" key={name} className={!count && !chosen ? "empty-category" : ""}
            aria-label={name + " · " + count} aria-pressed={chosen} title={title}
            aria-expanded={!count && !chosen ? hint === name : undefined}
            style={{ color: info.color }} onClick={event => {
              if (!chosen && !count) {
                trigger.current = event.currentTarget;
                setHint(hint === name ? "" : name);
                return;
              }
              setHint("");
              onChange(chosen ? "" : name);
            }}>
            <CategoryIcon name={name} size={23} />
            <span>{info.label}</span>
          </button>;
        })}
      </div>
      {hint && <div className="category-hint" role="status">
        <button type="button" aria-label="Закрыть подсказку" onClick={dismiss}><X size={18}/></button>
        <strong>{hint}</strong>
        <span>{available ? "С выбранным статусом проектов нет." : "Нет проектов по выбранным условиям."}</span>
        {available > 0 && <button type="button" onClick={() => { dismiss(); showAllStatuses(hint); }}>
          Показать все статусы · {available}
        </button>}
      </div>}
    </div>
  );
}
