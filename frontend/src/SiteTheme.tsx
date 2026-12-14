import { useSyncExternalStore } from "react";
import { Desktop, Moon, Sun } from "@phosphor-icons/react";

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
  return <label className="site-theme" title={`Тема сайта — ${label}`}>
    <Icon size={20} aria-hidden="true"/>
    <select aria-label="Тема сайта" value={choice} onChange={event => window.setSiteTheme(event.target.value as Theme)}>
      {themes.map(([id,name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>;
}
