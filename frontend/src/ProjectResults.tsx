import { BrandLoader } from "./BrandLoader";
import { adminFetch } from "./adminClient";
import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ArrowSquareOut, Check, Plus, SpinnerGap, X } from "@phosphor-icons/react";

type ActivityKind = "publication" | "volunteer_training" | "partner_support";
type ActivityState = "pending" | "confirmed" | "rejected";
type Activity = {
  id: number;
  kind: ActivityKind;
  title: string;
  activity_date: string;
  quantity: number;
  evidence_url: string;
  notes: string;
  status: ActivityState;
  created_at: string;
  created_by_name: string;
};
type ActivitySummary = {
  confirmed: Record<ActivityKind, number>;
  pending: number;
  targets: Record<ActivityKind, number>;
};
type Pagination = { page: number; page_size: number; total_items: number; total_pages: number };
type Props = { summary: ActivitySummary | null; onUpdated: () => void };

const kindLabels: Record<ActivityKind, string> = {
  publication: "Публикация о проекте",
  volunteer_training: "Обучение волонтёров",
  partner_support: "Партнёрская поддержка",
};

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body) headers.set("Content-Type", "application/json");
  const response = await adminFetch(path, { ...init, headers, credentials: "same-origin" });
  const body = await response.text();
  let result: Record<string, unknown> = {};
  try { result = body ? JSON.parse(body) as Record<string, unknown> : {}; } catch { result = {}; }
  if (!response.ok) {
    const error = String(result.error || `Ошибка сервера ${response.status}`);
    const messages: Record<string, string> = {
      duplicate_project_partner: "Такая организация уже есть в журнале.",
      invalid_activity_date: "Укажите дату в формате ГГГГ-ММ-ДД.",
      invalid_project_activity: "Проверьте название, количество и ссылку на подтверждение.",
      activity_missing_or_already_reviewed: "Эта запись уже обработана или удалена. Обновите список.",
      unauthorized: "Войдите в административную панель заново.",
    };
    throw new Error(messages[error] || error);
  }
  return result as T;
}

function todayLocal(): string {
  const today = new Date();
  const month = String(today.getMonth() + 1).padStart(2, "0");
  const day = String(today.getDate()).padStart(2, "0");
  return `${today.getFullYear()}-${month}-${day}`;
}

function formatDate(value: string): string {
  const date = new Date(`${value}T00:00:00`);
  return Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium" }).format(date);
}

function ProjectResults({ summary, onUpdated }: Props) {
  const [kind, setKind] = useState<ActivityKind>("publication");
  const [filterKind, setFilterKind] = useState("");
  const [filterStatus, setFilterStatus] = useState("pending");
  const [title, setTitle] = useState("");
  const [activityDate, setActivityDate] = useState(todayLocal);
  const [quantity, setQuantity] = useState("1");
  const [evidenceUrl, setEvidenceUrl] = useState("");
  const [notes, setNotes] = useState("");
  const [activities, setActivities] = useState<Activity[]>([]);
  const [pagination, setPagination] = useState<Pagination | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const reload = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ page: String(page), page_size: "20" });
      if (filterKind) params.set("kind", filterKind);
      if (filterStatus) params.set("status", filterStatus);
      const result = await request<{ rows: Activity[]; pagination: Pagination }>(`/api/admin/project-activities?${params}`);
      setActivities(result.rows || []);
      setPagination(result.pagination || null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось загрузить журнал результатов.");
    } finally {
      setLoading(false);
    }
  }, [filterKind, filterStatus, page]);

  useEffect(() => { void reload(); }, [reload]);

  const changeFilter = (setter: (value: string) => void, value: string) => {
    setter(value);
    setPage(1);
  };

  const createActivity = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setNotice("");
    setBusyId(0);
    setLoading(true);
    try {
      await request("/api/admin/project-activities", {
        method: "POST",
        body: JSON.stringify({
          kind,
          title,
          activity_date: activityDate,
          quantity: kind === "partner_support" ? 1 : Number(quantity),
          evidence_url: evidenceUrl,
          notes,
        }),
      });
      setTitle("");
      setQuantity("1");
      setEvidenceUrl("");
      setNotes("");
      setNotice("Запись добавлена и ожидает подтверждения.");
      setFilterStatus("pending");
      setFilterKind("");
      setPage(1);
      onUpdated();
      const refreshed = await request<{ rows: Activity[]; pagination: Pagination }>("/api/admin/project-activities?status=pending&page=1&page_size=20");
      setActivities(refreshed.rows || []);
      setPagination(refreshed.pagination || null);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось добавить запись.");
    } finally {
      setLoading(false);
      setBusyId(null);
    }
  };

  const reviewActivity = async (activity: Activity, status: "confirmed" | "rejected") => {
    setError("");
    setNotice("");
    setBusyId(activity.id);
    try {
      await request(`/api/admin/project-activities/${activity.id}`, {
        method: "PATCH",
        body: JSON.stringify({ status }),
      });
      setNotice(status === "confirmed" ? "Результат подтверждён и учтён." : "Запись отклонена и не войдёт в итог.");
      onUpdated();
      await reload();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось обработать запись.");
    } finally {
      setBusyId(null);
    }
  };

  const current = summary?.confirmed || { publication: 0, volunteer_training: 0, partner_support: 0 };
  const targets = summary?.targets || { publication: 100, volunteer_training: 20, partner_support: 3 };

  return (
    <div className="engagement-workspace">
      <div className="admin-page-heading">
        <div>
          <span className="admin-eyebrow">Результаты проекта</span>
          <h1>Публикации, обучение и партнёры</h1>
          <p>Добавляйте результаты с подтверждающими ссылками. В показатели попадают только подтверждённые записи.</p>
        </div>
      </div>

      <section className="engagement-polls-layout project-results-layout">
        <div className="project-results-side">
          <section className="admin-card engagement-create-poll">
            <div className="admin-card-heading"><div><h2>Плановые ориентиры</h2><p>Сверено с количественными результатами в исходном брифе</p></div></div>
            <div className="engagement-poll-results">
              {(["publication", "volunteer_training", "partner_support"] as ActivityKind[]).map((item) => {
                const count = Number(current[item] || 0);
                const target = Number(targets[item] || 0);
                const percent = target ? Math.min(100, Math.round(count / target * 100)) : 0;
                const label = item === "publication" ? "Публикации" : item === "volunteer_training" ? "Обученные волонтёры" : "Партнёры";
                return <div key={item}><span>{label}</span><b>{count.toLocaleString("ru-RU")} / {target.toLocaleString("ru-RU")}</b><i><em style={{ width: `${percent}%` }} /></i></div>;
              })}
            </div>
            <p className="project-results-note">Для посетителей целевой показатель пока не задан: в исходном документе указаны 1&nbsp;000, 10&nbsp;000 и 20&nbsp;000 пользователей.</p>
            <p className="project-results-note">Записи об обучении учитывают только новых участников конкретного занятия. Не добавляйте одного человека повторно.</p>
          </section>

          <form className="admin-card engagement-create-poll" onSubmit={createActivity}>
            <div className="admin-card-heading"><div><h2>Добавить результат</h2><p>Новая запись попадёт в очередь подтверждения</p></div><Plus size={18} /></div>
            <label><span>Тип результата</span><select value={kind} onChange={(event) => setKind(event.target.value as ActivityKind)}>
              <option value="publication">Публикация в СМИ или соцсетях</option>
              <option value="volunteer_training">Обучение волонтёров</option>
              <option value="partner_support">Партнёрская поддержка</option>
            </select></label>
            <label><span>{kind === "partner_support" ? "Организация-партнёр" : kind === "publication" ? "Заголовок публикации" : "Название занятия"}</span>
              <input value={title} onChange={(event) => setTitle(event.target.value)} minLength={3} maxLength={180} required placeholder={kind === "partner_support" ? "Название организации" : kind === "publication" ? "О чём вышел материал" : "Тема обучения или мониторинга"} />
            </label>
            <label><span>Дата</span><input type="date" max={todayLocal()} value={activityDate} onChange={(event) => setActivityDate(event.target.value)} required /></label>
            {kind !== "partner_support" && <label><span>{kind === "publication" ? "Количество публикаций" : "Новых участников обучения"}</span>
              <input type="number" min={1} max={10000} value={quantity} onChange={(event) => setQuantity(event.target.value)} required />
            </label>}
            <label><span>Ссылка на подтверждение</span><input type="url" value={evidenceUrl} onChange={(event) => setEvidenceUrl(event.target.value)} required maxLength={1000} placeholder="https://…" /></label>
            <label><span>Комментарий</span><textarea rows={3} value={notes} onChange={(event) => setNotes(event.target.value)} maxLength={1200} placeholder="Контекст или детали учёта" /></label>
            <button className="admin-primary-button" type="submit" disabled={busyId === 0}>{busyId === 0 ? <SpinnerGap className="spin" size={15} /> : <Plus size={15} />}Добавить в очередь</button>
          </form>
        </div>

        <section className="admin-card engagement-create-poll project-results-queue">
          <div className="admin-card-heading"><div><h2>Очередь результатов</h2><p>{pagination?.total_items ?? 0} записей · ожидают подтверждения: {summary?.pending ?? 0}</p></div></div>
          <div className="engagement-edit-grid">
            <label><span>Тип</span><select value={filterKind} onChange={(event) => changeFilter(setFilterKind, event.target.value)}>
              <option value="">Все типы</option>
              {Object.entries(kindLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            <label><span>Статус</span><select value={filterStatus} onChange={(event) => changeFilter(setFilterStatus, event.target.value)}>
              <option value="pending">Ожидают проверки</option><option value="confirmed">Подтверждены</option><option value="rejected">Отклонены</option><option value="">Все статусы</option>
            </select></label>
          </div>
          {error && <div className="admin-alert is-error" role="alert">{error}</div>}
          {notice && <div className="admin-alert is-success" role="status">{notice}</div>}
          {loading ? <BrandLoader label="Загружаем результаты"/> : activities.length === 0 ? (
            <div className="admin-empty"><Check size={22} /><strong>Записей пока нет</strong><span>Добавьте публикацию, обучение или подтверждение поддержки партнёра.</span></div>
          ) : (
            <div className="engagement-list project-results-list">
              {activities.map((activity) => <article className="engagement-item" key={activity.id}>
                <header><div><span className="engagement-item-kind">{kindLabels[activity.kind]}{activity.kind !== "partner_support" ? ` · ${activity.quantity}` : ""}</span><h3>{activity.title}</h3><small>{formatDate(activity.activity_date)}{activity.created_by_name ? ` · ${activity.created_by_name}` : ""}</small></div><span className={`engagement-status is-${activity.status}`}>{activity.status === "pending" ? "На проверке" : activity.status === "confirmed" ? "Подтверждено" : "Отклонено"}</span></header>
                {activity.notes && <p className="engagement-body">{activity.notes}</p>}
                <a className="project-results-evidence" href={activity.evidence_url} target="_blank" rel="noreferrer">Открыть подтверждение <ArrowSquareOut size={14} /></a>
                {activity.status === "pending" && <footer className="engagement-actions"><button className="admin-primary-button" type="button" disabled={busyId === activity.id} onClick={() => reviewActivity(activity, "confirmed")}>{busyId === activity.id ? <SpinnerGap className="spin" size={15} /> : <Check size={15} />}Подтвердить</button><button className="admin-danger-button" type="button" disabled={busyId === activity.id} onClick={() => reviewActivity(activity, "rejected")}><X size={15} />Отклонить</button></footer>}
              </article>)}
            </div>
          )}
          {pagination && pagination.total_pages > 1 && <div className="admin-pagination"><button className="admin-secondary-button" type="button" disabled={pagination.page <= 1} onClick={() => setPage((value) => Math.max(1, value - 1))}>Назад</button><span>{pagination.page} / {pagination.total_pages}</span><button className="admin-secondary-button" type="button" disabled={pagination.page >= pagination.total_pages} onClick={() => setPage((value) => value + 1)}>Дальше</button></div>}
        </section>
      </section>
    </div>
  );
}

export default ProjectResults;
