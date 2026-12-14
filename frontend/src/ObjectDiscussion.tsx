import { useState } from "react";
import { CaretDown, ChatCircleText, Star, ThumbsDown, ThumbsUp } from "@phosphor-icons/react";
import { sendFeedback, sendObjectReview, type MapObject, type ObjectFeedback, type ObjectReview } from "./api";

type Vote = NonNullable<ObjectFeedback["user_vote"]>;
const actions = [
  { vote: "like", label: "Нравится", icon: ThumbsUp, counter: "likes" },
  { vote: "dislike", label: "Не нравится", icon: ThumbsDown, counter: "dislikes" },
] as const;
const dateFormat = new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium" });

export default function ObjectDiscussion({ project }: { project: MapObject }) {
  const [feedback, setFeedback] = useState(project.feedback);
  const [voting, setVoting] = useState<Vote | null>(null);
  const [voteError, setVoteError] = useState("");
  const [open, setOpen] = useState(Boolean(project.reviews?.own_review));
  const [rating, setRating] = useState(0);
  const [body, setBody] = useState("");
  const [sending, setSending] = useState(false);
  const [sent, setSent] = useState<ObjectReview | null>(null);
  const [error, setError] = useState("");
  const reviews = project.reviews;
  const demo = project.verification_status === "demo" || project.coordinate_method === "demo";
  const canReview = demo || project.verification_status === "verified";
  const valid = rating > 0 && body.trim().length >= 10;
  const own = sent ?? reviews?.own_review;
  const status = sent ? "pending" : reviews?.own_status;
  const notice = status === "pending" ? "Ваш комментарий на проверке"
    : status === "approved" ? "Ваш комментарий опубликован"
    : status === "rejected" ? "Ваш комментарий отклонён" : "";

  async function react(vote: Vote) {
    if (!feedback?.can_vote || voting) return;
    setVoting(vote);
    setVoteError("");
    try {
      setFeedback(await sendFeedback(project.db_id, vote));
    } catch (reason) {
      setVoteError(reason instanceof Error && "status" in reason && reason.status === 429
        ? reason.message : "Не удалось получить ответ. Откройте карточку снова, чтобы проверить голос.");
    } finally {
      setVoting(null);
    }
  }

  async function submit() {
    if (!valid || sending || sent) return;
    setSending(true);
    setError("");
    try {
      await sendObjectReview(project.db_id, rating, body.trim());
      setSent({ rating, body: body.trim(), created_at: new Date().toISOString() });
      setBody("");
    } catch (reason) {
      setError(reason instanceof Error && !(reason instanceof TypeError)
        ? reason.message : "Не удалось отправить комментарий. Попробуйте ещё раз.");
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="object-discussion" aria-label="Мнение об объекте">
      {feedback && (
        <div className="reaction-row" role="group" aria-label="Как вы оцениваете проект?" aria-busy={Boolean(voting)}>
          {actions.map(({ vote, label, icon: Icon, counter }) => (
            <button type="button" key={vote} aria-pressed={feedback.user_vote === vote}
              disabled={!feedback.can_vote || Boolean(voting)} onClick={() => void react(vote)}>
              <Icon size={19} weight={feedback.user_vote === vote ? "fill" : "regular"} aria-hidden />
              {label} <strong>{feedback[counter]}</strong>
            </button>
          ))}
        </div>
      )}
      {voteError && <p role="alert">{voteError}</p>}
      {(feedback?.note || feedback?.user_vote) && <small role="status">{feedback.note || "Ваш голос учтён."}</small>}
      {canReview && reviews ? (
        <>
          <button type="button" className="discussion-toggle" aria-expanded={open} aria-controls="object-comments" onClick={() => setOpen(!open)}>
            <ChatCircleText size={19} aria-hidden />
            Комментарии{reviews.count || !notice ? ` · ${reviews.count}` : ""}
            {reviews.count > 0 && <span>★ {reviews.average.toLocaleString("ru-RU", { maximumFractionDigits: 1 })}</span>}
            <CaretDown size={16} aria-hidden />
          </button>
          {notice && <p role="status" className={`review-status ${status}`}>{notice}</p>}
          <div id="object-comments" hidden={!open}>
            {own && <article className="own-review">
              <strong>★ {own.rating} из 5</strong>
              <time dateTime={own.created_at}>{dateFormat.format(new Date(own.created_at))}</time>
              <p>{own.body}</p>
              {status === "pending" && <small>До одобрения этот текст виден только вам в этом браузере и модераторам.</small>}
            </article>}
            {demo && <small>Демообъект. Отзывы видны только в деморежиме и не входят в отчёт.</small>}
            {!sent && !reviews.has_submitted && (
                <form onSubmit={event => { event.preventDefault(); void submit(); }}>
                  {status === "rejected" && <small>Можно написать новый комментарий.</small>}
                  <fieldset disabled={sending}>
                    <legend>Оцените качество работ</legend>
                    <div className="rating-stars">
                      {[1, 2, 3, 4, 5].map(value => (
                        <button key={value} type="button" onClick={() => setRating(value)} aria-label={value + " из 5"} aria-pressed={value === rating}>
                          <Star size={26} weight={value <= rating ? "fill" : "regular"} aria-hidden />
                        </button>
                      ))}
                    </div>
                  </fieldset>
                  <textarea rows={3} minLength={10} maxLength={2000} required disabled={sending}
                    aria-label="Комментарий" aria-describedby="comment-help" value={body}
                    onChange={event => setBody(event.target.value)} placeholder="Что получилось хорошо, а что стоит исправить?" />
                  <small id="comment-help">От 10 до 2000 символов. Не указывайте личные данные. Публикация после проверки.</small>
                  {error && <p role="alert">{error}</p>}
                  <button className="post-comment" type="submit" disabled={!valid || sending}>
                    {sending ? "Отправляем…" : "Отправить комментарий"}
                  </button>
                </form>
              )}
            {reviews.count > reviews.reviews.length && <small>Последние {reviews.reviews.length} из {reviews.count}</small>}
            {reviews.reviews.filter(review => !review.is_own || !own).map((review, index) => (
              <article key={review.created_at + index}>
                <strong>★ {review.rating} из 5</strong>
                <time dateTime={review.created_at}>{dateFormat.format(new Date(review.created_at))}</time>
                <p>{review.body}</p>
              </article>
            ))}
          </div>
        </>
      ) : <small>Комментарии откроются после проверки источника проекта.</small>}
    </section>
  );
}
