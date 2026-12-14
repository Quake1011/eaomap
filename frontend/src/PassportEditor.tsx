import { lazy, Suspense, useState } from "react";
import type { MapPhoto } from "./api";
import type { Passport, Field, Version } from "./territory";
import "./passport.css";

const TerritoryEditor = lazy(() => import("./TerritoryEditor"));
const kinds = { text: "Текст", number: "Число", boolean: "Да / нет", date: "Дата" };

export function FieldBuilder({ fields, change }: { fields: Field[]; change: (fields: Field[]) => void }) {
  const edit = (i: number, patch: Partial<Field>) =>
    change(fields.map((f, j) => (i === j ? { ...f, ...patch } : f)));
  return (
    <section className="pass-builder">
      <strong>Характеристики объектов · {fields.length}</strong>
      <p>Поля появятся в паспорте каждого объекта этой категории. Жители увидят заполненные значения.</p>
      {fields.map((f, i) => (
        <div className="pass-entry" key={f.id}>
          <label>
            Название поля
            <input
              required
              maxLength={60}
              value={f.label}
              placeholder="Например, число мест"
              onChange={(e) => edit(i, { label: e.target.value })}
            />
          </label>
          <div className="pass-tools">
            <label>
              Тип
              <select value={f.kind} onChange={(e) => edit(i, { kind: e.target.value as Field["kind"], unit: "" })}>
                {Object.entries(kinds).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            {f.kind === "number" && (
              <label>
                Единица
                <input
                  maxLength={16}
                  placeholder="м²"
                  value={f.unit}
                  onChange={(e) => edit(i, { unit: e.target.value })}
                />
              </label>
            )}
          </div>
          <div className="pass-tools">
            <label>
              <input
                type="checkbox"
                checked={f.required}
                onChange={(e) => edit(i, { required: e.target.checked })}
              />{" "}
              Обязательно
            </label>
            <button type="button" onClick={() => change(fields.filter((_, j) => i !== j))}>
              Убрать поле
            </button>
          </div>
        </div>
      ))}
      <div className="pass-tools">
        <button
          type="button"
          disabled={fields.length >= 24}
          onClick={() =>
            change([...fields, { id: crypto.randomUUID(), label: "", kind: "text", unit: "", required: false }])
          }
        >
          + Добавить поле
        </button>
      </div>
    </section>
  );
}

type Props = {
  value: Passport;
  change: (value: Passport) => void;
  fields: Field[];
  photos: MapPhoto[];
  lat: number;
  lon: number;
  versions: Version[];
  restore: (version: number) => Promise<void>;
};
export default function PassportEditor({ value: p, change, fields, photos, lat, lon, versions, restore }: Props) {
  const [showMap, setShowMap] = useState(false);
  const [loading, setLoading] = useState(false);
  const update = (patch: Partial<Passport>) => change({ ...p, ...patch });
  const events = p.events || [],
    docs = p.documents || [];
  const validPhotos = photos.filter((f) => f.src && f.type !== "video" && !f.src.startsWith("/api/demo-photo/"));
  const textField = (
    key: "program" | "initiative" | "contribution" | "outcome" | "funding" | "spent" | "inspectionNote",
    label: string,
    wide = false,
  ) => (
    <label className={"admin-field" + (wide ? " admin-field-wide" : "")}>
      <span>{label}</span>
      {wide ? (
        <textarea
          rows={2}
          maxLength={600}
          value={p[key] || ""}
          onChange={(e) => update({ [key]: e.target.value })}
        />
      ) : (
        <input maxLength={600} value={p[key] || ""} onChange={(e) => update({ [key]: e.target.value })} />
      )}
    </label>
  );
  return (
    <>
      <section tabIndex={-1} id="editor-section-5" className="admin-card admin-editor-section pass-edit">
        <div className="admin-section-heading">
          <div>
            <span>06</span>
            <h2>Паспорт объекта</h2>
          </div>
          <small>Публичные данные</small>
        </div>
        <div className="admin-form-grid">
          {textField("outcome", "Что изменилось для жителей", true)}
          {textField("program", "Программа или нацпроект")}
          {textField("initiative", "Инициатор")}
          {textField("contribution", "Как участвовала команда «Единой России»", true)}
          {textField("funding", "Источники финансирования")}
          {textField("spent", "Фактические расходы, ₽")}
          <label className="admin-field">
            <span>Состояние объекта</span>
            <select value={p.condition || ""} onChange={(e) => update({ condition: e.target.value })}>
              <option value="">Не оценивалось</option>
              {["Отличное", "Хорошее", "Удовлетворительное", "Требует ремонта", "Аварийное"].map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </label>
          <label className="admin-field">
            <span>Дата осмотра</span>
            <input type="date" value={p.inspected || ""} onChange={(e) => update({ inspected: e.target.value })} />
          </label>
          {textField("inspectionNote", "Что обнаружили при осмотре", true)}
          {!!fields.length && <h3 className="admin-field-wide">Характеристики категории</h3>}
          {fields.map((f) => {
            const val = p.values?.[f.id] || "";
            const set = (v: string) => update({ values: { ...p.values, [f.id]: v } });
            return (
              <label className="admin-field" key={f.id}>
                <span>
                  {f.label}
                  {f.unit && ", " + f.unit}
                  {f.required && " *"}
                </span>
                {f.kind === "boolean" ? (
                  <select required={f.required} value={val} onChange={(e) => set(e.target.value)}>
                    <option value="">Не указано</option>
                    <option>Да</option>
                    <option>Нет</option>
                  </select>
                ) : (
                  <input
                    required={f.required}
                    maxLength={240}
                    type={f.kind}
                    step={f.kind === "number" ? "any" : undefined}
                    value={val}
                    onChange={(e) => set(e.target.value)}
                  />
                )}
              </label>
            );
          })}
        </div>
        <h3>Документы и публикации</h3>
        {docs.map((d, i) => (
          <div className="pass-entry" key={i}>
            <label className="admin-field">
              <span>Название документа</span>
              <input
                required
                maxLength={120}
                value={d.title}
                onChange={(e) =>
                  update({ documents: docs.map((v, j) => (j === i ? { ...d, title: e.target.value } : v)) })
                }
              />
            </label>
            <label className="admin-field">
              <span>Ссылка HTTPS</span>
              <input
                required
                type="url"
                pattern="https://.+"
                maxLength={1500}
                value={d.url}
                onChange={(e) =>
                  update({ documents: docs.map((v, j) => (j === i ? { ...d, url: e.target.value } : v)) })
                }
              />
            </label>
            <div className="pass-tools">
              <button type="button" onClick={() => update({ documents: docs.filter((_, j) => i !== j) })}>
                Убрать ссылку
              </button>
            </div>
          </div>
        ))}
        <div className="pass-tools">
          <button
            type="button"
            disabled={docs.length >= 20}
            onClick={() => update({ documents: [...docs, { title: "", url: "" }] })}
          >
            + Добавить документ
          </button>
        </div>
      </section>
      <section tabIndex={-1} id="editor-section-6" className="admin-card admin-editor-section pass-edit">
        <div className="admin-section-heading">
          <div>
            <span>07</span>
            <h2>Границы на карте</h2>
          </div>
          <small>{p.shapes?.length ? "Частей · " + p.shapes.length : "Только метка"}</small>
        </div>
        {!showMap ? (
          <div className="pass-tools">
            <button type="button" onClick={() => setShowMap(true)}>
              Открыть редактор границ
            </button>
            <span>Участки, дороги, радиус и GeoJSON</span>
          </div>
        ) : (
          <Suspense fallback={<p>Загружаем карту…</p>}>
            <TerritoryEditor lat={lat} lon={lon} shapes={p.shapes || []} change={(shapes) => update({ shapes })} />
          </Suspense>
        )}
      </section>
      <section tabIndex={-1} id="editor-section-7" className="admin-card admin-editor-section pass-edit">
        <div className="admin-section-heading">
          <div>
            <span>08</span>
            <h2>История проекта</h2>
          </div>
          <small>Видна жителям</small>
        </div>
        <p>Добавьте важные события. После сохранения самые свежие появятся первыми.</p>
        {events.map((ev, i) => {
          const set = (patch: Partial<typeof ev>) =>
            update({ events: events.map((v, j) => (i === j ? { ...ev, ...patch } : v)) });
          return (
            <div key={i} className="pass-entry admin-form-grid">
              <label className="admin-field">
                <span>Дата события *</span>
                <input required type="date" value={ev.date} onChange={(e) => set({ date: e.target.value })} />
              </label>
              <label className="admin-field">
                <span>Событие *</span>
                <input required maxLength={150} value={ev.title} onChange={(e) => set({ title: e.target.value })} />
              </label>
              <label className="admin-field admin-field-wide">
                <span>Подробности</span>
                <textarea
                  rows={2}
                  maxLength={1200}
                  value={ev.body}
                  onChange={(e) => set({ body: e.target.value })}
                />
              </label>
              <label className="admin-field">
                <span>Источник HTTPS</span>
                <input
                  type="url"
                  pattern="https://.+"
                  maxLength={1500}
                  value={ev.url}
                  onChange={(e) => set({ url: e.target.value })}
                />
              </label>
              <label className="admin-field">
                <span>Фото из раздела «Медиа»</span>
                <select value={ev.photo} onChange={(e) => set({ photo: e.target.value })}>
                  <option value="">Без фото</option>
                  {ev.photo && !validPhotos.some((f) => f.src === ev.photo) && (
                    <option value={ev.photo}>Фото удалено, выберите другое</option>
                  )}
                  {validPhotos.map((f, j) => (
                    <option key={j} value={f.src}>
                      Фото {j + 1} {f.caption}
                    </option>
                  ))}
                </select>
              </label>
              <div className="pass-tools">
                <button type="button" onClick={() => update({ events: events.filter((_, j) => i !== j) })}>
                  Убрать событие
                </button>
              </div>
            </div>
          );
        })}
        <div className="pass-tools">
          <button
            type="button"
            disabled={events.length >= 60}
            onClick={() => update({ events: [...events, { title: "", date: "", url: "", body: "", photo: "" }] })}
          >
            + Добавить событие
          </button>
        </div>
      </section>
      {!!versions.length && (
        <section tabIndex={-1} id="editor-section-8" className="admin-card admin-editor-section pass-edit">
          <div className="admin-section-heading">
            <div>
              <span>09</span>
              <h2>Версии записи</h2>
            </div>
            <small>Только для команды</small>
          </div>
          <p>
            Последние 20 версий перед правкой. Загрузка заменит текущий черновик. Для публикации нажмите «Сохранить
            объект». Оценки и отзывы сохранятся.
          </p>
          {versions.map((v) => (
            <div key={v.id} className="pass-tools pass-version">
              <span>
                До правки · {new Date(v.changed_at).toLocaleString("ru-RU")} · {v.changed_by}
              </span>
              <button
                type="button"
                disabled={loading}
                onClick={async () => {
                  if (!window.confirm("Загрузить эту версию в форму? Несохранённые изменения пропадут.")) return;
                  setLoading(true);
                  try {
                    await restore(v.id);
                  } finally {
                    setLoading(false);
                  }
                }}
              >
                Загрузить в форму
              </button>
            </div>
          ))}
        </section>
      )}
    </>
  );
}
