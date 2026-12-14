import { useEffect, useId, useRef, useState, useSyncExternalStore } from "react";
import { CaretDown, Check, Desktop, Moon, Sun } from "@phosphor-icons/react";

const themes = [["system", "Авто", Desktop], ["light", "Светлая", Sun], ["dark", "Тёмная", Moon]] as const;
type Theme = typeof themes[number][0];

declare global {
  interface Window { setSiteTheme: (theme: Theme) => void }
}

function subscribe(update: () => void) {
  window.addEventListener("eao-theme-change", update);
  return () => window.removeEventListener("eao-theme-change", update);
}

function useThemeChoice() {
  return useSyncExternalStore(subscribe, () => document.documentElement.dataset.themeChoice || "system");
}

export function useDarkTheme() {
  return useSyncExternalStore(subscribe, () => document.documentElement.dataset.theme === "dark");
}

export function ThemePicker() {
  const choice = useThemeChoice();
  return <div className="theme-picker">
    <strong>Тема сайта</strong>
    <div role="group" aria-label="Тема сайта" className="map-options">
      {themes.map(([id,label,Icon]) => <button type="button" key={id} aria-pressed={choice === id}
        onClick={() => window.setSiteTheme(id)}><Icon size={18} weight="duotone"/>{label}</button>)}
    </div>
  </div>;
}

export function ThemeSelect() {
  const choice = useThemeChoice();
  const [, label, Icon] = themes.find(([id]) => id === choice) || themes[0];
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    if (!open) return;
    const outside = (e: PointerEvent) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    root.current?.querySelector<HTMLButtonElement>('[aria-pressed=true]')?.focus({preventScroll:true});
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  function close() {
    setOpen(false);
    trigger.current?.focus({preventScroll:true});
  }
  return <div className="site-theme" ref={root}
    onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}
    onKeyDown={e => {
      if (e.key === "Escape" && open) { e.preventDefault(); e.stopPropagation(); close(); }
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
      e.preventDefault();
      if (!open) { setOpen(true); return; }
      const buttons = Array.from(e.currentTarget.querySelectorAll<HTMLButtonElement>("[aria-pressed]"));
      const next = buttons.indexOf(e.target as HTMLButtonElement) + (e.key === "ArrowDown" ? 1 : -1);
      buttons[e.key === "Home" ? 0 : e.key === "End" ? buttons.length - 1 : (next + buttons.length) % buttons.length]?.focus();
    }}>
    <button className="theme-trigger" type="button" ref={trigger} aria-expanded={open} aria-controls={open ? id : undefined}
      aria-label={`Тема сайта — ${label}`} onClick={() => setOpen(!open)}>
      <Icon size={20} weight="duotone"/><span>{label}</span><CaretDown size={14} weight="bold"/>
    </button>
    {open && <div id={id} role="group" aria-label="Тема сайта" className="theme-choices">
      <strong>Тема сайта</strong>
      {themes.map(([value, name, Glyph]) => <button key={value} type="button" aria-pressed={choice === value}
        onClick={() => { window.setSiteTheme(value); close(); }}>
        <Glyph size={21} weight="duotone"/>{value === "system" ? "Как в системе" : name}
        {choice === value && <Check size={17} weight="bold"/>}
      </button>)}
    </div>}
  </div>;
}
