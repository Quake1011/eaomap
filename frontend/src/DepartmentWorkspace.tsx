import { BrandLoader } from "./BrandLoader";
import { adminFetch } from "./adminClient";
import { useEffect, useMemo, useState } from "react";
import type { FormEvent } from "react";
import {
  ArrowRight,
  Buildings,
  Check,
  ClockCounterClockwise,
  FilePdf,
  Flag,
  MapPin,
  MagnifyingGlass,
  Paperclip,
  SpinnerGap,
} from "@phosphor-icons/react";
import "./department.css";

type Attachment = { id: number; original_name: string; content_type: string; file_size: number; created_at: string };
type ReportResponse = {
  id: number;
  response: string;
  actions_taken: string;
  agency_name: string;
  author_username: string;
  created_at: string;
  attachments: Attachment[];
};
type ReportEvent = { id: number; actor_label: string; event_type: string; from_status: string; to_status: string; summary: string; created_at: string };
type Report = {
  id: number;
  object_id: number | null;
  object_label: string;
  object_locality: string | null;
  object_verification_status: string | null;
  kind: string;
  location: string;
  district: string;
  body: string;
  status: string;
  created_at: string;
  updated_at: string;
  assigned_at: string;
  events: ReportEvent[];
  responses: ReportResponse[];
};
type Pagination = { page: number; page_size: number; total_items: number; total_pages: number };
type Summary = { total: number; active: number; awaiting_response: number; resolved: number; closed: number };
type ReportPage = { rows: Report[]; districts: string[]; summary: Summary; pagination: Pagination };

const statusLabels: Record<string, string> = {
  received: "Получено",
  reviewing: "На проверке",
  forwarded: "Передано ответственным",
  resolved: "Решено",
  closed: "Закрыто",
};
const kindLabels: Record<string, string> = {
  quality: "Качество работ",
  schedule: "Сроки работ",
  safety: "Безопасность",
  access: "Доступность объекта",
  other: "Другое",
};
const eventLabels: Record<string, string> = {
  created: "Зарегистрировано",
  assigned: "Назначено ведомству",
  reassigned: "Передано другому представителю",
  status_changed: "Обновлён статус",
  agency_response: "Получен ответ ведомства",
};
const actionOptions = [
  "Осмотр проведён",
  "Выезд на место выполнен",
  "Работы переданы подрядчику",
  "Работы начаты",
  "Работы завершены",
  "Запрошены дополнительные сведения",
];

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await adminFetch(path, { ...init, headers, credentials: "same-origin" });
  const text = await response.text();
  let payload: Record<string, any> = {};
  try { payload = text ? JSON.parse(text) as Record<string, any> : {}; } catch { payload = {}; }
  if (!response.ok) {
    throw new Error(String(payload.message || payload.error || `Ошибка сервера ${response.status}`));
  }
  return payload as T;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function readableError(error: unknown): string {
  const message = error instanceof Error ? error.message : "Не удалось выполнить действие.";
  const messages: Record<string, string> = {
    forbidden: "Это обращение больше не назначено вашей учётной записи.",
    report_closed: "Обращение закрыто координатором. Попросите вернуть его в работу.",
    report_not_found: "Обращение больше недоступно. Обновите список.",
    invalid_attachment_type: "Поддерживаются документы PDF и изображения JPEG, PNG или WebP.",
    invalid_attachment_file: "Один из файлов не соответствует выбранному формату.",
    attachment_too_large: "Размер одного файла превышает 15 МБ.",
    attachments_too_large: "Общий размер файлов превышает 30 МБ.",
    too_many_attachments: "Можно приложить не больше шести файлов.",
  };
  return messages[message] || message;
}

function DepartmentWorkspace({ agencyName }: { agencyName: string }) {
  const [rows, setRows] = useState<Report[]>([]);
  const [districts, setDistricts] = useState<string[]>([]);
  const [summary, setSummary] = useState<Summary>({ total: 0, active: 0, awaiting_response: 0, resolved: 0, closed: 0 });
  const [pagination, setPagination] = useState<Pagination | null>(null);
  const [status, setStatus] = useState("");
  const [district, setDistrict] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const [reloadKey, setReloadKey] = useState(0);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [responses, setResponses] = useState<Record<number, string>>({});
  const [actions, setActions] = useState<Record<number, string[]>>({});
  const [actionNotes, setActionNotes] = useState<Record<number, string>>({});
  const [files, setFiles] = useState<Record<number, File[]>>({});
  const [busyId, setBusyId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => {
      setLoading(true);
      setError("");
      const params = new URLSearchParams({ page: String(page), page_size: "20" });
      if (status) params.set("status", status);
      if (district) params.set("district", district);
      if (query.trim()) params.set("q", query.trim());
      request<ReportPage>(`/api/department/reports?${params}`, { signal: controller.signal })
        .then((result) => {
          if (controller.signal.aborted) return;
          setRows(result.rows || []);
          setDistricts(result.districts || []);
          setSummary(result.summary || { total: 0, active: 0, awaiting_response: 0, resolved: 0, closed: 0 });
          setPagination(result.pagination || null);
        })
        .catch((reason) => { if (!controller.signal.aborted) setError(readableError(reason)); })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, query ? 220 : 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [district, page, query, reloadKey, status]);

  const visibleCount = useMemo(() => pagination?.total_items || 0, [pagination]);

  const toggleAction = (reportId: number, value: string) => {
    setActions((current) => {
      const selected = current[reportId] || [];
      return {
        ...current,
        [reportId]: selected.includes(value) ? selected.filter((item) => item !== value) : [...selected, value],
      };
    });
  };

  const sendResponse = async (event: FormEvent<HTMLFormElement>, report: Report) => {
    event.preventDefault();
    const responseText = (responses[report.id] || "").trim();
    const selectedFiles = files[report.id] || [];
    const totalBytes = selectedFiles.reduce((sum, file) => sum + file.size, 0);
    if (responseText.length < 10) {
      setError("Напишите ответ не короче 10 символов.");
      return;
    }
    if (selectedFiles.length > 6 || selectedFiles.some((file) => file.size > 15 * 1024 * 1024) || totalBytes > 30 * 1024 * 1024) {
      setError("Проверьте вложения: до шести файлов, 15 МБ на файл и 30 МБ суммарно.");
      return;
    }
    const actionValues = actions[report.id] || [];
    const note = (actionNotes[report.id] || "").trim();
    const form = new FormData();
    form.set("response", responseText);
    form.set("actions_taken", [...actionValues, ...(note ? [`Примечание: ${note}`] : [])].join("\n"));
    selectedFiles.forEach((file) => form.append("files", file));
    setBusyId(report.id);
    setError("");
    setNotice("");
    try {
      await request(`/api/department/reports/${report.id}/responses`, { method: "POST", body: form });
      setResponses((current) => ({ ...current, [report.id]: "" }));
      setActions((current) => ({ ...current, [report.id]: [] }));
      setActionNotes((current) => ({ ...current, [report.id]: "" }));
      setFiles((current) => ({ ...current, [report.id]: [] }));
      setNotice(`Ответ по сообщению #${report.id} передан координатору. Публичный статус изменит координатор.`);
      setReloadKey((key) => key + 1);
      window.dispatchEvent(new Event("eao-notifications-updated"));
    } catch (reason) {
      setError(readableError(reason));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="admin-content-grid department-workspace">
      <header className="admin-page-heading department-heading">
        <div><span className="admin-eyebrow"><Buildings size={14} /> Кабинет партнёра</span><h1>Обращения ведомства</h1><p>{agencyName}. Здесь находятся только сообщения, назначенные вашей учётной записи.</p></div>
        <div className="department-security-note"><span aria-hidden="true" /><span>Закрытый доступ<br /><small>Ответы видны координаторам</small></span></div>
      </header>

      {error && <div className="admin-alert is-error" role="alert">{error}</div>}
      {notice && <div className="admin-alert is-success" role="status"><Check size={15} />{notice}</div>}

      <section className="department-metrics" aria-label="Сводка обращений">
        <article><span>Всего назначено</span><strong>{summary.total}</strong><small>доступно вашей учётной записи</small></article>
        <article><span>В работе</span><strong>{summary.active}</strong><small>требуют обработки</small></article>
        <article><span>Ожидают первого ответа</span><strong>{summary.awaiting_response}</strong><small>ответ ещё не передан координатору</small></article>
        <article><span>Решено координатором</span><strong>{summary.resolved}</strong><small>только после отдельного решения</small></article>
      </section>

      <section className="department-panel">
        <div className="department-filter-row">
          <label className="department-search"><MagnifyingGlass size={16} /><input value={query} onChange={(event) => { setQuery(event.target.value); setPage(1); }} placeholder="Поиск по адресу или описанию" /></label>
          <label><span>Территория</span><select value={district} onChange={(event) => { setDistrict(event.target.value); setPage(1); }}><option value="">Все районы</option>{districts.map((value) => <option key={value}>{value}</option>)}</select></label>
          <label><span>Статус</span><select value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}><option value="">Все статусы</option>{Object.entries(statusLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
          <div className="department-result-count">{visibleCount} обращений</div>
        </div>

        {loading ? <BrandLoader label="Загружаем назначенные обращения"/> : rows.length === 0 ? (
          <div className="admin-empty department-empty"><Flag size={24} /><strong>{summary.total ? "По выбранным условиям ничего нет" : "Назначенных обращений пока нет"}</strong><span>{summary.total ? "Измените фильтр района или статуса." : "Когда координатор передаст сообщение, оно появится в этом кабинете."}</span></div>
        ) : (
          <div className="department-list">
            {rows.map((report) => {
              const expanded = expandedId === report.id;
              const reportFiles = files[report.id] || [];
              const selectedActions = actions[report.id] || [];
              const closed = ["resolved", "closed"].includes(report.status);
              return <article className="department-report" key={report.id}>
                <header className="department-report-heading">
                  <div className="department-report-main">
                    <span className="department-report-kind">{kindLabels[report.kind] || report.kind}</span>
                    <h2>{report.object_label || report.location || `Сообщение #${report.id}`}</h2>
                    <p><MapPin size={14} />{[report.district, report.object_locality, report.location].filter(Boolean).join(" · ") || "Территория уточняется"}</p>
                    <small>№ {report.id} · получено {formatDate(report.created_at)}{report.assigned_at ? ` · назначено ${formatDate(report.assigned_at)}` : ""}</small>
                  </div>
                  <span className={`department-status is-${report.status}`}>{statusLabels[report.status] || report.status}</span>
                </header>
                <div className="department-report-summary"><p>{report.body}</p><button type="button" aria-expanded={expanded} onClick={() => setExpandedId(expanded ? null : report.id)}>{expanded ? "Свернуть" : "Ответить и открыть историю"}<ArrowRight size={15} /></button></div>

                {expanded && <div className="department-detail">
                  <section className="department-history" aria-label={`История сообщения ${report.id}`}>
                    <div className="department-section-title"><ClockCounterClockwise size={17} /><h3>История обработки</h3></div>
                    {[...report.events].map((item) => <div className="department-history-event" key={`e-${item.id}`}><i /><div><strong>{eventLabels[item.event_type] || item.summary}</strong><small>{item.actor_label || "Сотрудник"} · {formatDate(item.created_at)}</small>{item.event_type !== "agency_response" && item.summary && <p>{item.summary}</p>}</div></div>)}
                    {report.responses.map((item) => <article className="department-prior-response" key={`r-${item.id}`}><span className="department-report-kind">Ответ ведомства · {item.agency_name || agencyName}</span><small>{item.author_username || "Представитель"} · {formatDate(item.created_at)}</small><p>{item.response}</p>{item.actions_taken && <div className="department-actions-readonly"><strong>Зафиксированные действия</strong><p>{item.actions_taken}</p></div>}{item.attachments.length > 0 && <div className="department-attachments">{item.attachments.map((attachment) => <a href={`/api/admin/control-report-attachments/${attachment.id}`} key={attachment.id}><FilePdf size={15} />{attachment.original_name}<small>{(attachment.file_size / 1024 / 1024).toFixed(1)} МБ</small></a>)}</div>}</article>)}
                    {report.events.length === 0 && report.responses.length === 0 && <p className="department-history-empty">История появится после первого действия.</p>}
                  </section>

                  {closed ? <div className="department-closed-note">Обращение закрыто координатором. Чтобы отправить дополнительные сведения, попросите вернуть его в работу.</div> : <form className="department-response-form" onSubmit={(event) => void sendResponse(event, report)}>
                    <div className="department-section-title"><Flag size={17} /><h3>Ответ координатору</h3></div>
                    <label><span>Ответ по обращению <b>*</b></span><textarea value={responses[report.id] || ""} onChange={(event) => setResponses((current) => ({ ...current, [report.id]: event.target.value }))} minLength={10} maxLength={5000} rows={5} required placeholder="Опишите проверку, принятое решение и ожидаемые сроки." /><small>{(responses[report.id] || "").length}/5000</small></label>
                    <fieldset className="department-action-list"><legend>Действия по обращению</legend>{actionOptions.map((value) => <label key={value}><input type="checkbox" checked={selectedActions.includes(value)} onChange={() => toggleAction(report.id, value)} /><span>{value}</span></label>)}</fieldset>
                    <label><span>Дополнение к перечню действий</span><textarea value={actionNotes[report.id] || ""} onChange={(event) => setActionNotes((current) => ({ ...current, [report.id]: event.target.value }))} maxLength={1800} rows={2} placeholder="Коротко укажите дополнительные действия или сроки" /></label>
                    <label className="department-file-picker"><span><Paperclip size={15} /> Документы и фотографии</span><input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.webp,application/pdf,image/jpeg,image/png,image/webp" onChange={(event) => setFiles((current) => ({ ...current, [report.id]: Array.from(event.target.files || []) }))} /><small>До шести файлов, 15 МБ на файл и 30 МБ суммарно. PDF и изображения.</small></label>
                    {reportFiles.length > 0 && <ul className="department-file-list">{reportFiles.map((file) => <li key={`${file.name}-${file.lastModified}`}><Paperclip size={14} /><span>{file.name}</span><small>{(file.size / 1024 / 1024).toFixed(1)} МБ</small></li>)}</ul>}
                    <div className="department-form-footer"><p>Отправка передаст ответ координатору. Она не меняет публичный статус автоматически.</p><button className="admin-primary-button" type="submit" disabled={busyId === report.id || (responses[report.id] || "").trim().length < 10}>{busyId === report.id ? <SpinnerGap className="spin" size={15} /> : <ArrowRight size={15} />}Передать ответ</button></div>
                  </form>}
                </div>}
              </article>;
            })}
          </div>
        )}
        {pagination && pagination.total_pages > 1 && <div className="admin-pagination department-pagination"><button className="admin-secondary-button" type="button" disabled={page <= 1 || loading} onClick={() => setPage((value) => Math.max(1, value - 1))}>Назад</button><span>{pagination.page} / {pagination.total_pages}</span><button className="admin-secondary-button" type="button" disabled={page >= pagination.total_pages || loading} onClick={() => setPage((value) => Math.min(pagination.total_pages, value + 1))}>Дальше</button></div>}
      </section>
    </div>
  );
}

export default DepartmentWorkspace;
