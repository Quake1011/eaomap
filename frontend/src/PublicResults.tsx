import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  ArrowUpRight,
  Buildings,
  ChartLineUp,
  ChatCircleDots,
  CheckCircle,
  ClipboardText,
  Flag,
  HandHeart,
  Lightbulb,
  Megaphone,
  UsersThree,
} from "@phosphor-icons/react";
import { fetchPublicProjectResults } from "./api";
import type { AnnualProjectResult, PublicProjectResults } from "./api";
import VisitorConsent from "./VisitorConsent";
import "./public-results.css";

type ActivityKind = "publication" | "volunteer_training" | "partner_support";

const activityLabels: Record<ActivityKind, { label: string; unit: string; icon: typeof Megaphone }> = {
  publication: { label: "Публикации о проекте", unit: "публикаций", icon: Megaphone },
  volunteer_training: { label: "Обученные волонтёры", unit: "участников", icon: UsersThree },
  partner_support: { label: "Партнёры проекта", unit: "партнёров", icon: HandHeart },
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
    document.title = "Результаты проекта · Карта развития ЕАО";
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
    item.verified_objects > 0 || item.reports_received > 0 || item.approved_reviews > 0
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
        <a className="public-results-brand" href="/" aria-label="Вернуться к карте развития ЕАО">
          <span><Buildings size={20} weight="fill" /></span>
          <strong>ЕАО <small>Карта развития</small></strong>
        </a>
        <a className="public-results-back" href="/"><ArrowLeft size={16} /> На карту</a>
      </header>
      <VisitorConsent layout="inline" />

      <section className="public-results-hero">
        <div className="public-results-hero-copy">
          <span className="public-results-eyebrow"><ChartLineUp size={15} /> Открытые показатели</span>
          <h1>Результаты, которые можно проверить</h1>
          <p>Показываем состояние реестра, обратной связи и подтверждённых активностей проекта. Счётчики обновляются по данным системы.</p>
        </div>
        <a className="public-results-cta" href="/">Изучить объекты на карте <ArrowUpRight size={16} /></a>
      </section>

      {error && <div className="public-results-error" role="alert"><span>{error}</span><button type="button" onClick={() => void load()}>Повторить</button></div>}

      {loading && !data ? (
        <section className="public-results-skeleton" aria-label="Загружаем показатели"><span /><span /><span /><span /></section>
      ) : data ? (
        <>
          <section className="public-results-registry" aria-labelledby="registry-title">
            <div className="public-results-registry-main">
              <div className="public-results-section-label"><ClipboardText size={17} /> Реестр объектов</div>
              <div className="public-results-registry-value"><strong>{formatNumber(data.objects.verified_with_photos)}</strong><span>источник подтверждён, координаты проверены, фотография добавлена</span></div>
              <ProgressLine label="Объекты с фото на карте" value={data.objects.verified_with_photos} target={data.objects.target} unit="объектов" />
            </div>
            <div className="public-results-registry-side">
              <div><strong>{formatNumber(data.objects.categories)}</strong><span>из {formatNumber(data.objects.category_target)} категорий</span></div>
              <div className="public-results-localities">
                <ProgressLine label="Проверенная геопривязка" value={data.objects.verified_with_coordinates} target={data.objects.target} unit="объектов" />
              </div>
              <div className="public-results-localities">
                <ProgressLine label="Охват территории" value={data.objects.localities_covered} target={data.objects.localities_target} unit="населённых пунктов" />
              </div>
              <div className="public-results-data-note">
                <CheckCircle size={18} />
                  <p>В цель входят только записи с подтверждённым источником, точными координатами и фотографией. Приблизительные точки и демо-материалы не учитываются.</p>
              </div>
              {data.objects.demo_records > 0 && <small className="public-results-demo-note">Демонстрационные записи: {formatNumber(data.objects.demo_records)}. Они не входят в показатель.</small>}
            </div>
          </section>

          <section className="public-results-annual" aria-labelledby="annual-title">
            <div className="public-results-annual-heading">
              <div className="public-results-section-heading">
                <div><span>Ежегодный обзор</span><h2 id="annual-title">Прозрачность развития</h2></div>
                <span className="public-results-source-label">2020–2026 · данные с подтверждёнными источниками</span>
              </div>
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

              <div className="public-results-annual-activity">
                <div className="public-results-annual-activity-heading">
                  <strong>Работа вокруг проекта</strong>
                  <span>Подтверждённые записи за {annual.year} год</span>
                </div>
                <div className="public-results-annual-activity-grid">
                  {(Object.entries(activityLabels) as Array<[ActivityKind, typeof activityLabels[ActivityKind]]>).map(([kind, item]) => {
                    const Icon = item.icon;
                    const value = annual.activities?.[kind] || 0;
                    return (
                      <article className="public-results-annual-activity-card" key={kind}>
                        <span className="public-results-annual-activity-icon"><Icon size={17} /></span>
                        <div><strong>{value > 0 ? formatNumber(value) : "—"}</strong><span>{item.label}</span>{value > 0 && <small>{item.unit}</small>}</div>
                      </article>
                    );
                  })}
                </div>
              </div>

              {!hasAnnualRecords && <p className="public-results-annual-empty">За 2020–2026 годы пока нет внесённых подтверждённых показателей. Демонстрационные записи в отчёт не включены.</p>}

              <div className="public-results-annual-table-wrap" role="region" aria-label="Годовая динамика показателей" tabIndex={0}>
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
              <p className="public-results-annual-note">Объекты сгруппированы по году реализации; завершённость отражает их текущий статус. Сообщения, отзывы, идеи и голоса сгруппированы по дате поступления. В колонке «Проверки» учитываются только отчёты, подтверждённые координатором; для активности показаны публикации, обученные волонтёры и уникальные партнёры. Тире означает отсутствие подтверждённых записей. Идеи публикуются после модерации и не являются официальным решением о благоустройстве.</p>
            </>}
          </section>

          <section className="public-results-section" aria-labelledby="participation-title">
            <div className="public-results-section-heading"><div><span>Обратная связь</span><h2 id="participation-title">Участие жителей</h2></div><a href="/">Открыть карту <ArrowUpRight size={14} /></a></div>
            <div className="public-results-feedback-grid">
              <article className="public-results-metric">
                <div className="public-results-metric-icon"><ChatCircleDots size={19} /></div>
                <span>Опубликованные отзывы</span>
                <strong>{formatNumber(published)} <small>из {formatNumber(reviewsTarget)}</small></strong>
                <ProgressLine label="Отзывы жителей" value={published} target={reviewsTarget} unit="отзывов" />
                {published > 0 && <small className="public-results-rating">Средняя оценка {data.participation.reviews.average_rating.toLocaleString("ru-RU", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} из 5</small>}
              </article>
              <article className="public-results-metric">
                <div className="public-results-metric-icon"><ClipboardText size={19} /></div>
                <span>Сообщения общественного контроля</span>
                <strong>{formatNumber(reports?.received ?? 0)} <small>из {formatNumber(reports?.target ?? 50)}</small></strong>
                <ProgressLine label="Сообщения о проблемах" value={reports?.received ?? 0} target={reports?.target ?? 50} unit="сообщений" />
                <small className="public-results-status-line">На рассмотрении {formatNumber(reports?.pending ?? 0)} · решено {formatNumber(reports?.resolved ?? 0)}</small>
              </article>
              <article className="public-results-metric">
                <div className="public-results-metric-icon"><Flag size={19} /></div>
                <span>Подтверждённые общественные проверки</span>
                <strong>{formatNumber(data.participation.public_inspections.confirmed)} <small>из {formatNumber(data.participation.public_inspections.target)}</small></strong>
                <ProgressLine label="Завершённые проверки" value={data.participation.public_inspections.confirmed} target={data.participation.public_inspections.target} unit="проверок" />
                <small className="public-results-status-line">В показатель входят только отчёты, принятые координатором.</small>
              </article>
              <article className="public-results-metric">
                <div className="public-results-metric-icon"><UsersThree size={19} /></div>
                <span>Голосования</span>
                <strong>{formatNumber(data.participation.polls.votes)} <small>голосов</small></strong>
                <small className="public-results-status-line">Открыто опросов: {formatNumber(data.participation.polls.open)}</small>
              </article>
              <article className="public-results-metric">
                <div className="public-results-metric-icon"><Lightbulb size={19} /></div>
                <span>Идеи для благоустройства</span>
                <strong>{formatNumber(data.participation.ideas.published)} <small>опубликовано</small></strong>
                <small className="public-results-status-line">Открыто голосований: {formatNumber(data.participation.ideas.open)} · голосов: {formatNumber(data.participation.ideas.votes)}</small>
              </article>
            </div>
          </section>

          <section className="public-results-section" aria-labelledby="project-activities-title">
            <div className="public-results-section-heading"><div><span>Подтверждённые события</span><h2 id="project-activities-title">Работа вокруг проекта</h2></div><span className="public-results-source-label">Учитываются записи с подтверждением</span></div>
            <div className="public-results-activity-grid">
              {(Object.entries(activityLabels) as Array<[ActivityKind, typeof activityLabels[ActivityKind]]>).map(([kind, item]) => {
                const Icon = item.icon;
                const value = data.confirmed_activities.counts[kind] || 0;
                const target = data.confirmed_activities.targets[kind] || 0;
                return (
                  <article className="public-results-activity" key={kind}>
                    <span className="public-results-activity-icon"><Icon size={19} /></span>
                    <div><strong>{formatNumber(value)}</strong><span>{item.label}</span></div>
                    <ProgressLine label={item.label} value={value} target={target} unit={item.unit} />
                  </article>
                );
              })}
            </div>
          </section>

          <section className="public-results-audience" aria-label="Посещения платформы">
            <div>
              <span>Охват платформы</span>
              <h2>{formatNumber(data.participation.unique_visitors_opt_in)} уникальных посетителей</h2>
              <div
                className="public-results-audience-progress"
                role="progressbar"
                aria-label="Добровольно учтённые посетители относительно цели проекта"
                aria-valuemin={0}
                aria-valuemax={data.participation.visitor_goal.target}
                aria-valuenow={Math.min(data.participation.unique_visitors_opt_in, data.participation.visitor_goal.target)}
              >
                <span style={{ transform: `scaleX(${Math.min(100, Math.round(data.participation.unique_visitors_opt_in * 100 / Math.max(1, data.participation.visitor_goal.target))) / 100})` }} />
              </div>
              <p>
                Цель — {formatNumber(data.participation.visitor_goal.target)} к 31 декабря 2026 года. Учтены только браузеры с согласием на анонимный подсчёт. Значение цели взято из раздела «Цель» опубликованной заявки-победителя; в описании заявки встречаются другие ориентиры.
                {" "}<a href={data.participation.visitor_goal.source_url} target="_blank" rel="noreferrer">Источник цели <ArrowUpRight size={13} /></a>
              </p>
            </div>
            <a href="/privacy">Как учитываются данные <ArrowUpRight size={15} /></a>
          </section>
        </>
      ) : null}

      <footer className="public-results-footer"><span>Карта развития ЕАО</span><a href="/privacy">Информация о данных</a><a href="/">Открыть интерактивную карту</a></footer>
    </main>
  );
}

export default PublicResults;
