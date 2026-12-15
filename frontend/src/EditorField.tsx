import { cloneElement, useId, type ReactElement, type ReactNode } from "react";
import "./editor-field.css";

type FieldProps = {
  label: ReactNode;
  hint: string;
  wide?: boolean;
  className?: string;
  children: ReactElement<{ "aria-describedby"?: string; "aria-labelledby"?: string }>;
};

export function EditorField({ label, hint, wide, className = "admin-field", children }: FieldProps) {
  const id = useId();
  return (
    <label className={className + (wide ? " admin-field-wide" : "")}>
      <span id={id}>{label}</span>
      {cloneElement(children, { "aria-labelledby": id, "aria-describedby": id + "-hint" })}
      <small id={id + "-hint"} className="editor-hint">{hint}</small>
    </label>
  );
}

export function todayInRegion() {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Vladivostok" }).format(new Date());
}

const participants = [
  ["customer", "Заказчик", "Заключает договор и принимает результат работ.", "Управление образования"],
  ["contractor", "Подрядчик", "Выполняет работы по договору.", "ООО «Примерстрой»"],
  ["responsible", "Ответственный", "Организует работу на месте и решает текущие вопросы.", "Директор школы"],
  ["supervisor", "Куратор", "Контролирует соблюдение сроков и качество работ.", "Специалист технадзора"],
] as const;

const schedule = [
  ["start_date", "Начало работ", "Когда работы начались или должны начаться по плану.", "1 июня 2026"],
  ["deadline", "Плановый срок завершения", "К какому сроку планируют закончить работы.", "31 августа 2026"],
  ["updated_at", "Данные актуальны на", "Когда в последний раз сверили сведения об объекте.", "15 июля 2026"],
  ["risk", "Риски", "Что может помешать завершить работы в срок.", "Задержка поставки окон"],
] as const;

type TeamProps = {
  editor: Record<string, unknown>;
  update: (key: string, value: string) => void;
  completedOn: string;
  setCompletedOn: (date: string) => void;
};

export function TeamAndSchedule({ editor, update, completedOn, setCompletedOn }: TeamProps) {
  const deadlineYear = String(editor.deadline || "").match(/\b(\d{4})\b/)?.[1];
  const checkYear = deadlineYear && Number(deadlineYear) > new Date().getFullYear() + 100;
  const field = ([key, label, hint, example]: typeof participants[number] | typeof schedule[number]) => (
    <EditorField key={key} label={label} hint={key === "deadline" && checkYear
      ? "Проверьте год. До указанного срока больше 100 лет."
      : hint}>
      <input placeholder={example} value={String(editor[key] || "")}
        onChange={event => update(key, event.target.value)} />
    </EditorField>
  );
  return (
    <>
      <fieldset className="editor-group">
        <legend>Кто за что отвечает</legend>
        <p>Укажите только известные роли. Одна организация может совмещать несколько ролей. В пустых полях приведены примеры для ремонта школы.</p>
        <div className="admin-form-grid">{participants.map(field)}</div>
      </fieldset>
      <fieldset className="editor-group">
        <legend>Сроки и риски</legend>
        <div className="admin-form-grid">
          {field(schedule[0])}
          <EditorField label="Дата окончания работ" hint="Когда работы фактически завершили. До этого оставьте поле пустым.">
            <input type="date" max={todayInRegion()} value={completedOn} onChange={event => setCompletedOn(event.target.value)} />
          </EditorField>
          {schedule.slice(1).map(field)}
        </div>
      </fieldset>
    </>
  );
}
