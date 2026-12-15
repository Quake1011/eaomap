import { EditorField } from "./EditorField";
import { BrandLoader } from "./BrandLoader";
import { adminFetch } from "./adminClient";
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ArrowSquareOut, Check, ClockCounterClockwise, Flag, MapPin, Plus, SpinnerGap } from "@phosphor-icons/react";
import "./inspections.css";

type Role = "admin" | "editor" | "monitor" | "volunteer";
type InspectionStatus = "assigned" | "submitted" | "revision_requested" | "confirmed" | "cancelled";
type Volunteer = { id: number; username: string };
type ObjectChoice = { db_id: number; name: string; category: string; district: string; locality: string; year?: string | number | null };
type InspectionEvent = {
  action: string;
  from_status: string;
  to_status: string;
  note: string;
  created_at: string;
  actor_username: string | null;
};
type InspectionAttachment = { id: number; original_name: string; content_type: string; size_bytes: number; uploaded_at: string };
type Inspection = {
  id: number;
  object_id: number | null;
  object_label: string;
  object_locality: string | null;
  object_district: string | null;
  title: string;
  instructions: string;
  due_date: string;
  status: InspectionStatus;
  assigned_to: number | null;
  volunteer_username: string | null;
  coordinator_username: string | null;
  report_body: string;
  evidence_url: string;
  coordinator_note: string;
  attachments: InspectionAttachment[];
  created_at: string;
  submitted_at: string | null;
  confirmed_at: string | null;
  history: InspectionEvent[];
};

const statusLabels: Record<InspectionStatus, string> = {
  assigned: "Назначена",
  submitted: "Отчёт на проверке",
  revision_requested: "Нужно уточнение",
  confirmed: "Подтверждена",
  cancelled: "Отменена",
};

const actionLabels: Record<string, string> = {
  assigned: "Проверка назначена",
  report_submitted: "Отчёт передан",
  coordinator_review: "Решение координатора",
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await adminFetch(path, { ...init, headers, credentials: "same-origin" });
  const body = await response.text();
  let result: Record<string, unknown> = {};
  try { result = body ? JSON.parse(body) as Record<string, unknown> : {}; } catch { result = {}; }
  if (!response.ok) {
    const code = String(result.error || result.message || `Ошибка сервера ${response.status}`);
    const messages: Record<string, string> = {
      inspection_object_not_verified: "Для проверки выберите объект с подтверждённым источником и точной координатой.",
      inspection_volunteer_not_found: "Учётная запись волонтёра не найдена. Обновите список команды.",
      inspection_not_found: "Проверка недоступна или уже снята с вашего назначения.",
      inspection_wrong_state: "Статус проверки изменился. Обновите страницу и проверьте историю.",
      invalid_inspection_report: "Добавьте отчёт длиной от 30 до 5000 символов.",
      invalid_inspection_evidence_url: "Ссылка на материалы должна начинаться с https://.",
    };
    throw new Error(messages[code] || code);
  }
  return result as T;
}

function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", ...(value.length > 10 ? { timeStyle: "short" as const } : {}) }).format(date);
}

function InspectionsWorkspace({ role }: { role: Role }) {
  const isVolunteer = role === "volunteer";
  const [inspections, setInspections] = useState<Inspection[]>([]);
  const [volunteers, setVolunteers] = useState<Volunteer[]>([]);
  const [objects, setObjects] = useState<ObjectChoice[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [objectId, setObjectId] = useState("");
  const [volunteerId, setVolunteerId] = useState("");
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [dueDate, setDueDate] = useState(() => {
    const date = new Date();
    date.setDate(date.getDate() + 7);
    return date.toISOString().slice(0, 10);
  });
  const [reports, setReports] = useState<Record<number, string>>({});
  const [inspectionFiles, setInspectionFiles] = useState<Record<number, File[]>>({});
  const [evidenceLinks, setEvidenceLinks] = useState<Record<number, string>>({});
  const [reviewNotes, setReviewNotes] = useState<Record<number, string>>({});

  const load = useCallback(async () => {
    setError("");
    try {
      const result = await request<{ inspections: Inspection[]; volunteers: Volunteer[]; objects: ObjectChoice[] }>("/api/admin/inspections");
      setInspections(result.inspections || []);
      setVolunteers(result.volunteers || []);
      setObjects(result.objects || []);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось загрузить проверки");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { void load(); }, [load]);

  const createInspection = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setBusyId(0);
    setError("");
    setNotice("");
    try {
      await request("/api/admin/inspections", {
        method: "POST",
        body: JSON.stringify({ object_id: Number(objectId), volunteer_id: Number(volunteerId), title, instructions, due_date: dueDate }),
      });
      setTitle("");
      setInstructions("");
      setNotice("Проверка назначена. Волонтёр увидит её в своём кабинете.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось назначить проверку");
    } finally {
      setBusyId(null);
    }
  };

  const submitReport = async (event: FormEvent<HTMLFormElement>, inspection: Inspection) => {
    event.preventDefault();
    setBusyId(inspection.id);
    setError("");
    setNotice("");
    try {
      const files = inspectionFiles[inspection.id] || [];
      const hasExistingPdf = inspection.attachments.some((item) => item.content_type === "application/pdf");
      const hasSelectedPdf = files.some((file) => file.type === "application/pdf" || file.name.toLocaleLowerCase("ru").endsWith(".pdf"));
      if (!hasExistingPdf && !hasSelectedPdf) {
        throw new Error("Перед отправкой приложите итоговый PDF-отчёт.");
      }
      if (files.length) {
        const form = new FormData();
        files.forEach((file) => form.append("files", file));
        await request(`/api/admin/inspections/${inspection.id}/attachments`, { method: "POST", body: form });
      }
      await request(`/api/admin/inspections/${inspection.id}/submit`, {
        method: "PATCH",
        body: JSON.stringify({ report_body: reports[inspection.id] || "", evidence_url: evidenceLinks[inspection.id] || "" }),
      });
      setNotice("Отчёт передан координатору на проверку.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось отправить отчёт");
    } finally {
      setBusyId(null);
    }
  };

  const reviewInspection = async (inspection: Inspection, status: "confirmed" | "revision_requested") => {
    const note = (reviewNotes[inspection.id] || "").trim();
    if (status === "revision_requested" && note.length < 5) {
      setError("Напишите, что нужно уточнить в отчёте.");
      return;
    }
    setBusyId(inspection.id);
    setError("");
    setNotice("");
    try {
      await request(`/api/admin/inspections/${inspection.id}/review`, {
        method: "PATCH",
        body: JSON.stringify({ status, note }),
      });
      setNotice(status === "confirmed" ? "Результат проверки подтверждён и учтён в статистике." : "Отчёт возвращён волонтёру на уточнение.");
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось сохранить решение");
    } finally {
      setBusyId(null);
    }
  };

  const counts = {
    active: inspections.filter((item) => ["assigned", "revision_requested"].includes(item.status)).length,
    submitted: inspections.filter((item) => item.status === "submitted").length,
    confirmed: inspections.filter((item) => item.status === "confirmed").length,
  };

  return (
    <div className="admin-content-grid inspection-workspace">
      <header className="admin-page-heading inspection-heading">
        <div><span className="admin-eyebrow">Полевой контроль</span><h1>{isVolunteer ? "Мои проверки" : "Общественные проверки"}</h1>
          <p>{isVolunteer ? "Откройте назначение, зафиксируйте результат и передайте отчёт координатору." : "Назначайте проверки по подтверждённым объектам и учитывайте только результаты, которые проверил координатор."}</p>
        </div>
        {!isVolunteer && <div className="inspection-target"><strong>{counts.confirmed}<span> / 50</span></strong><small>подтверждено</small></div>}
      </header>

      {error && <div className="admin-alert is-error" role="alert">{error}</div>}
      {notice && <div className="admin-alert is-success" role="status"><Check size={15} />{notice}</div>}

      {!isVolunteer && <section className="inspection-metrics" aria-label="Сводка проверок">
        <article><span>Назначено</span><strong>{counts.active}</strong><small>ожидает выезда или уточнения</small></article>
        <article><span>На проверке</span><strong>{counts.submitted}</strong><small>нужна оценка координатора</small></article>
        <article><span>Подтверждено</span><strong>{counts.confirmed}</strong><small>входит в целевой показатель</small></article>
      </section>}

      {!isVolunteer && <section className="admin-card inspection-create-card">
        <div className="admin-card-heading"><div><h2>Назначить проверку</h2><p>Выберите объект, ответственного волонтёра и срок.</p></div><span className="admin-card-icon"><Plus size={17} /></span></div>
        {volunteers.length === 0 ? <p className="inspection-guidance">Сначала создайте учётную запись с ролью «Волонтёр» в разделе «Доступы команды».</p> : null}
        {objects.length === 0 ? <p className="inspection-guidance">Пока нет объектов с подтверждённым источником и точной координатой. Такие объекты появятся здесь после проверки данных.</p> : null}
        <form className="inspection-create-form" onSubmit={(event) => void createInspection(event)}>
          <EditorField className="admin-field inspection-field-object" label="Объект" hint="Выберите объект карты, который нужно осмотреть.">
            <select required value={objectId} onChange={(event) => setObjectId(event.target.value)} disabled={!objects.length}>
              <option value="">Выберите объект</option>
              {objects.map((item) => <option key={item.db_id} value={item.db_id}>{item.name} · {item.locality || item.district}</option>)}
            </select>
          </EditorField>
          <EditorField className="admin-field" label="Волонтёр" hint="Волонтёр получит задание и отправит отчёт.">
            <select required value={volunteerId} onChange={(event) => setVolunteerId(event.target.value)} disabled={!volunteers.length}>
              <option value="">Выберите волонтёра</option>
              {volunteers.map((item) => <option key={item.id} value={item.id}>{item.username}</option>)}
            </select>
          </EditorField>
          <EditorField className="admin-field" label="Срок выполнения" hint="До какого дня нужно прислать отчёт.">
            <input required type="date" min={new Date().toISOString().slice(0, 10)} value={dueDate} onChange={(event) => setDueDate(event.target.value)} />
          </EditorField>
          <EditorField className="admin-field inspection-field-title" label="Название проверки" hint="Коротко назовите цель выезда. Например, «Доступность входа».">
            <input required maxLength={160} value={title} onChange={(event) => setTitle(event.target.value)} />
          </EditorField>
          <EditorField className="admin-field inspection-field-instructions" label="Что проверить" hint="Перечислите конкретные действия. Например, проверить пандус и сфотографировать вход со стороны улицы.">
            <textarea maxLength={1600} rows={3} value={instructions} onChange={(event) => setInstructions(event.target.value)} placeholder="Критерии, ориентиры и важные детали для выезда" />
          </EditorField>
          <button className="admin-primary-button" type="submit" disabled={busyId === 0 || !objects.length || !volunteers.length || !title.trim() || !objectId || !volunteerId}>
            {busyId === 0 ? <SpinnerGap className="spin" size={16} /> : <Flag size={16} />} Назначить проверку
          </button>
        </form>
      </section>}

      <section className="inspection-list-section" aria-label="Список проверок">
        <div className="inspection-list-heading"><div><h2>{isVolunteer ? "Назначения" : "Реестр проверок"}</h2><p>{inspections.length} записей</p></div><button className="admin-secondary-button" type="button" onClick={() => void load()} disabled={loading}><ClockCounterClockwise size={15} /> Обновить</button></div>
        {loading ? <BrandLoader label="Загружаем проверки"/> : inspections.length === 0 ? (
          <div className="admin-empty inspection-empty"><Flag size={23} /><strong>{isVolunteer ? "Пока нет назначений" : "Проверки ещё не назначены"}</strong><span>{isVolunteer ? "Новые задачи появятся здесь после назначения координатором." : "Создайте первое назначение. Отчёты попадут в статистику только после подтверждения."}</span></div>
        ) : <div className="inspection-list">{inspections.map((inspection) => {
          const canSubmit = isVolunteer && ["assigned", "revision_requested"].includes(inspection.status);
          const canReview = !isVolunteer && inspection.status === "submitted";
          const busy = busyId === inspection.id;
          return <article className={`inspection-card is-${inspection.status}`} key={inspection.id}>
            <header className="inspection-card-header">
              <div><span className="inspection-kicker">Проверка #{inspection.id} · до {formatDate(inspection.due_date)}</span><h3>{inspection.title}</h3>
                <p className="inspection-object"><MapPin size={14} />{inspection.object_label}{inspection.object_locality ? ` · ${inspection.object_locality}` : ""}{inspection.object_district ? ` · ${inspection.object_district}` : ""}</p>
              </div>
              <span className={`inspection-status is-${inspection.status}`}>{statusLabels[inspection.status]}</span>
            </header>
            {!isVolunteer && <p className="inspection-assignee">Волонтёр: <strong>{inspection.volunteer_username || "Учётная запись удалена"}</strong></p>}
            {inspection.instructions && <p className="inspection-instructions">{inspection.instructions}</p>}
            {inspection.status === "revision_requested" && inspection.coordinator_note && <p className="inspection-review-note"><strong>Что уточнить:</strong> {inspection.coordinator_note}</p>}

            {(inspection.report_body || inspection.attachments.length > 0) && <div className="inspection-report"><span>Отчёт волонтёра</span>{inspection.report_body && <p>{inspection.report_body}</p>}{inspection.attachments.length > 0 && <ul>{inspection.attachments.map((item) => <li key={item.id}><a href={`/api/admin/inspections/attachments/${item.id}`} target="_blank" rel="noreferrer">{item.original_name} <ArrowSquareOut size={14} /></a><small>{item.content_type === "application/pdf" ? "PDF-отчёт" : "Материал"} · {Math.max(1, Math.round(item.size_bytes / 1024))} КБ</small></li>)}</ul>}{inspection.evidence_url && <a href={inspection.evidence_url} target="_blank" rel="noreferrer">Дополнительная ссылка <ArrowSquareOut size={14} /></a>}</div>}

            {canSubmit && <form className="inspection-action-form" onSubmit={(event) => void submitReport(event, inspection)}>
              <label className="admin-field">Что удалось проверить<textarea required minLength={30} maxLength={5000} rows={5} value={reports[inspection.id] ?? inspection.report_body} onChange={(event) => setReports((current) => ({ ...current, [inspection.id]: event.target.value }))} placeholder="Опишите фактическое состояние объекта, доступность, качество и замечания. Не добавляйте персональные данные." /></label>
              <label className="admin-field">Ссылка на фото или документы<input type="url" inputMode="url" value={evidenceLinks[inspection.id] ?? inspection.evidence_url} onChange={(event) => setEvidenceLinks((current) => ({ ...current, [inspection.id]: event.target.value }))} placeholder="https://…" /></label>
              <label className="admin-field inspection-upload-field">PDF-отчёт и фотографии<input type="file" accept="application/pdf,image/jpeg,image/png,image/webp,.pdf,.jpg,.jpeg,.png,.webp" multiple onChange={(event) => setInspectionFiles((current) => ({ ...current, [inspection.id]: Array.from(event.target.files || []) }))} /><small>Нужен один PDF. Можно добавить до пяти фотографий; общий объём — до 30 МБ.</small></label>
              <button className="admin-primary-button" type="submit" disabled={busy || (reports[inspection.id] ?? inspection.report_body).trim().length < 30 || (!inspection.attachments.some((item) => item.content_type === "application/pdf") && !(inspectionFiles[inspection.id] || []).some((file) => file.type === "application/pdf" || file.name.toLocaleLowerCase("ru").endsWith(".pdf")))}>{busy ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />} Передать отчёт</button>
            </form>}

            {canReview && <div className="inspection-review-form">
              <label className="admin-field">Комментарий координатора<textarea rows={3} maxLength={1200} value={reviewNotes[inspection.id] ?? ""} onChange={(event) => setReviewNotes((current) => ({ ...current, [inspection.id]: event.target.value }))} placeholder="Пояснение для волонтёра или отметка о подтверждении" /></label>
              <div><button className="admin-primary-button" type="button" disabled={busy} onClick={() => void reviewInspection(inspection, "confirmed")}>{busy ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />} Подтвердить результат</button>
                <button className="admin-secondary-button" type="button" disabled={busy || (reviewNotes[inspection.id] || "").trim().length < 5} onClick={() => void reviewInspection(inspection, "revision_requested")}>Вернуть на уточнение</button></div>
            </div>}

            {inspection.status === "submitted" && isVolunteer && <p className="inspection-waiting-note">Отчёт отправлен {formatDate(inspection.submitted_at)}. Координатор проверит его и обновит статус.</p>}
            {inspection.status === "confirmed" && <p className="inspection-confirmed-note">Результат подтверждён координатором{inspection.confirmed_at ? ` · ${formatDate(inspection.confirmed_at)}` : ""}. Эта проверка учтена в статистике.</p>}

            {inspection.history.length > 0 && <details className="inspection-history"><summary>История изменений · {inspection.history.length}</summary><ol>{inspection.history.map((event, index) => <li key={`${event.created_at}-${index}`}><span>{actionLabels[event.action] || event.action}</span><small>{formatDate(event.created_at)}{event.actor_username ? ` · ${event.actor_username}` : ""}</small>{event.note && <p>{event.note}</p>}</li>)}</ol></details>}
          </article>;
        })}</div>}
      </section>
      <p className="inspection-data-note">В статистику входят только отчёты по подтверждённым объектам, которые координатор проверил и подтвердил. Переписка с органами власти и официальные обращения ведутся отдельно по утверждённому регламенту.</p>
    </div>
  );
}

export default InspectionsWorkspace;
