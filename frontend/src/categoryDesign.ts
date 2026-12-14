import { createContext, useContext } from "react";
import { normalizeCategoryLabel } from "./mapPresentation";

export type CategoryDesign = { name: string; icon: string; color: string };
export const palette = [
  ["#425ba9","Индиго"], ["#126cce","Синий"], ["#087f9b","Бирюзовый"], ["#10835f","Зелёный"],
  ["#567b1d","Оливковый"], ["#ae690b","Янтарный"], ["#c75b0a","Оранжевый"], ["#bd392d","Красный"],
  ["#d33150","Малиновый"], ["#b53483","Розовый"], ["#8644ba","Фиолетовый"], ["#556880","Графитовый"],
] as const;

// Geometry is shared between accessible SVG buttons and OpenLayers canvas markers.
export const symbols = [
  { id: "road", title: "Дороги", path: "M8 3 3 21 M16 3 21 21 M12 4v2 M12 10v3 M12 17v3" },
  { id: "utilities", title: "ЖКХ", path: "M2 10 12 2l10 8 M5 8v13h14V8 M12 9c-1 2-3 4-3 6a3 3 0 0 0 6 0c0-2-2-4-3-6Z" },
  { id: "health", title: "Медицина", path: "M9 3h6v6h6v6h-6v6H9v-6H3V9h6Z" },
  { id: "culture", title: "Культура", path: "M2 9 12 3l10 6H2Z M5 12v5 M12 12v5 M19 12v5 M3 20h18" },
  { id: "school", title: "Образование", path: "M1.5 9 12 4l10.5 5L12 14Z M5 11v6q7 6 14 0v-6 M22 9v7" },
  { id: "park", title: "Благоустройство", path: "M12 22V12m-3 1 3 3 3-3 M12 2a6 6 0 0 1 6 6c6 4 2 12-6 10C4 20 0 12 6 8a6 6 0 0 1 6-6Z" },
  { id: "sport", title: "Спорт", path: "M3 9v6 M6 6v12 M6 12h12 M18 6v12 M21 9v6" },
  { id: "pin", title: "Метка", path: "M12 22s8-8 8-13a8 8 0 1 0-16 0c0 5 8 13 8 13Z M15 9a3 3 0 1 1-6 0 3 3 0 1 1 6 0Z" },
  { id: "bus", title: "Автобус", path: "M4 17V6Q4 3 8 3H16Q20 3 20 6V17Q20 19 18 19H6Q4 19 4 17Z M4 12H20 M8 15.5h.3 M16 15.5h.3 M7 19v2 M17 19v2" },
  { id: "family", title: "Семья", path: "M12 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M2 20v-1a6 6 0 0 1 12 0v1 M21 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M16 15q6 0 6 5" },
  { id: "building", title: "Жильё", path: "M2 21H22 M5 21V3H15V21 M15 9H20V21 M9 7H11 M9 11H11 M9 15H11" },
  { id: "heart", title: "Поддержка", path: "M12 21 3.8 13C-2 6 6 0 12 6 18 0 26 6 20.2 13Z" },
  { id: "leaf", title: "Экология", path: "M20 3C16 6 2 2 4 15Q5 21 12 20C21 19 22 9 20 3Z M3 22 15 10" },
  { id: "bike", title: "Велосипед", path: "M9 16a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 1 1 7.5 0 M22.5 16a3.75 3.75 0 1 1-7.5 0 3.75 3.75 0 1 1 7.5 0 M5 16 10 8H16L11 16H5 M19 16 15 4H12 M11 16 8 6H6" },
  { id: "factory", title: "Промышленность", path: "M3 21V10L10 6V10L16 6V11H21V21Z M18 10V3H21V11 M7 16h1 M12 16h1 M17 16h1" },
  { id: "shield", title: "Безопасность", path: "M12 2 3 6V11Q3 18 12 22Q21 18 21 11V6Z M8 12 11 15 16 9" },
  { id: "light", title: "Освещение", path: "M9 16C9 13 5 13 5 8A7 7 0 1 1 19 8C19 13 15 13 15 16Z M9 19h6 M11 22h2" },
  { id: "book", title: "Библиотека", path: "M12 6Q7 3 2 5V19Q7 17 12 20Q17 17 22 19V5Q17 3 12 6V20" },
  { id: "music", title: "Музыка", path: "M9 17V5L21 2V15 M9 17a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0 M21 15a3.5 3 0 1 1-7 0 3.5 3 0 1 1 7 0" },
  { id: "train", title: "Железная дорога", path: "M5 14V5Q5 2 9 2H15Q19 2 19 5V14Q19 17 16 17H8Q5 17 5 14Z M5 10H19 M12 2V10 M9 17 5 22 M15 17 19 22 M7 20H17 M9 13.5h.1 M15 13.5h.1" },
  { id: "bridge", title: "Мост", path: "M2 15H22 M6 20V4 M18 20V4 M2 9 6 5Q12 17 18 5L22 9 M12 11V15" },
  { id: "water", title: "Вода", path: "M12 2C10 6 5 10 5 15a7 7 0 1 0 14 0C19 10 14 6 12 2Z M9 15q0 2 2 3" },
  { id: "paw", title: "Животные", path: "M6 17C6 15 10 10 12 10S18 15 18 17C18 23 14 20 12 20S6 23 6 17Z M4 9v2 M9 4v2 M15 4v2 M20 9v2" },
  { id: "star", title: "Память", path: "M12 2 15 9 22 10 17 15 18 22 12 18 6 22 7 15 2 10 9 9Z" },
];
const defaults = [
  { name: "Дороги", label: "Дороги", color: "#425ba9", icon: "road" },
  { name: "ЖКХ", label: "ЖКХ", color: "#087f9b", icon: "utilities" },
  { name: "Здравоохранение", label: "Медицина", color: "#d33150", icon: "health" },
  { name: "Культура", label: "Культура", color: "#8644ba", icon: "culture" },
  { name: "Образование", label: "Образование", color: "#126cce", icon: "school" },
  { name: "Общественные пространства", label: "Благоустройство", color: "#10835f", icon: "park" },
  { name: "Спорт", label: "Спорт", color: "#c75b0a", icon: "sport" },
];
const byName = new Map(defaults.map(row => [normalizeCategoryLabel(row.name), row]));
const byIcon = new Map(symbols.map(item => [item.id, item]));
export function categoryDesign(name: string, style?: Partial<CategoryDesign>) {
  const preset = byName.get(normalizeCategoryLabel(name));
  const symbol = byIcon.get(style?.icon || preset?.icon || "pin") || byIcon.get("pin")!;
  const color = style?.color && /^#[0-9a-f]{6}$/i.test(style.color) ? style.color : preset?.color || "#556880";
  return { name, icon: symbol.id, path: symbol.path, color, label: preset?.label || name || "Без категории" };
}

export function makeSymbolLookup(styles: CategoryDesign[]) {
  const index = new Map(styles.map(item => [normalizeCategoryLabel(item.name), categoryDesign(item.name, item)]));
  return (name: string) => index.get(normalizeCategoryLabel(name)) || categoryDesign(name);
}
export const CategorySymbols = createContext(makeSymbolLookup([]));
export const useSymbolFor = () => useContext(CategorySymbols);
