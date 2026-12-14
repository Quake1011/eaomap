import { ArrowSquareOut, MapPinLine, Path, ClockCounterClockwise, Files } from "@phosphor-icons/react";
import { hasUsableMapPosition, type MapObject, type MapPhoto } from "./api";
import { measures } from "./territory";
import "./passport.css";

const dateLabel = (day: string) =>
  Number.isNaN(Date.parse(day + "T12:00:00"))
    ? day
    : new Date(day + "T12:00:00").toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });

export default function ProjectPassport({
  item,
  photos,
  open,
}: {
  item: MapObject;
  photos: MapPhoto[];
  open: (i: number) => void;
}) {
  const p = item.passport || {};
  const facts = [
    ["Состояние", p.condition],
    ["Последний осмотр", p.inspected && dateLabel(p.inspected)],
    ["По итогам осмотра", p.inspectionNote],
    ...(p.attributes || []).map((a) => [
      a.label,
      (a.kind === "date" ? dateLabel(a.value) : a.value) + (a.unit ? " " + a.unit : ""),
    ]),
    ["Программа", p.program],
    ["Инициатор", p.initiative],
    ["Участие команды «Единой России»", p.contribution],
    ["Финансирование", p.funding],
    ["Фактические расходы", p.spent && p.spent + " ₽"],
  ].filter((pair) => pair[1]);
  const hasRoute =
    hasUsableMapPosition(item) && item.coordinate_method !== "demo" && item.coordinate_method !== "approximate";
  return (
    <div className="project-passport">
      {p.outcome && (
        <section>
          <h3>Что изменилось</h3>
          <p>{p.outcome}</p>
        </section>
      )}
      {!!p.shapes?.length && (
        <div className="pass-area">
          <Path size={20} />
          <span>
            Границы на карте
            <br />≈ {measures(p.shapes)}
          </span>
        </div>
      )}
      {hasRoute && (
        <a
          href={"https://yandex.ru/maps/?rtext=~" + item.latitude + "%2C" + item.longitude}
          target="_blank"
          rel="noreferrer"
        >
          <MapPinLine size={19} /> Маршрут в Яндекс Картах <ArrowSquareOut size={15} />
        </a>
      )}
      {!!facts.length && (
        <section>
          <h3>Паспорт объекта</h3>
          <dl>
            {facts.map(([k, v], i) => (
              <div key={i}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {!!p.events?.length && (
        <section>
          <h3>
            <ClockCounterClockwise size={19} />
            История проекта
          </h3>
          <ol>
            {p.events.map((ev, i) => {
              const idx = ev.photo ? photos.findIndex((ph) => ph.src === ev.photo) : -1;
              return (
                <li key={i}>
                  <time dateTime={ev.date}>{dateLabel(ev.date)}</time>
                  <strong>{ev.title}</strong>
                  {ev.body && <p>{ev.body}</p>}
                  {idx >= 0 && (
                    <button type="button" onClick={() => open(idx)} aria-label={"Посмотреть фото · " + ev.title}>
                      <img loading="lazy" src={photos[idx].src} alt={photos[idx].alt || ev.title} />
                    </button>
                  )}
                  {ev.url && (
                    <a href={ev.url} target="_blank" rel="noreferrer">
                      Источник <ArrowSquareOut size={14} />
                    </a>
                  )}
                </li>
              );
            })}
          </ol>
        </section>
      )}
      {!!p.documents?.length && (
        <section>
          <h3>
            <Files size={19} />
            Документы и публикации
          </h3>
          {p.documents.map((doc, i) => (
            <a key={i} href={doc.url} target="_blank" rel="noreferrer">
              {doc.title}
              <ArrowSquareOut size={15} />
            </a>
          ))}
        </section>
      )}
    </div>
  );
}
