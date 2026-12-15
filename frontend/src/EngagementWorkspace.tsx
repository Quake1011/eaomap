import { EditorField } from "./EditorField";
import { BrandLoader } from "./BrandLoader";
import { adminFetch } from "./adminClient";
import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { ArrowRight, ArrowSquareOut, Check, ChatCircleText, ClockCounterClockwise, Flag, Lightbulb, Plus, SpinnerGap, ThumbsUp, Trash, Users } from "@phosphor-icons/react";
import ProjectResults from "./ProjectResults";
import "./engagement-admin.css";

type Tab = "reviews" | "reports" | "ideas" | "polls" | "results";
type Pagination = { page: number; page_size: number; total_items: number; total_pages: number };
type ReviewRow = { is_demo: number; can_publish: boolean; id: number; object_id: number; object_name: string; locality: string; district: string; rating: number; body: string; status: string; created_at: string; admin_response: string; object_verification_status: string };
type ReportAttachment = { id: number; original_name: string; content_type: string; file_size: number };
type ReportResponse = { id: number; response: string; actions_taken: string; agency_name: string; author_username: string; created_at: string; attachments: ReportAttachment[] };
type ReportEvent = { id: number; actor_label: string; event_type: string; from_status: string; to_status: string; summary: string; created_at: string };
type Representative = { id: number; username: string; agency_name: string };
type ReportRow = { id: number; object_id: number | null; object_label: string; kind: string; location: string; district: string; body: string; status: string; public_update: string; internal_note: string; created_at: string; updated_at: string; object_verification_status?: string | null; assigned_to: number | null; assigned_at: string; assigned_username: string | null; assigned_agency_name: string | null; events: ReportEvent[]; responses: ReportResponse[] };
type PollOption = { id: number; label: string; votes: number; object_id: number | null };
type Poll = { id: number; title: string; description: string; status: string; created_at: string; total_votes: number; options: PollOption[] };
type IdeaRow = { id: number; title: string; description: string; district: string; locality: string; place: string; status: "pending" | "open" | "rejected" | "closed" | "implemented"; created_at: string; total_votes: number };
type PollDraftOption = { key: number; label: string; object_id: number | null };
type PollProject = { db_id: number; name: string; category: string; district: string; locality: string; year: string | number | null };
type Summary = { reviews: { total: number; pending: number; approved: number; average: number }; reports: { total: number; pending: number; forwarded: number; resolved: number }; polls: { total: number; open: number; votes: number }; ideas: { total: number; pending: number; open: number; published: number; votes: number }; visitors: { total: number; active_30d: number; sessions_30d: number }; project_activities: { confirmed: Record<"publication" | "volunteer_training" | "partner_support", number>; pending: number; targets: Record<"publication" | "volunteer_training" | "partner_support", number> }; targets: { reviews: number; public_checks: number } };
type Page<T> = { rows: T[]; pagination: Pagination };

const reportKindLabels: Record<string, string> = {
  quality: "Качество работ",
  schedule: "Сроки работ",
  safety: "Безопасность",
  access: "Доступность объекта",
  other: "Другое",
};
const reportStatusLabels: Record<string, string> = {
  received: "Получено",
  reviewing: "На проверке",
  forwarded: "Передано ответственным",
  resolved: "Решено",
  closed: "Закрыто",
};

function isProjectResultsTab(value: Tab): boolean {
  return value === "results";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await adminFetch(path, { ...init, headers, credentials: "same-origin" });
  const body = await response.text();
  let result: Record<string, any> = {};
  try { result = body ? JSON.parse(body) as Record<string, any> : {}; } catch { result = {}; }
  if (!response.ok) {
    const error = new Error(String(result.message || result.error || `Ошибка сервера ${response.status}`)) as Error & { status?: number };
    error.status = response.status;
    throw error;
  }
  return result as T;
}

function formatDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function EngagementWorkspace() {
  const [tab, setTab] = useState<Tab>("reports");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [reviews, setReviews] = useState<ReviewRow[]>([]);
  const [reports, setReports] = useState<ReportRow[]>([]);
  const [representatives, setRepresentatives] = useState<Representative[]>([]);
  const [polls, setPolls] = useState<Poll[]>([]);
  const [ideas, setIdeas] = useState<IdeaRow[]>([]);
  const [pagination, setPagination] = useState<Pagination | null>(null);
  const [filter, setFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [page, setPage] = useState(1);
  const [reportEdits, setReportEdits] = useState<Record<number, Partial<ReportRow>>>({});
  const [reportAssignmentDrafts, setReportAssignmentDrafts] = useState<Record<number, string>>({});
  const [pollTitle, setPollTitle] = useState("");
  const [pollDescription, setPollDescription] = useState("");
  const [pollOptions, setPollOptions] = useState<PollDraftOption[]>([
    { key: 1, label: "", object_id: null },
    { key: 2, label: "", object_id: null },
  ]);
  const nextPollOptionKey = useRef(3);
  const [pollProjects, setPollProjects] = useState<PollProject[]>([]);
  const [pollProjectsLoading, setPollProjectsLoading] = useState(false);
  const [pollProjectsLoaded, setPollProjectsLoaded] = useState(false);
  const [pollProjectsError, setPollProjectsError] = useState("");
  const [pollStatus, setPollStatus] = useState("draft");

  const loadSummary = useCallback(async () => {
    try {
      const result = await request<{ summary: Summary }>("/api/admin/engagement/summary");
      setSummary(result.summary);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось загрузить сводку");
    }
  }, []);

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      if (tab === "reviews") {
        const params = new URLSearchParams({ status: filter, page: String(page), page_size: "30" });
        const result = await request<Page<ReviewRow>>(`/api/admin/engagement/reviews?${params}`);
        setReviews(result.rows || []);
        setPagination(result.pagination || null);
      } else if (tab === "reports") {
        const params = new URLSearchParams({ status: filter, page: String(page), page_size: "30" });
        const result = await request<Page<ReportRow> & { representatives: Representative[] }>(`/api/admin/engagement/reports?${params}`);
        setReports(result.rows || []);
        setRepresentatives(result.representatives || []);
        setReportAssignmentDrafts((current) => Object.fromEntries((result.rows || []).map((row) => [row.id, current[row.id] ?? String(row.assigned_to || "")] )));
        setPagination(result.pagination || null);
      } else if (tab === "ideas") {
        const params = new URLSearchParams({ status: filter, page: String(page), page_size: "30" });
        const result = await request<Page<IdeaRow>>(`/api/admin/engagement/ideas?${params}`);
        setIdeas(result.rows || []);
        setPagination(result.pagination || null);
      } else if (tab === "polls") {
        const result = await request<{ polls: Poll[] }>("/api/admin/engagement/polls");
        setPolls(result.polls || []);
        setPagination(null);
      } else {
        setPagination(null);
      }
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось загрузить раздел");
    } finally {
      setLoading(false);
    }
  }, [filter, page, tab]);

  useEffect(() => {
    if (tab !== "polls" || pollProjectsLoaded) return;
    const controller = new AbortController();
    setPollProjectsLoading(true);
    setPollProjectsError("");
    request<{ projects: PollProject[] }>("/api/admin/engagement/poll-projects", { signal: controller.signal })
      .then((result) => {
        if (controller.signal.aborted) return;
        setPollProjects((result.projects || []).slice().sort((a, b) => a.name.localeCompare(b.name, "ru")));
        setPollProjectsLoaded(true);
      })
      .catch((reason) => {
        if (!controller.signal.aborted) {
          setPollProjectsError(reason instanceof Error ? reason.message : "Не удалось загрузить подтверждённые объекты");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setPollProjectsLoading(false);
      });
    return () => controller.abort();
  }, [pollProjectsLoaded, tab]);

  useEffect(() => { void loadSummary(); }, [loadSummary]);
  useEffect(() => { void reload(); }, [reload]);

  const changeTab = (next: Tab) => {
    setTab(next);
    setFilter(next === "reviews" || next === "ideas" ? "pending" : "");
    setPage(1);
    setError("");
    setNotice("");
  };

  const moderateReview = async (review: ReviewRow, status: "approved" | "rejected") => {
    setBusyId(review.id); setError(""); setNotice("");
    try {
      await request(`/api/admin/engagement/reviews/${review.id}`, { method: "PATCH", body: JSON.stringify({ status, response: review.admin_response || "" }) });
      setNotice(status === "approved" ? "Отзыв опубликован." : "Отзыв отклонён.");
      await Promise.all([reload(), loadSummary()]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось сохранить решение"); }
    finally { setBusyId(null); }
  };

  const saveReport = async (report: ReportRow) => {
    const edit = reportEdits[report.id] || {};
    const status = String(edit.status || report.status);
    setBusyId(report.id); setError(""); setNotice("");
    try {
      await request(`/api/admin/engagement/reports/${report.id}`, { method: "PATCH", body: JSON.stringify({
        status,
        public_update: String(edit.public_update ?? report.public_update ?? ""),
        internal_note: String(edit.internal_note ?? report.internal_note ?? ""),
      }) });
      setNotice(`Статус сообщения #${report.id} обновлён.`);
      window.dispatchEvent(new Event("eao-notifications-updated"));
      setReportEdits((current) => { const next = { ...current }; delete next[report.id]; return next; });
      await Promise.all([reload(), loadSummary()]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось сохранить обращение"); }
    finally { setBusyId(null); }
  };

  const assignReport = async (report: ReportRow) => {
    const representativeId = Number(reportAssignmentDrafts[report.id] || report.assigned_to || 0);
    if (!representativeId) {
      setError("Выберите представителя ведомства.");
      return;
    }
    setBusyId(report.id); setError(""); setNotice("");
    try {
      await request(`/api/admin/engagement/reports/${report.id}/assignment`, {
        method: "POST", body: JSON.stringify({ representative_id: representativeId }),
      });
      setNotice(`Сообщение #${report.id} назначено представителю ведомства.`);
      window.dispatchEvent(new Event("eao-notifications-updated"));
      await reload();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось назначить обращение"); }
    finally { setBusyId(null); }
  };

  const updatePollOption = (key: number, update: Partial<PollDraftOption>) => {
    setPollOptions((current) => current.map((option) => option.key === key ? { ...option, ...update } : option));
  };

  const selectPollProject = (key: number, rawId: string) => {
    const project = pollProjects.find((item) => String(item.db_id) === rawId) || null;
    updatePollOption(key, project ? { object_id: project.db_id, label: project.name } : { object_id: null });
  };

  const addPollOption = () => {
    if (pollOptions.length >= 20) return;
    const key = nextPollOptionKey.current++;
    setPollOptions((current) => [...current, { key, label: "", object_id: null }]);
  };

  const removePollOption = (key: number) => {
    setPollOptions((current) => current.length > 2 ? current.filter((option) => option.key !== key) : current);
  };

  const readyPollOptions = pollOptions.map((option) => {
    const project = pollProjects.find((item) => item.db_id === option.object_id);
    return {
      label: (project?.name || option.label).trim(),
      object_id: project?.db_id ?? null,
    };
  }).filter((option) => option.label);
  const hasDuplicatePollOptions = new Set(readyPollOptions.map((option) => option.label.toLocaleLowerCase("ru"))).size !== readyPollOptions.length;

  const createPoll = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setError(""); setNotice(""); setBusyId(0);
    if (readyPollOptions.length < 2 || hasDuplicatePollOptions) {
      setError(hasDuplicatePollOptions ? "Варианты голосования должны отличаться." : "Добавьте не менее двух вариантов.");
      setBusyId(null);
      return;
    }
    try {
      await request("/api/admin/engagement/polls", { method: "POST", body: JSON.stringify({ title: pollTitle, description: pollDescription, options: readyPollOptions, status: pollStatus }) });
      setPollTitle(""); setPollDescription(""); setPollOptions([{ key: 1, label: "", object_id: null }, { key: 2, label: "", object_id: null }]); nextPollOptionKey.current = 3; setPollStatus("draft");
      setNotice("Голосование создано.");
      await Promise.all([reload(), loadSummary()]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось создать голосование"); }
    finally { setBusyId(null); }
  };

  const setPollState = async (poll: Poll, status: string) => {
    setBusyId(poll.id); setError(""); setNotice("");
    try {
      await request(`/api/admin/engagement/polls/${poll.id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      setNotice(status === "open" ? "Голосование открыто." : status === "closed" ? "Голосование закрыто." : "Голосование сохранено как черновик.");
      await Promise.all([reload(), loadSummary()]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось изменить голосование"); }
    finally { setBusyId(null); }
  };

  const moderateIdea = async (idea: IdeaRow, status: Exclude<IdeaRow["status"], "pending">) => {
    setBusyId(idea.id); setError(""); setNotice("");
    try {
      await request(`/api/admin/engagement/ideas/${idea.id}`, { method: "PATCH", body: JSON.stringify({ status }) });
      const messages: Record<string, string> = {
        open: "Идея опубликована, голосование открыто.",
        rejected: "Идея отклонена и не будет показана жителям.",
        closed: "Голосование по идее закрыто.",
        implemented: "Идея отмечена как реализованная.",
      };
      setNotice(messages[status] || "Статус идеи обновлён.");
      await Promise.all([reload(), loadSummary()]);
    } catch (reason) { setError(reason instanceof Error ? reason.message : "Не удалось обновить идею"); }
    finally { setBusyId(null); }
  };

  const statuses = tab === "reviews"
    ? [["pending", "На проверке"], ["approved", "Опубликованы"], ["rejected", "Отклонены"], ["", "Все"]]
    : tab === "ideas"
      ? [["pending", "На проверке"], ["open", "Голосование открыто"], ["closed", "Голосование закрыто"], ["implemented", "Реализованы"], ["rejected", "Отклонены"], ["", "Все идеи"]]
      : [["", "Все статусы"], ["received", "Получено"], ["reviewing", "На проверке"], ["forwarded", "Передано"], ["resolved", "Решено"], ["closed", "Закрыто"]];

  if (isProjectResultsTab(tab)) {
    return <ProjectResults summary={summary?.project_activities || null} onUpdated={() => { void loadSummary(); }} />;
  }

  return (
    <div className="engagement-workspace">
      <div className="admin-page-heading"><div><span className="admin-eyebrow">Обратная связь</span><h1>Участие жителей</h1><p>Проверяйте сообщения, публикуйте отзывы и управляйте голосованиями.</p></div></div>
      {summary && <section className="engagement-metrics" aria-label="Показатели вовлечения">
        <article><span><ChatCircleText size={17} /></span><small>Отзывы жителей</small><strong>{summary.reviews.total.toLocaleString("ru-RU")}</strong><em>{summary.reviews.pending} на проверке · ориентир {summary.targets.reviews.toLocaleString("ru-RU")}</em></article>
        <article><span><Flag size={17} /></span><small>Народный контроль</small><strong>{summary.reports.total.toLocaleString("ru-RU")}</strong><em>{summary.reports.pending} требуют обработки · ориентир {summary.targets.public_checks}</em></article>
        <article><span><ThumbsUp size={17} /></span><small>Голосования</small><strong>{summary.polls.votes.toLocaleString("ru-RU")}</strong><em>{summary.polls.open} открыто · {summary.polls.total} всего</em></article>
        <article><span><Lightbulb size={17} /></span><small>Идеи жителей</small><strong>{summary.ideas.votes.toLocaleString("ru-RU")}</strong><em>{summary.ideas.pending} на проверке · {summary.ideas.open} голосований</em></article>
        <article><span><Users size={17} /></span><small>Охват по согласию</small><strong>{summary.visitors.total.toLocaleString("ru-RU")}</strong><em>{summary.visitors.active_30d} браузеров за 30 дней · ориентировочная оценка</em></article>
      </section>}
      <section className="admin-card engagement-card">
        <div className="engagement-tabs" role="group" aria-label="Разделы участия">
          <button type="button" aria-pressed={tab === "reports"} className={tab === "reports" ? "is-active" : ""} onClick={() => changeTab("reports")}>Народный контроль{summary?.reports.pending ? <i>{summary.reports.pending}</i> : null}</button>
          <button type="button" aria-pressed={tab === "reviews"} className={tab === "reviews" ? "is-active" : ""} onClick={() => changeTab("reviews")}>Отзывы{summary?.reviews.pending ? <i>{summary.reviews.pending}</i> : null}</button>
          <button type="button" aria-pressed={tab === "ideas"} className={tab === "ideas" ? "is-active" : ""} onClick={() => changeTab("ideas")}>Идеи жителей{summary?.ideas.pending ? <i>{summary.ideas.pending}</i> : null}</button>
          <button type="button" aria-pressed={tab === "polls"} className={tab === "polls" ? "is-active" : ""} onClick={() => changeTab("polls")}>Голосования{summary?.polls.open ? <i>{summary.polls.open}</i> : null}</button>
          <button type="button" className="engagement-project-results-link" onClick={() => changeTab("results")}>Результаты проекта{summary?.project_activities.pending ? <i>{summary.project_activities.pending}</i> : null}</button>
        </div>
        {(error || notice) && <div className={`admin-alert ${error ? "is-error" : "is-success"}`} role={error ? "alert" : "status"}>{error || notice}</div>}

        {tab !== "polls" && <div className="engagement-filter-row"><label><span>Показать</span><select value={filter} onChange={(event) => { setFilter(event.target.value); setPage(1); }}>{statuses.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><span>{pagination?.total_items ?? 0} записей</span></div>}
        {loading ? <BrandLoader label="Загружаем данные"/> : null}

        {!loading && tab === "reports" && <div className="engagement-list">
          {reports.length === 0 ? <div className="admin-empty"><Flag size={22} /><strong>Сообщений пока нет</strong><span>Новые сообщения появятся здесь после отправки жителями.</span></div> : reports.map((report) => {
            const edit = reportEdits[report.id] || {};
            const status = String(edit.status || report.status);
            const updatedAtLabel = report.updated_at && report.updated_at !== report.created_at
              ? ` · Обновлено ${formatDate(report.updated_at)}`
              : "";
            return <article className="engagement-item" key={report.id}>
              <header><div><span className="engagement-item-kind">{reportKindLabels[report.kind] || report.kind}</span><h3>{report.object_label || report.location || `Сообщение #${report.id}`}</h3><small>{report.district ? `${report.district} · ` : ""}{formatDate(report.created_at)} · #{report.id}{updatedAtLabel}</small></div><span className={`engagement-status is-${status}`}>{reportStatusLabels[status] || status}</span></header>
              {report.object_id !== null && report.object_verification_status !== "verified" && <p className="engagement-eligibility-note">Карточка объекта не подтверждена. Это обращение сохранено, но не входит в публичные показатели.</p>}
              {report.location && report.object_label && <p className="engagement-location">{report.location}</p>}
              <p className="engagement-body">{report.body}</p>
              <div className="engagement-assignment-row">
                <label><span>Ответственный представитель</span><select value={reportAssignmentDrafts[report.id] ?? String(report.assigned_to || "")} onChange={(event) => setReportAssignmentDrafts((current) => ({ ...current, [report.id]: event.target.value }))}>
                  <option value="">Не назначен</option>{representatives.map((person) => <option key={person.id} value={person.id}>{person.agency_name} · {person.username}</option>)}
                </select></label>
                <button className="admin-primary-button" type="button" disabled={busyId === report.id || !representatives.length || !(reportAssignmentDrafts[report.id] || report.assigned_to)} onClick={() => void assignReport(report)}>{busyId === report.id ? <SpinnerGap className="spin" size={15} /> : <ArrowRight size={15} />}{report.assigned_to ? "Передать / изменить" : "Назначить ведомству"}</button>
                {report.assigned_username && <small>Сейчас у {report.assigned_agency_name || "ведомства"}: {report.assigned_username}</small>}
                {!representatives.length && <small>Сначала создайте учётную запись с ролью «Представитель ведомства».</small>}
              </div>
              {(report.events?.length || report.responses?.length) ? <details className="engagement-report-history"><summary>История и ответы · {(report.events?.length || 0) + (report.responses?.length || 0)}</summary><div>
                {report.events?.map((item) => <article key={`event-${item.id}`}><strong>{item.summary || item.event_type}</strong><small>{item.actor_label || "Сотрудник"} · {formatDate(item.created_at)}</small></article>)}
                {report.responses?.map((item) => <article key={`response-${item.id}`}><strong>Ответ · {item.agency_name || item.author_username || "Ведомство"}</strong><small>{item.author_username || "Представитель"} · {formatDate(item.created_at)}</small><p>{item.response}</p>{item.actions_taken && <p><b>Действия:</b> {item.actions_taken}</p>}{item.attachments?.map((attachment) => <a href={`/api/admin/control-report-attachments/${attachment.id}`} key={attachment.id}>{attachment.original_name} · {(attachment.file_size / 1024 / 1024).toFixed(1)} МБ</a>)}</article>)}
              </div></details> : null}
              <div className="engagement-edit-grid">
                <label><span>Статус</span><select value={String(edit.status || report.status)} onChange={(event) => setReportEdits((current) => ({ ...current, [report.id]: { ...current[report.id], status: event.target.value } }))}>{[["received", "Получено"], ["reviewing", "На проверке"], ["forwarded", "Передано ответственным"], ["resolved", "Решено"], ["closed", "Закрыто"]].map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
                <EditorField className="engagement-field" label="Обновление для жителя" hint="Ответ доступен по коду обращения. Укажите, что уже сделали и когда ждать следующий ответ.">
                  <textarea rows={2} value={String(edit.public_update ?? report.public_update ?? "")} onChange={(event) => setReportEdits((current) => ({ ...current, [report.id]: { ...current[report.id], public_update: event.target.value } }))} placeholder="Заявку передали в дорожную службу. Осмотр назначен на 15 июля." />
                </EditorField>
                <EditorField className="is-wide" label="Внутренняя заметка" hint="Для команды. Житель эту запись не увидит.">
                  <textarea rows={2} value={String(edit.internal_note ?? report.internal_note ?? "")} onChange={(event) => setReportEdits((current) => ({ ...current, [report.id]: { ...current[report.id], internal_note: event.target.value } }))} placeholder="Ответ от подрядчика ожидаем до 18 июля." />
                </EditorField>
              </div>
              <footer><button className="admin-primary-button" type="button" disabled={busyId === report.id} onClick={() => saveReport(report)}>{busyId === report.id ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />}Сохранить статус</button></footer>
            </article>;
          })}
        </div>}

        {!loading && tab === "reviews" && <div className="engagement-list">
          {reviews.length === 0 ? <div className="admin-empty"><ChatCircleText size={22} /><strong>Отзывов в этом разделе нет</strong><span>Новые оценки появятся после проверки.</span></div> : reviews.map((review) => <article className="engagement-item" key={review.id}>
            <header><div><span className="engagement-item-kind">Оценка {review.rating}/5</span><h3>{review.object_name}</h3><small>{review.locality}{review.district ? ` · ${review.district}` : ""} · {formatDate(review.created_at)}</small></div><span className={`engagement-status is-${review.status}`}>{review.status === "pending" ? "На проверке" : review.status === "approved" ? "Опубликован" : "Отклонён"}</span></header>
             {review.is_demo === 1 && <p className="engagement-eligibility-note">Демоотзыв. Видим только в деморежиме, в отчёт не входит.</p>}
             {!review.can_publish && <p className="engagement-eligibility-note">Для этой карточки публикация недоступна.</p>}
             <p className="engagement-body">{review.body}</p>
             {review.status === "pending" && <div className="engagement-actions"><button className="admin-primary-button" type="button" disabled={busyId === review.id || !review.can_publish} onClick={() => moderateReview(review, "approved")}>{busyId === review.id ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />}Опубликовать</button><button className="admin-danger-button" type="button" disabled={busyId === review.id} onClick={() => moderateReview(review, "rejected")}>Отклонить</button></div>}
          </article>)}
        </div>}

        {!loading && tab === "ideas" && <div className="engagement-list">
          {ideas.length === 0 ? <div className="admin-empty"><Lightbulb size={22} /><strong>Идей в этом разделе нет</strong><span>Новые предложения появятся здесь после отправки жителями.</span></div> : ideas.map((idea) => {
            const statusLabel: Record<IdeaRow["status"], string> = {
              pending: "На проверке", open: "Голосование открыто", rejected: "Отклонена", closed: "Голосование закрыто", implemented: "Реализована",
            };
            return <article className="engagement-item" key={idea.id}>
              <header><div><span className="engagement-item-kind">{idea.total_votes} голосов</span><h3>{idea.title}</h3><small>{[idea.locality, idea.district, formatDate(idea.created_at)].filter(Boolean).join(" · ")}</small></div><span className={`engagement-status is-${idea.status}`}>{statusLabel[idea.status]}</span></header>
              {idea.place && <p className="engagement-location">{idea.place}</p>}
              <p className="engagement-body">{idea.description}</p>
              {idea.status === "pending" && <div className="engagement-actions"><button className="admin-primary-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "open")}>{busyId === idea.id ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />}Одобрить и открыть голосование</button><button className="admin-danger-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "rejected")}>Отклонить</button></div>}
              {idea.status === "open" && <div className="engagement-actions"><button className="admin-secondary-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "closed")}><ClockCounterClockwise size={15} />Закрыть голосование</button><button className="admin-primary-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "implemented")}><Check size={15} />Отметить реализованной</button></div>}
              {idea.status === "closed" && <div className="engagement-actions"><button className="admin-secondary-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "open")}><ArrowRight size={15} />Открыть голосование снова</button><button className="admin-primary-button" type="button" disabled={busyId === idea.id} onClick={() => moderateIdea(idea, "implemented")}><Check size={15} />Отметить реализованной</button></div>}
            </article>;
          })}
        </div>}

        {!loading && tab === "polls" && <div className="engagement-polls-layout">
          <form className="admin-card engagement-create-poll" onSubmit={createPoll}>
            <div className="admin-card-heading"><div><h2>Новое голосование</h2><p>Добавьте проекты отдельными строками.</p></div><Plus size={18} /></div>
            <label><span>Вопрос</span><input value={pollTitle} onChange={(event) => setPollTitle(event.target.value)} minLength={6} maxLength={180} required placeholder="Что благоустроить в первую очередь?" /></label>
            <label><span>Пояснение</span><textarea rows={3} value={pollDescription} onChange={(event) => setPollDescription(event.target.value)} maxLength={1200} placeholder="Кратко опишите, как будут использованы результаты." /></label>
            <div className="engagement-poll-options">
              <div className="engagement-poll-options-heading"><strong>Варианты голосования</strong><span>Добавьте от 2 до 20</span></div>
              {pollOptions.map((option, index) => {
                const project = pollProjects.find((item) => item.db_id === option.object_id);
                return <div className="engagement-poll-option" key={option.key}>
                  <label><span>Вариант {index + 1} · объект карты</span><select value={option.object_id ?? ""} onChange={(event) => selectPollProject(option.key, event.target.value)} disabled={pollProjectsLoading}>
                    <option value="">Свой вариант</option>
                    {pollProjects.map((item) => <option key={item.db_id} value={item.db_id}>{item.name}{item.locality ? ` · ${item.locality}` : ""}</option>)}
                  </select></label>
                  {project ? <div className="engagement-linked-project"><div><strong>{project.name}</strong><small>{[project.locality, project.category, project.year].filter(Boolean).join(" · ")}</small></div><a href={`/?object=db-${project.db_id}`} target="_blank" rel="noreferrer" aria-label={`Открыть карточку ${project.name} на карте`}><ArrowSquareOut size={15} /></a></div> : <label><span>Название своего варианта</span><input value={option.label} onChange={(event) => updatePollOption(option.key, { label: event.target.value })} minLength={2} maxLength={180} required placeholder="Например, площадь у Дома культуры" /></label>}
                  {pollOptions.length > 2 && <button className="engagement-option-remove" type="button" onClick={() => removePollOption(option.key)} aria-label={`Удалить вариант ${index + 1}`}><Trash size={14} /> Убрать</button>}
                </div>;
              })}
              {pollProjectsLoading && <p className="engagement-poll-project-note" role="status">Загружаем подтверждённые проекты…</p>}
              {pollProjectsError && <p className="engagement-poll-project-note is-error" role="alert">Не удалось загрузить проекты с карты. Можно продолжить со своими вариантами.</p>}
              {!pollProjectsLoading && !pollProjectsError && pollProjects.length === 0 && <p className="engagement-poll-project-note">Подтверждённых карточек с координатами и фото пока нет. Демонстрационные записи не предлагаются; добавьте свои варианты или загрузите реестр.</p>}
              <button className="admin-secondary-button engagement-add-option" type="button" onClick={addPollOption} disabled={pollOptions.length >= 20}><Plus size={15} /> Добавить вариант</button>
              {hasDuplicatePollOptions && <small className="engagement-poll-duplicate-note" role="alert">Варианты должны отличаться друг от друга.</small>}
            </div>
            <EditorField className="engagement-field" label="Статус при создании" hint="Черновик видит только команда. «Открыть сразу» запустит голосование для жителей.">
              <select value={pollStatus} onChange={(event) => setPollStatus(event.target.value)}><option value="draft">Черновик</option><option value="open">Открыть сразу</option></select>
            </EditorField>
            <button className="admin-primary-button" type="submit" disabled={busyId !== null || readyPollOptions.length < 2 || hasDuplicatePollOptions}>{busyId === 0 ? <SpinnerGap className="spin" size={15} /> : <Plus size={15} />}Создать голосование</button>
          </form>
          <div className="engagement-list engagement-poll-list">
            {polls.length === 0 ? <div className="admin-empty"><ThumbsUp size={22} /><strong>Голосований пока нет</strong><span>Создайте опрос, чтобы жители выбрали приоритетный проект.</span></div> : polls.map((poll) => <article className="engagement-item" key={poll.id}>
              <header><div><span className="engagement-item-kind">{poll.total_votes} голосов</span><h3>{poll.title}</h3><small>Создано {formatDate(poll.created_at)}</small></div><span className={`engagement-status is-${poll.status}`}>{poll.status === "open" ? "Открыто" : poll.status === "closed" ? "Завершено" : "Черновик"}</span></header>
              {poll.description && <p className="engagement-body">{poll.description}</p>}
              <div className="engagement-poll-results">{poll.options.map((option) => { const percent = poll.total_votes ? Math.round(option.votes / poll.total_votes * 100) : 0; return <div key={option.id}><span>{option.label}</span><b>{option.votes} · {percent}%</b><i><em style={{ width: `${percent}%` }} /></i></div>; })}</div>
              <footer><button type="button" className={poll.status === "open" ? "admin-danger-button" : "admin-secondary-button"} disabled={busyId === poll.id} onClick={() => setPollState(poll, poll.status === "open" ? "closed" : "open")}>{busyId === poll.id ? <SpinnerGap className="spin" size={15} /> : poll.status === "open" ? <ClockCounterClockwise size={15} /> : <ArrowRight size={15} />}{poll.status === "open" ? "Завершить" : poll.status === "closed" ? "Открыть повторно" : "Открыть"}</button></footer>
            </article>)}
          </div>
        </div>}
        {!loading && pagination && pagination.total_pages > 1 && <div className="admin-pagination"><button className="admin-secondary-button" type="button" disabled={pagination.page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Назад</button><span>{pagination.page} / {pagination.total_pages}</span><button className="admin-secondary-button" type="button" disabled={pagination.page >= pagination.total_pages} onClick={() => setPage((value) => value + 1)}>Дальше</button></div>}
      </section>
    </div>
  );
}

export default EngagementWorkspace;
