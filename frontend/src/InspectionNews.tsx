import { useRef, useState } from "react";
import { CaretLeft, CaretRight } from "@phosphor-icons/react";
import type { Passport } from "./territory";
import "./project-detail.css";

export function dateLabel(day: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return day;
  const date = new Date(day + "T12:00:00");
  return Number.isNaN(date.getTime()) ? day :
    date.toLocaleDateString("ru-RU", { day: "numeric", month: "long", year: "numeric" });
}

export function InspectionNews({ visits }: { visits: NonNullable<Passport["inspections"]> }) {
  const [index, setIndex] = useState(0);
  const start = useRef<{x: number; y: number} | null>(null);
  const visit = visits[index];
  if (!visit) return null;
  const move = (step: number) => setIndex(i => (i + visits.length + step) % visits.length);
  return (
    <section className="inspection-news" aria-label="Проверки объекта"
      onKeyDown={event => {
        if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
        event.preventDefault();
        event.stopPropagation();
        move(event.key === "ArrowRight" ? 1 : -1);
      }}
      onTouchStart={event => {
        const point = event.touches[0];
        start.current = event.touches.length === 1 ? { x: point.clientX, y: point.clientY } : null;
      }}
      onTouchCancel={() => { start.current = null; }}
      onTouchEnd={event => {
        const from = start.current;
        start.current = null;
        if (!from || event.touches.length) return;
        const point = event.changedTouches[0];
        const dx = point.clientX - from.x;
        if (Math.abs(dx) > Math.max(45, Math.abs(point.clientY - from.y) * 1.6)) move(dx < 0 ? 1 : -1);
      }}>
      <header>
        <h3>Проверки объекта</h3>
        {visits.length > 1 && <div>
          <button type="button" aria-label="Предыдущая проверка" onClick={() => move(-1)}><CaretLeft size={18}/></button>
          <span>{index + 1} из {visits.length}</span>
          <button type="button" aria-label="Следующая проверка" onClick={() => move(1)}><CaretRight size={18}/></button>
        </div>}
      </header>
      <article aria-live="polite" aria-atomic="true">
        {visit.date && <time dateTime={visit.date}>{dateLabel(visit.date)}</time>}
        {visit.description && <p>{visit.description}</p>}
      </article>
    </section>
  );
}
