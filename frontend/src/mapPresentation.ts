export type StatusGroup = "active" | "done" | "planned" | "paused";

export const STATUS_GROUPS: Array<{ key: StatusGroup; label: string; color: string }> = [
  { key: "active", label: "В работе", color: "#c56b19" },
  { key: "done", label: "Завершено", color: "#16815f" },
  { key: "planned", label: "В плане", color: "#3976a8" },
  { key: "paused", label: "На паузе", color: "#8065a6" },
];

export function normalizeCategoryLabel(category: string): string {
  return String(category || "").normalize("NFKC").trim().replace(/\s+/g, " ").toLocaleLowerCase("ru");
}

export function uniqueCategoryLabels(values: Array<string | null | undefined>): string[] {
  const labels = new Map<string, string>();
  for (const value of values) {
    const label = String(value || "").normalize("NFKC").trim().replace(/\s+/g, " ");
    const key = normalizeCategoryLabel(label);
    if (key && !labels.has(key)) labels.set(key, label);
  }
  return [...labels.values()].sort((first, second) => first.localeCompare(second, "ru"));
}

export function statusGroupFor(status: string): StatusGroup {
  const value = String(status || "").normalize("NFKC").trim().replace(/\s+/g, " ").toLocaleLowerCase("ru");
  if (/^(реализован[аоы]?|введ[её]н[аоы]? в эксплуатацию)$/u.test(value) || value.includes("заверш") || value.includes("готов") || value.includes("выполн") || value.includes("сдан")) return "done";
  if (value.includes("пауза") || value.includes("приостанов") || value.includes("остановлен")) return "paused";
  if (value.includes("приёмк") || value.includes("закупк") || value.includes("работ") || value.includes("стро") || value.includes("реализ") || value.includes("исполня")) return "active";
  return "planned";
}

export function statusColor(group: StatusGroup): string {
  return STATUS_GROUPS.find((item) => item.key === group)?.color || STATUS_GROUPS[2].color;
}
