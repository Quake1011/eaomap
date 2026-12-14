import { ThemePicker } from "./SiteTheme";
import { useEffect, useState } from "react";
import {
  Buildings, Check, CircleDashed, Fire, GridFour, MapPin,
  Polygon, Ruler, TextT, ArrowCounterClockwise, X, MapTrifold,
} from "@phosphor-icons/react";
import useDialogFocus from "./useDialogFocus";

const overlays = [
  ["region", "Граница области", Polygon],
  ["districts", "Границы районов", CircleDashed],
  ["names", "Названия районов", TextT],
  ["settlements", "Населённые пункты", Buildings],
  ["grid", "Сетка координат", GridFour],
  ["scale", "Линейка масштаба", Ruler],
] as const;
const modes = [
  ["points", "Метки", MapPin, "Цвет и значок показывают направление проекта."],
  ["heat", "Плотность", Fire, "Чем теплее цвет, тем больше объектов рядом. Нажмите на пятно, чтобы открыть проекты."],
  ["counts", "Районы", MapTrifold, "Числа показывают проекты с координатами по выбранным фильтрам. Нажмите на район, чтобы перейти к меткам."],
] as const;
const bases = [["street", "Улицы"], ["mono", "Моно"], ["plain", "Схема"]] as const;
export type MapSettings = Record<typeof overlays[number][0], boolean> & {
  base: typeof bases[number][0];
  mode: typeof modes[number][0];
};
const defaults: MapSettings = {
  base: "street", mode: "points", region: true,
  districts: true, names: true, settlements: true, grid: false, scale: false,
};
const storageKey = "eao.map.settings.v1";

function readSettings() {
  const next = { ...defaults };
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey) || "{}");
    for (const [key] of overlays) if (typeof saved?.[key] === "boolean") next[key] = saved[key];
    if (modes.some(([id]) => id === saved?.mode)) next.mode = saved.mode;
    if (bases.some(([id]) => id === saved?.base)) next.base = saved.base;
  } catch { /* Storage is optional. */ }
  return next;
}

export function useMapSettings() {
  const [settings, setSettings] = useState(readSettings);
  useEffect(() => {
    try { localStorage.setItem(storageKey, JSON.stringify(settings)); } catch { /* private browsing */ }
  }, [settings]);
  return { settings, setSettings };
}

type Props = { settings: MapSettings; change: (next: MapSettings) => void; close: () => void };
export function LayerPanel({settings, change, close}: Props) {
  const ref = useDialogFocus<HTMLElement>(true, close);
  return <div className="layers-shade" onClick={event => { if (event.target === event.currentTarget) close(); }}>
    <section className="layers-panel" id="map-layer-menu" aria-label="Слои и тема" role="dialog" aria-modal="true" ref={ref}>
      <header><h2>Слои и тема</h2><button type="button" aria-label="Закрыть настройки карты" onClick={close}><X size={21}/></button></header>
      <div className="layers-body">
        <strong>Проекты</strong>
        <div className="map-options mode-options" role="group" aria-label="Отображение проектов">
          {modes.map(([id,label,Icon]) => <button type="button" key={id} aria-pressed={settings.mode === id}
            onClick={() => change({...settings, mode:id})}><Icon size={22} weight="duotone"/>{label}</button>)}
        </div>
        <p aria-live="polite">{modes.find(([id]) => id === settings.mode)?.[3]}</p>
        <strong>Основа карты</strong>
        <div className="map-options base-options" role="group" aria-label="Основа карты">
          {bases.map(([id,label]) => <button type="button" key={id} aria-pressed={settings.base === id}
            onClick={() => change({...settings, base:id})}><span className={id}/>{label}</button>)}
        </div>
        <div className="overlay-options">
          {overlays.map(([id,label,Icon]) => <button type="button" role="switch" key={id} aria-checked={settings[id]}
            onClick={() => change({...settings, [id]:!settings[id]})}>
            <Icon size={20} weight="duotone"/>{label}<span>{settings[id] && <Check size={13} weight="bold"/>}</span>
          </button>)}
        </div>
        <ThemePicker/>
      </div>
      <footer>
        <button type="button" onClick={() => change({...defaults})}><ArrowCounterClockwise size={16}/>Сбросить слои</button>
        <button type="button" onClick={close}>Готово</button>
      </footer>
    </section>
  </div>;
}
