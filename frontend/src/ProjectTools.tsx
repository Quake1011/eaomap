import { useState } from "react";
import { BookmarkSimple, X } from "@phosphor-icons/react";
import { CategoryDialog } from "./projectSymbols";
import type { MapObject } from "./api";
import "./project-tools.css";

const storageKey = "eao-map:bookmarks:1";
type Saved = Record<number, string>;
export function useBookmarks(objects: MapObject[]) {
  const [saved, setSaved] = useState<Saved>(() => {
    try {
      const data = JSON.parse(localStorage.getItem(storageKey) || "{}");
      return data && typeof data === "object" && !Array.isArray(data) ? data : {};
    } catch {
      return {};
    }
  });
  const [problem, setProblem] = useState(false);
  const items = objects.filter((o) => Object.hasOwn(saved, o.db_id));
  function store(data: Saved) {
    setSaved(data);
    try {
      localStorage.setItem(storageKey, JSON.stringify(data));
      setProblem(false);
    } catch {
      setProblem(true);
    }
  }
  function toggle(item: MapObject) {
    const next = { ...saved };
    if (Object.hasOwn(next, item.db_id)) delete next[item.db_id];
    else next[item.db_id] = item.edited_at || "";
    store(next);
  }
  function seen(item: MapObject) {
    if (Object.hasOwn(saved, item.db_id) && item.edited_at && saved[item.db_id] !== item.edited_at)
      store({ ...saved, [item.db_id]: item.edited_at });
  }
  function updated(item: MapObject) {
    return !!item.edited_at && item.edited_at !== saved[item.db_id];
  }
  return { items, toggle, seen, problem, updated, count: items.filter(updated).length };
}

export function SavedProjects({
  list,
  open,
  close,
}: {
  list: ReturnType<typeof useBookmarks>;
  open: (o: MapObject) => void;
  close: () => void;
}) {
  const [ids, setIds] = useState<number[]>([]);
  const chosen = list.items.filter((o) => ids.includes(o.db_id));
  return (
    <CategoryDialog title="Избранное" close={close}>
      <div className="saved-projects">
        <p>
          {list.problem
            ? "Избранное доступно только до закрытия страницы."
            : "Список хранится в этом браузере. При следующем открытии карты здесь появятся отметки об изменениях."}
        </p>
        {!list.items.length && <p>Нажмите на закладку вверху карточки проекта, чтобы добавить его сюда.</p>}
        {list.items.length > 1 && <p>Отметьте два проекта для сравнения.</p>}
        {chosen.length === 2 && (
          <table>
            <caption>Сравнение проектов</caption>
            <thead>
              <tr>
                {chosen.map((o) => (
                  <th key={o.db_id} scope="col">
                    {o.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(
                [
                  ["Статус", "status"],
                  ["Год", "year"],
                  ["Готовность", "progress"],
                  ["Бюджет", "budget"],
                  ["Где", "locality"],
                  ["Срок", "deadline"],
                ] as const
              ).map(([label, key]) => (
                <tr key={key}>
                  {chosen.map((o) => (
                    <td key={o.db_id}>
                      <small>{label}</small>
                      {o[key] !== null && o[key] !== undefined && o[key] !== ""
                        ? String(o[key]) + (key === "progress" ? " %" : "")
                        : "—"}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {list.items.map((item) => (
          <div key={item.db_id} className="saved-item">
            {list.items.length > 1 && (
              <label>
                <input
                  aria-label={"Сравнить · " + item.name}
                  type="checkbox"
                  checked={ids.includes(item.db_id)}
                  disabled={chosen.length >= 2 && !ids.includes(item.db_id)}
                  onChange={(e) =>
                    setIds(e.target.checked ? [...ids, item.db_id] : ids.filter((i) => i !== item.db_id))
                  }
                />
              </label>
            )}
            <button type="button" onClick={() => open(item)}>
              {item.name}
              <small>
                {item.verification_status === "demo" ? "Демо · " : ""}
                {item.locality} · {item.year}
              </small>
              {list.updated(item) && <b>Обновлено</b>}
            </button>
            <button
              type="button"
              aria-label={"Убрать из избранного · " + item.name}
              onClick={() => {
                list.toggle(item);
                setIds(ids.filter((i) => i !== item.db_id));
              }}
            >
              <X size={18} />
            </button>
          </div>
        ))}
      </div>
    </CategoryDialog>
  );
}

export function BookmarkButton({ list, item }: { list: ReturnType<typeof useBookmarks>; item: MapObject }) {
  const active = list.items.some((o) => o.db_id === item.db_id);
  const label = active ? "Убрать из избранного" : "В избранное";
  return (
    <button
      type="button"
      className="icon-button"
      aria-label={label}
      title={label}
      aria-pressed={active}
      onClick={() => list.toggle(item)}
    >
      <BookmarkSimple size={19} weight={active ? "fill" : "regular"} />
    </button>
  );
}
