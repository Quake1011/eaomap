import { ThemeSelect } from "./SiteTheme";
import { AtlasMark } from "./AtlasMark";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, ArrowUpRight } from "@phosphor-icons/react";
import { fetchPublicProjectResults } from "./api";
import type { AnnualProjectResult, PublicProjectResults } from "./api";
import VisitorConsent from "./VisitorConsent";
import "./public-results.css";

type ActivityKind = "publication" | "volunteer_training" | "partner_support";

const activityLabels: Record<ActivityKind, { label: string; unit: string }> = {
  publication: { label: "Публикации о проекте", unit: "публикаций" },
  volunteer_training: { label: "Обученные волонтёры", unit: "участников" },
  partner_support: { label: "Партнёры проекта", unit: "партнёров" },
};

function readAnnualYear(): number {
  const value = Number(new URLSearchParams(window.location.search).get("year"));
  return Number.isInteger(value) && value >= 2020 && value <= 2026 ? value : 2026;
}

function formatNumber(value: number): string {
  return new Intl.NumberFormat("ru-RU").format(value);
}

function ProgressLine({ label, value, target, unit }: { label: string; value: number; target: number; unit: string }) {
  const percent = target > 0 ? Math.min(100, Math.round((value / target) * 100)) : 0;
  return (
    <div className="public-progress-item">
      <div className="public-progress-copy"><span>{label}</span><strong>{formatNumber(value)} <small>из {formatNumber(target)} {unit}</small></strong></div>
      <div className="public-progress-track" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={target} aria-valuenow={Math.min(value, target)}>
        <span style={{ transform: `scaleX(${percent / 100})` }} />
      </div>
    </div>
  );
}

function PublicResults() {
  const [data, setData] = useState<PublicProjectResults | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [indicator, setIndicator] = useState(2);
  const [annualYear, setAnnualYear] = useState(readAnnualYear);

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError("");
    try {
      const result = await fetchPublicProjectResults(signal);
      if (!signal?.aborted) setData(result);
    } catch (reason) {
      if (signal?.aborted) return;
      setError(reason instanceof Error ? reason.message : "Не удалось загрузить показатели проекта.");
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);

  useEffect(() => {
    document.title = "Результаты · Карта проектов ЕАО";
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load]);

  const published = data?.participation.reviews.published ?? 0;
  const reviewsTarget = data?.participation.reviews.target ?? 1000;
  const reports = data?.participation.control_reports;
  const annualRows = data?.annual || [];
  const annual = annualRows.find((item) => item.year === annualYear) || annualRows[annualRows.length - 1];
  const hasAnnualRecords = annualRows.some((item) => (
    item.verified_objects > 0 || item.confirmed_inspections > 0 || item.reports_received > 0 || item.approved_reviews > 0
    || item.published_ideas > 0 || item.idea_votes > 0
    || Object.values(item.activities || {}).some((value) => value > 0)
  ));

  const chooseAnnualYear = (year: number) => {
    setAnnualYear(year);
    const url = new URL(window.location.href);
    url.searchParams.set("year", String(year));
    window.history.replaceState(null, "", url);
  };

  return (
    <main className="public-results-page">
      <header className="public-results-header">
        <a className="public-results-brand" href="/" aria-label="Вернуться к карте проектов ЕАО">
          <AtlasMark/>
          <strong>Карта проектов ЕАО</strong>
        </a>
        <ThemeSelect/>
        <a className="public-results-back" href="/"><ArrowLeft size={16} /> На карту</a>
      </header>

      <h1>Результаты проектов ЕАО</h1>

      {error && <div className="public-results-error" role="alert"><span>{error}</span><button type="button" onClick={() => void load()}>Повторить</button></div>}

      {loading && !data ? (
        <p role="status">Загружаем результаты…</p>
      ) : data ? (
        <>
          <section aria-labelledby="registry-title">
            <h2 id="registry-title">Проекты на карте</h2>
            {data.objects.verified_with_coordinates === 0 && <p>Пока нет проектов с подтверждённым источником и проверенными координатами.</p>}
            {data.objects.demo_records > 0 && <p>Демонстрационные записи ({formatNumber(data.objects.demo_records)}) в отчёт не входят.</p>}
            <details open={data.objects.verified_with_coordinates > 0}>
              <summary>Показатели реестра</summary>
              <ProgressLine label="С проверенными координатами" value={data.objects.verified_with_coordinates} target={data.objects.target} unit="объектов" />
              <ProgressLine label="С проверенными координатами и фото" value={data.objects.verified_with_photos} target={data.objects.target} unit="объектов" />
              <ProgressLine label="Населённые пункты" value={data.objects.localities_covered} target={data.objects.localities_target} unit="" />
              <ProgressLine label="Направления" value={data.objects.categories} target={data.objects.category_target} unit="" />
            </details>
          </section>

          {hasAnnualRecords && <section className="public-results-annual" aria-labelledby="annual-title">
            <div className="public-results-annual-heading">
              <h2 id="annual-title">Проекты и обращения по годам</h2>
              <label className="public-results-year-select">Отчётный год
                <select value={annual?.year ?? annualYear} onChange={(event) => chooseAnnualYear(Number(event.target.value))}>
                  {annualRows.map((item) => <option key={item.year} value={item.year}>{item.year}</option>)}
                </select>
              </label>
            </div>

            {annual && <>
              <div className="public-results-annual-metrics">
                <article><span>Подтверждённые объекты</span><strong>{formatNumber(annual.verified_objects)}</strong><small>{formatNumber(annual.completed_objects)} завершено · {annual.completion_rate.toLocaleString("ru-RU")} %</small></article>
                <article><span>Сообщения жителей</span><strong>{formatNumber(annual.reports_received)}</strong><small>{formatNumber(annual.reports_resolved)} решено · {annual.resolution_rate.toLocaleString("ru-RU")} %</small></article>
                <article><span>Оценки качества</span><strong>{annual.approved_reviews ? `${annual.average_rating.toLocaleString("ru-RU", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} / 5` : "—"}</strong><small>{formatNumber(annual.approved_reviews)} опубликовано за год</small></article>
                <article><span>Идеи жителей</span><strong>{formatNumber(annual.published_ideas)}</strong><small>{formatNumber(annual.idea_votes)} голосов поддержки</small></article>
              </div>

              {Object.entries(activityLabels).map(([key, item]) => {
                const value = annual.activities?.[key as ActivityKind] || 0;
                return value > 0 ? <p key={key}>{item.label} — {formatNumber(value)}</p> : null;
              })}

              <label className="annual-indicator">Сравнить по годам
                <select value={indicator} onChange={event => setIndicator(Number(event.target.value))}>
                  {["Объекты", "Завершено", "Сообщения · решено", "Проверки", "Средняя оценка", "Идеи · голоса", "События и публикации"].map((item, index) =>
                    <option key={item} value={index+2}>{item}</option>)}
                </select>
              </label>
              <div className="public-results-annual-table-wrap" data-indicator={indicator} role="region" aria-label="Годовая динамика показателей" tabIndex={0}>
                <table className="public-results-annual-table">
                  <thead><tr><th scope="col">Год</th><th scope="col">Объекты</th><th scope="col">Завершено</th><th scope="col">Сообщения · решено</th><th scope="col">Проверки</th><th scope="col">Средняя оценка</th><th scope="col">Идеи · голоса</th><th scope="col" title="Публикации, обученные волонтёры, партнёры">Публикации · обучение · партнёры</th></tr></thead>
                  <tbody>
                    {annualRows.map((row: AnnualProjectResult) => (
                      <tr key={row.year} className={row.year === annualYear ? "is-selected" : undefined}>
                        <th scope="row"><button type="button" onClick={() => chooseAnnualYear(row.year)} aria-pressed={row.year === annualYear}>{row.year}</button></th>
                        <td>{formatNumber(row.verified_objects)}</td>
                        <td>{row.verified_objects ? `${row.completion_rate.toLocaleString("ru-RU")} %` : "—"}</td>
                        <td>{row.reports_received ? `${formatNumber(row.reports_received)} · ${formatNumber(row.reports_resolved)}` : "—"}</td>
                        <td>{row.confirmed_inspections ? formatNumber(row.confirmed_inspections) : "—"}</td>
                        <td>{row.approved_reviews ? `${row.average_rating.toLocaleString("ru-RU", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} / 5 · ${formatNumber(row.approved_reviews)}` : "—"}</td>
                        <td>{row.published_ideas || row.idea_votes ? `${formatNumber(row.published_ideas)} · ${formatNumber(row.idea_votes)}` : "—"}</td>
                        <td aria-label={`${formatNumber(row.activities?.publication || 0)} публикаций, ${formatNumber(row.activities?.volunteer_training || 0)} обученных волонтёров, ${formatNumber(row.activities?.partner_support || 0)} партнёров`}>
                          {Object.values(row.activities || {}).some((value) => value > 0)
                            ? `${formatNumber(row.activities?.publication || 0)} · ${formatNumber(row.activities?.volunteer_training || 0)} · ${formatNumber(row.activities?.partner_support || 0)}`
                            : "—"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p>Проекты сгруппированы по году реализации, обращения и отзывы — по дате поступления. Тире означает, что подтверждённых данных нет.</p>
            </>}
          </section>}

          <section aria-labelledby="participation-title">
            <h2 id="participation-title">Участие жителей</h2>
            <details open={Boolean(published || reports?.received || data.participation.public_inspections.confirmed || data.participation.polls.open || data.participation.polls.votes || data.participation.ideas.published)}>
              <summary>Отзывы, обращения и голосования</summary>
              <ProgressLine label="Опубликованные отзывы" value={published} target={reviewsTarget} unit="" />
              {published > 0 && <p>Средняя оценка — {data.participation.reviews.average_rating.toLocaleString("ru-RU", { maximumFractionDigits: 1 })} из 5</p>}
              <ProgressLine label="Сообщения о проблемах" value={reports?.received ?? 0} target={reports?.target ?? 50} unit="" />
              {Boolean(reports?.received) && <p>На рассмотрении — {formatNumber(reports?.pending ?? 0)}, решено — {formatNumber(reports?.resolved ?? 0)}</p>}
              <ProgressLine label="Подтверждённые проверки" value={data.participation.public_inspections.confirmed} target={data.participation.public_inspections.target} unit="" />
              <p>Открытых опросов — {formatNumber(data.participation.polls.open)}, голосов — {formatNumber(data.participation.polls.votes)}</p>
              <p>Опубликовано идей — {formatNumber(data.participation.ideas.published)}, на голосовании — {formatNumber(data.participation.ideas.open)}, голосов — {formatNumber(data.participation.ideas.votes)}</p>
            </details>
            <details open={Object.values(data.confirmed_activities.counts).some(count => count > 0)}>
              <summary>События и публикации</summary>
              {Object.entries(activityLabels).map(([kind, item]) => (
                <ProgressLine key={kind} label={item.label} value={data.confirmed_activities.counts[kind] || 0} target={data.confirmed_activities.targets[kind] || 0} unit={item.unit} />
              ))}
            </details>
          </section>

          <section aria-labelledby="visits-title">
            <h2 id="visits-title">Посещаемость</h2>
            <ProgressLine label="Уникальные посетители" value={data.participation.unique_visitors_opt_in} target={data.participation.visitor_goal.target} unit="" />
            <p>Считаем только браузеры, в которых разрешён анонимный учёт.{" "}
              <a href={data.participation.visitor_goal.source_url} target="_blank" rel="noreferrer">Цель на 2026 год <ArrowUpRight size={14} /></a>
            </p>
          </section>
        </>
      ) : null}

      <VisitorConsent layout="inline" />
      <footer className="public-results-footer"><span>Карта проектов ЕАО</span><a href="/privacy">Информация о данных</a><a href="/">На карту</a></footer>
    </main>
  );
}

export default PublicResults;
