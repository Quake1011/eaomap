import { ThemeSelect } from "./SiteTheme";
import { ArrowLeft, Cookie, Flag, Lightbulb, ThumbsUp, Users } from "@phosphor-icons/react";
import VisitorConsent from "./VisitorConsent";

function PrivacyInfo() {
  const resetVisitorChoice = () => {
    try { window.localStorage.removeItem("eao-map-visitor-count-v1"); } catch { /* The next map visit still offers the choice. */ }
    window.location.reload();
  };

  return (
    <main className="privacy-info-page h-dvh overflow-y-auto bg-canvas px-4 py-8 text-ink sm:py-12">
      <div className="mx-auto grid max-w-3xl gap-6">
        <header className="grid gap-4">
          <div className="site-tools"><a className="inline-flex w-fit items-center gap-2 text-sm font-semibold text-brand hover:underline" href="/">
            <ArrowLeft size={16} /> К карте
          </a><ThemeSelect/></div>
          <div className="grid gap-3">
            <span className="text-xs font-semibold uppercase tracking-wide text-brand">Карта проектов ЕАО</span>
            <h1 className="text-3xl font-semibold leading-tight tracking-tight sm:text-4xl">Как используются данные</h1>
            <p className="max-w-2xl text-base leading-relaxed text-slate-600">
              Здесь описано, что происходит с оценками, голосами и сообщениями, которые жители отправляют через платформу.
            </p>
          </div>
        </header>

        <VisitorConsent layout="inline" />

        <section className="grid gap-4 rounded-xl border border-slate-200 bg-white p-5 shadow-panel sm:p-6">
          <article className="grid gap-2 border-b border-slate-200 pb-4 sm:flex sm:gap-4">
            <Cookie className="mt-1 shrink-0 text-brand" size={20} />
            <div className="grid min-w-0 gap-2">
              <h2 className="text-lg font-semibold">Подсчёт посетителей</h2>
              <p className="text-sm leading-relaxed text-slate-600">Необязательная статистика включается только после вашего согласия. Для неё используется случайный идентификатор браузера; на сервер передаётся его хеш. IP-адрес и user-agent не используются в этой статистике. Отказ не ограничивает работу карты.</p>
            </div>
          </article>

          <article className="grid gap-2 border-b border-slate-200 pb-4 sm:flex sm:gap-4">
            <ThumbsUp className="mt-1 shrink-0 text-brand" size={20} />
            <div className="grid min-w-0 gap-2">
              <h2 className="text-lg font-semibold">Оценки, отзывы и голосования</h2>
              <p className="text-sm leading-relaxed text-slate-600">Случайный идентификатор браузера помогает ограничивать повторные отправки. Для предотвращения злоупотреблений система также использует хеш IP-адреса. Имя, телефон и электронная почта в этих формах не запрашиваются. Отзывы публикуются после проверки модератором; результаты опросов показываются в агрегированном виде.</p>
            </div>
          </article>

          <article className="grid gap-2 border-b border-slate-200 pb-4 sm:flex sm:gap-4">
            <Lightbulb className="mt-1 shrink-0 text-brand" size={20} />
            <div className="grid min-w-0 gap-2">
              <h2 className="text-lg font-semibold">Идеи для благоустройства</h2>
              <p className="text-sm leading-relaxed text-slate-600">ФИО, телефон и почту форма не запрашивает. До проверки текст видят модераторы; после одобрения публичными становятся название, описание и указанное место. Не включайте в предложение персональные данные.</p>
              <p className="text-sm leading-relaxed text-slate-600">Случайный идентификатор браузера и хеш IP-адреса помогают ограничивать повторные голоса и злоупотребления. Голосование проходит внутри платформы: идея не отправляется в ЦУР или органы власти и не является официальным обращением, обещанием финансирования либо подтверждением реализации.</p>
            </div>
          </article>

          <article className="grid gap-2 border-b border-slate-200 pb-4 sm:flex sm:gap-4">
            <Flag className="mt-1 shrink-0 text-brand" size={20} />
            <div className="grid min-w-0 gap-2">
              <h2 className="text-lg font-semibold">Сообщения «Народного контроля»</h2>
              <p className="text-sm leading-relaxed text-slate-600">Оператор платформы видит текст, место и связанный объект, если он указан. Код проверки показывается один раз, а в базе хранится только его хеш. Публичная страница статуса доступна по этому коду и не показывает текст сообщения.</p>
              <p className="text-sm leading-relaxed text-slate-600">Сейчас сообщения не передаются автоматически в органы власти или систему ЦУР ЕАО. Оператор обрабатывает их внутри платформы; интеграция с региональной системой обозначена в исходном брифе как дальнейший этап.</p>
            </div>
          </article>

          <article className="grid gap-2 sm:flex sm:gap-4">
            <Users className="mt-1 shrink-0 text-brand" size={20} />
            <div className="grid min-w-0 gap-2">
              <h2 className="text-lg font-semibold">Публичное содержание</h2>
              <p className="text-sm leading-relaxed text-slate-600">Не добавляйте в сообщения чужие персональные данные. Одобренный отзыв станет виден в карточке объекта. Публичное обновление по сообщению показывается только тому, кто вводит код проверки.</p>
            </div>
          </article>
        </section>

        <div className="flex flex-wrap items-center gap-3">
          <button className="inline-flex min-h-10 items-center justify-center rounded-lg bg-brand px-4 text-sm font-semibold text-white hover:bg-brand-dark" type="button" onClick={resetVisitorChoice}>Изменить настройки учёта посещений</button>
          <a className="inline-flex min-h-10 items-center gap-2 rounded-lg px-3 text-sm font-semibold text-brand hover:underline" href="/">Вернуться к карте <ArrowLeft size={15} /></a>
        </div>

        <p className="max-w-2xl text-xs leading-relaxed text-slate-500">Демонстрационные записи помечены на карте и исключены из отчёта.</p>
      </div>
    </main>
  );
}

export default PrivacyInfo;
