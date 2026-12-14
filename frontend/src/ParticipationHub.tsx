import { useEffect, useState } from "react";
import type { FormEvent } from "react";
import { ArrowRight, Check, ClockCounterClockwise, CopySimple, Lightbulb, MapPin, SpinnerGap, ThumbsUp, X } from "@phosphor-icons/react";
import type { ControlReportStatus, MapObject, PublicIdea, PublicPoll } from "./api";
import { fetchPublicIdeas, fetchPublicPolls, lookupControlReport, submitControlReport, submitPublicIdea, voteForIdea, voteInPoll } from "./api";
import { handleTabKeyboardNavigation } from "./tabKeyboard";
import useDialogFocus from "./useDialogFocus";
import "./participation.css";

type ParticipationTab = "polls" | "idea" | "report" | "status";
type Props = { initialObject: MapObject | null; initialTab?: ParticipationTab; onClose: () => void };

const reportKinds = [
  ["quality", "Качество работ"],
  ["schedule", "Сроки работ"],
  ["safety", "Безопасность"],
  ["access", "Доступность объекта"],
  ["other", "Другое"],
];
const reportStatusLabels: Record<string, string> = {
  received: "Получено",
  reviewing: "На проверке",
  forwarded: "Передано ответственным",
  resolved: "Решено",
  closed: "Закрыто",
};

function readableError(error: unknown): string {
  const code = (error as Error & { code?: string })?.code;
  if (code === "object_not_verified") return "Карточка ещё не подтверждена. Укажите место вручную, чтобы отправить сообщение без привязки к ней.";
  if (code === "duplicate_report") return "Похожее сообщение уже отправлено. Проверьте статус по номеру обращения.";
  if (code === "rate_limited") return error instanceof Error && error.message !== code
    ? error.message : "Слишком много отправок. Попробуйте позже.";
  if (code === "idea_rate_limited") return "Лимит предложений достигнут. Попробуйте отправить идею позже.";
  if (code === "already_voted") return "Вы уже голосовали в этом опросе.";
  if (code === "report_not_found") return "Обращение с таким номером не найдено. Проверьте код и попробуйте снова.";
  if (code === "poll_closed") return "Голосование уже завершено.";
  if (code === "idea_closed") return "Голосование по этой идее завершено.";
  if (code === "invalid_idea" || code === "invalid_district") return "Проверьте поля предложения и выберите район из списка.";
  if (code === "idea_not_found") return "Идея больше недоступна. Обновите список.";
  return error instanceof Error ? error.message : "Не удалось выполнить действие.";
}

function formatReportDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function ParticipationHub({ initialObject, initialTab = "polls", onClose }: Props) {
  const canLinkInitialObject = initialObject?.verification_status === "verified";
  const dialogRef = useDialogFocus<HTMLElement>(true, onClose);
  const [tab, setTab] = useState<ParticipationTab>(initialTab);
  const [polls, setPolls] = useState<PublicPoll[]>([]);
  const [pollSelections, setPollSelections] = useState<Record<number, number>>({});
  const [pollsLoading, setPollsLoading] = useState(true);
  const [pollsError, setPollsError] = useState("");
  const [pollsReload, setPollsReload] = useState(0);
  const [busyPollId, setBusyPollId] = useState<number | null>(null);
  const [ideas, setIdeas] = useState<PublicIdea[]>([]);
  const [ideasLoading, setIdeasLoading] = useState(true);
  const [ideasError, setIdeasError] = useState("");
  const [ideasReload, setIdeasReload] = useState(0);
  const [ideasPage, setIdeasPage] = useState(1);
  const [ideasPagination, setIdeasPagination] = useState({ page: 1, page_size: 12, total_items: 0, total_pages: 1 });
  const [districts, setDistricts] = useState<string[]>([]);
  const [reportDistrict, setReportDistrict] = useState("");
  const [busyIdeaId, setBusyIdeaId] = useState<number | null>(null);
  const [ideaTitle, setIdeaTitle] = useState("");
  const [ideaDescription, setIdeaDescription] = useState("");
  const [ideaDistrict, setIdeaDistrict] = useState("");
  const [ideaLocality, setIdeaLocality] = useState("");
  const [ideaPlace, setIdeaPlace] = useState("");
  const [ideaSubmitting, setIdeaSubmitting] = useState(false);
  const [ideaSubmitted, setIdeaSubmitted] = useState(false);
  const [objectLinked, setObjectLinked] = useState(canLinkInitialObject);
  const [kind, setKind] = useState("quality");
  const [location, setLocation] = useState(initialObject?.approximate_address || initialObject?.locality || "");
  const [body, setBody] = useState("");
  const [reportBusy, setReportBusy] = useState(false);
  const [receiptCode, setReceiptCode] = useState("");
  const [receiptCopyMessage, setReceiptCopyMessage] = useState("");
  const [statusCode, setStatusCode] = useState("");
  const [reportStatus, setReportStatus] = useState<ControlReportStatus | null>(null);
  const [statusBusy, setStatusBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    document.body.classList.add("participation-open");
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.classList.remove("participation-open");
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [onClose]);

  useEffect(() => {
    setPollsLoading(true);
    setPollsError("");
    fetchPublicPolls()
      .then(setPolls)
      .catch((reason: unknown) => setPollsError(readableError(reason)))
      .finally(() => setPollsLoading(false));
  }, [pollsReload]);

  useEffect(() => {
    setIdeasLoading(true);
    setIdeasError("");
    fetchPublicIdeas(ideasPage)
      .then((result) => {
        setIdeas(result.ideas || []);
        setIdeasPagination(result.pagination);
        setDistricts(result.districts || []);
        setIdeaDistrict((current) => current || result.districts?.[0] || "");
        setReportDistrict((current) => current || result.districts?.[0] || "");
      })
      .catch((reason: unknown) => setIdeasError(readableError(reason)))
      .finally(() => setIdeasLoading(false));
  }, [ideasPage, ideasReload]);

  useEffect(() => {
    setObjectLinked(canLinkInitialObject);
    setLocation(initialObject?.approximate_address || initialObject?.locality || "");
  }, [initialObject, canLinkInitialObject]);

  const clearMessages = () => { setError(""); setNotice(""); };

  const sendReport = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearMessages();
    setReportBusy(true);
    try {
      const result = await submitControlReport({
        ...(objectLinked && canLinkInitialObject && initialObject ? { object_id: initialObject.db_id } : {}),
        kind,
        district: objectLinked && canLinkInitialObject ? "" : reportDistrict,
        location,
        body: body.trim(),
      });
      setReceiptCode(result.receipt_code);
      setReceiptCopyMessage("");
      setBody("");
      setReportStatus(null);
    } catch (reason) {
      setError(readableError(reason));
    } finally {
      setReportBusy(false);
    }
  };

  const copyReceiptCode = async () => {
    try {
      if (!navigator.clipboard?.writeText) throw new Error("clipboard_unavailable");
      await navigator.clipboard.writeText(receiptCode);
      setReceiptCopyMessage("Код скопирован.");
    } catch {
      setReceiptCopyMessage("Не удалось скопировать. Выделите код и скопируйте его вручную.");
    }
  };

  const checkReport = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearMessages();
    setStatusBusy(true);
    try {
      setReportStatus(await lookupControlReport(statusCode.trim()));
    } catch (reason) {
      setReportStatus(null);
      setError(readableError(reason));
    } finally {
      setStatusBusy(false);
    }
  };

  const submitVote = async (poll: PublicPoll) => {
    const optionId = pollSelections[poll.id];
    if (!optionId || busyPollId !== null) return;
    clearMessages();
    setBusyPollId(poll.id);
    try {
      const result = await voteInPoll(poll.id, optionId);
      setPolls((current) => current.map((item) => item.id === poll.id ? result.poll : item));
      setNotice("Голос учтён. Результаты обновлены.");
    } catch (reason) {
      setError(readableError(reason));
      if ((reason as Error & { code?: string })?.code === "already_voted") {
        fetchPublicPolls().then(setPolls).catch(() => undefined);
      }
    } finally {
      setBusyPollId(null);
    }
  };

  const submitIdea = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    clearMessages();
    setIdeaSubmitting(true);
    try {
      await submitPublicIdea({
        title: ideaTitle.trim(),
        description: ideaDescription.trim(),
        district: ideaDistrict,
        locality: ideaLocality.trim(),
        place: ideaPlace.trim(),
      });
      setIdeaTitle("");
      setIdeaDescription("");
      setIdeaLocality("");
      setIdeaPlace("");
      setIdeaSubmitted(true);
      setNotice("Идея отправлена модератору. После одобрения она появится в списке.");
    } catch (reason) {
      setError(readableError(reason));
    } finally {
      setIdeaSubmitting(false);
    }
  };

  const submitIdeaVote = async (idea: PublicIdea) => {
    if (idea.has_voted || busyIdeaId !== null) return;
    clearMessages();
    setBusyIdeaId(idea.id);
    try {
      const result = await voteForIdea(idea.id);
      setIdeas((current) => current.map((item) => item.id === idea.id ? result.idea : item));
      setNotice("Голос учтён. Счётчик обновлён.");
    } catch (reason) {
      setError(readableError(reason));
      if ((reason as Error & { code?: string })?.code === "already_voted") {
        fetchPublicIdeas(ideasPage).then((result) => setIdeas(result.ideas || [])).catch(() => undefined);
      }
    } finally {
      setBusyIdeaId(null);
    }
  };

  const tabs: Array<{ id: ParticipationTab; label: string }> = [
    { id: "polls", label: "Голосования" },
    { id: "idea", label: "Идеи жителей" },
    { id: "report", label: "Сообщить о проблеме" },
    { id: "status", label: "Статус обращения" },
  ];
  const reportStatusTimestamp = reportStatus?.public_updated_at || reportStatus?.created_at;
  const reportStatusTimestampLabel = reportStatus?.public_updated_at && reportStatus.public_updated_at !== reportStatus.created_at
    ? "Обновлено"
    : "Получено";

  return (
    <div className="participation-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} className="participation-dialog" role="dialog" aria-modal="true" aria-labelledby="participation-title" tabIndex={-1}>
        <header className="participation-header">
          <h2 id="participation-title">Участие жителей</h2>
          <button type="button" className="icon-button" onClick={onClose} aria-label="Закрыть"><X size={19} /></button>
        </header>
        <div className="participation-tabs" role="tablist" aria-label="Инструменты участия">
          {tabs.map((item) => <button key={item.id} id={`participation-tab-${item.id}`} type="button" role="tab" aria-controls={`participation-panel-${item.id}`} aria-selected={tab === item.id} tabIndex={tab === item.id ? 0 : -1} className={tab === item.id ? "is-active" : ""} onKeyDown={(event) => handleTabKeyboardNavigation(event, tabs, tab, (nextTab) => { setTab(nextTab); clearMessages(); })} onClick={() => { setTab(item.id); clearMessages(); }}>{item.label}</button>)}
        </div>
        {error && <p className="participation-alert is-error" role="alert">{error}</p>}
        {notice && <p className="participation-alert is-success" role="status"><Check size={16} />{notice}</p>}

        <div className="participation-content" id="participation-panel-polls" role="tabpanel" aria-labelledby="participation-tab-polls" tabIndex={0} hidden={tab !== "polls"}>
            {pollsLoading ? <div className="participation-empty"><SpinnerGap className="spin" size={21} /> Загружаем голосования</div> : pollsError ? (
              <div className="participation-empty is-error" role="alert">
                <strong>Не удалось загрузить голосования</strong>
                <span>{pollsError}</span>
                <button className="participation-secondary" type="button" onClick={() => setPollsReload(count => count + 1)}>Повторить</button>
              </div>
            ) : polls.length === 0 ? (
              <p className="participation-empty">Сейчас нет открытых голосований.</p>
            ) : polls.map((poll) => (
              <article className="participation-poll" key={poll.id}>
                <div className="participation-poll-heading"><span>ОПРОС</span><small>{poll.total_votes} {poll.total_votes === 1 ? "голос" : "голосов"}</small></div>
                <h3>{poll.title}</h3>
                {poll.description && <p>{poll.description}</p>}
                <div className="participation-options" role="radiogroup" aria-label={poll.title}>
                  {poll.options.map((option) => {
                    const percent = poll.total_votes ? Math.round(option.votes / poll.total_votes * 100) : 0;
                    return <div className="participation-poll-option" key={option.id}>
                      <label className={pollSelections[poll.id] === option.id ? "is-selected" : ""}>
                        <input type="radio" name={`poll-${poll.id}`} value={option.id} checked={pollSelections[poll.id] === option.id} disabled={poll.has_voted} onChange={() => setPollSelections((current) => ({ ...current, [poll.id]: option.id }))} />
                        <span className="participation-option-text">{option.label}</span>
                        {(poll.has_voted || poll.total_votes > 0) && <span className="participation-option-result"><i style={{ width: `${percent}%` }} /><b>{percent}%</b></span>}
                      </label>
                      {option.object_id !== null && <a className="participation-option-map-link" href={`/?object=db-${option.object_id}`} target="_blank" rel="noreferrer">Посмотреть объект на карте</a>}
                    </div>;
                  })}
                </div>
                <button className="participation-primary" type="button" disabled={poll.has_voted || !pollSelections[poll.id] || busyPollId !== null} onClick={() => submitVote(poll)}>
                  {busyPollId === poll.id ? <SpinnerGap className="spin" size={16} /> : poll.has_voted ? <Check size={16} /> : <ArrowRight size={16} />}
                  {poll.has_voted ? "Вы проголосовали" : "Проголосовать"}
                </button>
              </article>
            ))}
            {polls.length > 0 && <small className="participation-footnote">В каждом опросе можно проголосовать один раз. Голосования не имеют статуса официальных опросов органов власти.</small>}
        </div>

        <div className="participation-content" id="participation-panel-idea" role="tabpanel" aria-labelledby="participation-tab-idea" tabIndex={0} hidden={tab !== "idea"}>
          <p className="participation-intro">Предложите, что улучшить рядом с вами. После проверки опубликованные идеи смогут поддержать другие жители.</p>
          {ideaSubmitted && <div className="participation-idea-confirmation" role="status"><Check size={16} />Идея принята на проверку. Её текст станет публичным только после одобрения.</div>}
          <form className="participation-form participation-idea-form" onSubmit={submitIdea}>
            <label><span>Короткое название <b>*</b></span><input value={ideaTitle} onChange={(event) => setIdeaTitle(event.target.value)} minLength={5} maxLength={100} required placeholder="Например, освещение у остановки" /></label>
            <div className="participation-idea-fields">
              <label><span>Район <b>*</b></span><select value={ideaDistrict} onChange={(event) => setIdeaDistrict(event.target.value)} required><option value="" disabled>Выберите район</option>{districts.map((district) => <option key={district} value={district}>{district}</option>)}</select></label>
              <label><span>Населённый пункт <b>*</b></span><input value={ideaLocality} onChange={(event) => setIdeaLocality(event.target.value)} minLength={2} maxLength={100} required placeholder="Город или село" /></label>
            </div>
            <label><span>Место или ориентир</span><input value={ideaPlace} onChange={(event) => setIdeaPlace(event.target.value)} maxLength={220} placeholder="Улица, парк, площадка" /></label>
            <label><span>Что предлагаете и почему? <b>*</b></span><textarea value={ideaDescription} onChange={(event) => setIdeaDescription(event.target.value)} minLength={20} maxLength={1500} rows={4} required placeholder="Опишите идею и пользу для жителей." /><small>{ideaDescription.length}/1500 · минимум 20 символов</small></label>
            <div className="participation-privacy-note"><span>Не указывайте ФИО и контакты. Одобренный текст и место будут видны всем. Это голосование на платформе, а не официальное обращение или решение о финансировании.</span><a href="/privacy" target="_blank" rel="noreferrer">Как используются данные</a></div>
            <button type="submit" className="participation-primary" disabled={ideaSubmitting || !ideaDistrict || ideaTitle.trim().length < 5 || ideaDescription.trim().length < 20}>{ideaSubmitting ? <SpinnerGap className="spin" size={16} /> : <Lightbulb size={16} />}Отправить идею на проверку</button>
          </form>
          <div className="participation-idea-list" aria-label="Опубликованные идеи жителей">
            <div className="participation-idea-list-heading"><h3>Идеи на голосовании</h3><span>{ideasPagination.total_items} опубликовано</span></div>
            {ideasLoading ? <div className="participation-empty"><SpinnerGap className="spin" size={21} /> Загружаем идеи</div> : ideasError ? (
              <div className="participation-empty is-error"><strong>Не удалось загрузить идеи</strong><span>{ideasError}</span><button className="participation-secondary" type="button" onClick={() => setIdeasReload((count) => count + 1)}>Повторить</button></div>
            ) : ideas.length === 0 ? (
              <p className="participation-empty">Опубликованных идей пока нет.</p>
            ) : ideas.map((idea) => {
              const stateLabel = idea.status === "open" ? "Сбор голосов" : idea.status === "implemented" ? "Реализована" : "Голосование завершено";
              return <article className="participation-idea" key={idea.id}>
                <div className="participation-idea-meta"><span>{idea.district} · {idea.locality}{idea.place ? ` · ${idea.place}` : ""}</span><span className={`participation-idea-status is-${idea.status}`}>{stateLabel}</span></div>
                <h4>{idea.title}</h4>
                <p>{idea.description}</p>
                <div className="participation-idea-footer"><small>{formatReportDate(idea.created_at)}</small><button type="button" className={idea.has_voted ? "participation-secondary" : "participation-primary"} disabled={idea.status !== "open" || idea.has_voted || busyIdeaId !== null} onClick={() => void submitIdeaVote(idea)}>{busyIdeaId === idea.id ? <SpinnerGap className="spin" size={15} /> : idea.has_voted ? <Check size={15} /> : <ThumbsUp size={15} />}{idea.has_voted ? "Вы поддержали" : idea.status === "open" ? `Поддержать · ${idea.total_votes}` : `Голосов · ${idea.total_votes}`}</button></div>
              </article>;
            })}
            {ideasPagination.total_pages > 1 && <div className="participation-idea-pagination"><button className="participation-secondary" type="button" disabled={ideasPage <= 1 || ideasLoading} onClick={() => setIdeasPage((page) => Math.max(1, page - 1))}>Назад</button><span>{ideasPagination.page} / {ideasPagination.total_pages}</span><button className="participation-secondary" type="button" disabled={ideasPage >= ideasPagination.total_pages || ideasLoading} onClick={() => setIdeasPage((page) => Math.min(ideasPagination.total_pages, page + 1))}>Дальше</button></div>}
            <small className="participation-footnote">Один голос на браузер для каждой идеи. Итоги не являются официальным решением о благоустройстве.</small>
          </div>
        </div>

        <div className="participation-content" id="participation-panel-report" role="tabpanel" aria-labelledby="participation-tab-report" tabIndex={0} hidden={tab !== "report"}>
            {receiptCode ? (
              <div className="participation-receipt">
                <span className="participation-success-icon"><Check size={20} /></span>
                <h3>Сообщение принято</h3>
                <p>Сохраните код, чтобы проверить статус. Он не отправляется по SMS или почте.</p>
                <code>{receiptCode}</code>
                <div className="participation-receipt-actions">
                  <button type="button" className="participation-secondary" onClick={() => void copyReceiptCode()}><CopySimple size={15} /> Скопировать код</button>
                  <button type="button" className="participation-secondary" onClick={() => { setStatusCode(receiptCode); setReceiptCode(""); setReceiptCopyMessage(""); setTab("status"); clearMessages(); }}>Перейти к статусу обращения <ArrowRight size={15} /></button>
                </div>
                {receiptCopyMessage && <small className="participation-receipt-copy-status" role="status">{receiptCopyMessage}</small>}
              </div>
            ) : (
              <form className="participation-form" onSubmit={sendReport}>
                <p className="participation-intro">Опишите проблему на объекте. Сообщение увидят операторы мониторинга; личные данные в тексте не публикуются.</p>
                {canLinkInitialObject && initialObject && <label className="participation-check"><input type="checkbox" checked={objectLinked} onChange={(event) => setObjectLinked(event.target.checked)} /><span>Связать с объектом «{initialObject.name}»</span></label>}
                {initialObject && !canLinkInitialObject && <div className="participation-unverified-note">Эта карточка ещё не подтверждена. Сообщение будет отправлено по указанному месту без привязки к записи.</div>}
                {(!canLinkInitialObject || !objectLinked) && <>
                  <label><span>Район <b>*</b></span><select value={reportDistrict} onChange={(event) => setReportDistrict(event.target.value)} required><option value="">Выберите район</option>{districts.map((value) => <option key={value}>{value}</option>)}</select></label>
                  <label><span>Место или адрес <b>*</b></span><div className="participation-input-with-icon"><MapPin size={16} /><input value={location} onChange={(event) => setLocation(event.target.value)} minLength={4} maxLength={220} required placeholder="Населённый пункт, улица или ориентир" /></div></label>
                </>}
                <label><span>Тип сообщения</span><select value={kind} onChange={(event) => setKind(event.target.value)}>{reportKinds.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
                <label><span>Что произошло? <b>*</b></span><textarea value={body} onChange={(event) => setBody(event.target.value)} minLength={30} maxLength={2000} rows={5} required placeholder="Опишите, что именно вызывает вопрос, и когда вы это заметили." /><small>{body.length}/2000 · минимум 30 символов</small></label>
                <div className="participation-privacy-note">
                  <span>Не указывайте ФИО, телефон, документы и сведения о других людях. Файл к сообщению прикрепить нельзя.</span>
                  <a href="/privacy" target="_blank" rel="noreferrer">Как используются сообщения</a>
                </div>
                <button type="submit" className="participation-primary" disabled={reportBusy || body.trim().length < 30 || ((!objectLinked || !canLinkInitialObject) && (!reportDistrict || location.trim().length < 4))}>{reportBusy ? <SpinnerGap className="spin" size={16} /> : <ArrowRight size={16} />}Отправить сообщение</button>
              </form>
            )}
        </div>

        <div className="participation-content" id="participation-panel-status" role="tabpanel" aria-labelledby="participation-tab-status" tabIndex={0} hidden={tab !== "status"}>
            <form className="participation-form" onSubmit={checkReport}>
              <p className="participation-intro">Введите код, который появился после отправки сообщения. Содержимое обращений доступно только оператору.</p>
              <label><span>Код обращения</span><input value={statusCode} onChange={(event) => setStatusCode(event.target.value.toUpperCase())} minLength={12} maxLength={60} required placeholder="EAO-…" /></label>
              <button className="participation-primary" type="submit" disabled={statusBusy || statusCode.trim().length < 12}>{statusBusy ? <SpinnerGap className="spin" size={16} /> : <ClockCounterClockwise size={16} />}Проверить статус</button>
            </form>
            {reportStatus && <article className="participation-status-card"><div><span>Обращение #{reportStatus.id}</span><strong>{reportStatus.status ? reportStatusLabels[reportStatus.status] || reportStatus.status : "Получено"}</strong></div>{reportStatusTimestamp && <small><time dateTime={reportStatusTimestamp}>{reportStatusTimestampLabel}: {formatReportDate(reportStatusTimestamp)}</time></small>}<p>{reportStatus.public_update || "Статус обновится после проверки сообщения оператором."}</p>{reportStatus.object_label && <small>{reportStatus.object_label}</small>}{reportStatus.location && <small>{reportStatus.location}</small>}</article>}
        </div>
      </section>
    </div>
  );
}

export default ParticipationHub;
