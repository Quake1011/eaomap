import { ThemeSelect } from "./SiteTheme";
import { AtlasMark } from "./AtlasMark";
import { ArrowLeft, ChartLineUp, MapPin } from "@phosphor-icons/react";

export default function NotFoundPage() {
  return (
    <div className="not-found-page">
      <header className="not-found-header">
        <a className="not-found-brand" href="/" aria-label="Карта проектов ЕАО — на главную">
          <AtlasMark/>
          <span><strong>ЕАО</strong><small>Карта проектов</small></span>
        </a>
        <ThemeSelect/>
      </header>

      <main className="not-found-content" aria-labelledby="not-found-title">
        <div className="not-found-code" aria-hidden="true">
          <MapPin size={28} weight="fill" />
          <strong>404</strong>
        </div>
        <div className="not-found-copy">
          <span className="not-found-eyebrow">Страница не найдена</span>
          <h1 id="not-found-title">Не удалось найти этот адрес</h1>
          <p>Проверьте ссылку или вернитесь к карте объектов развития Еврейской автономной области.</p>
          <nav className="not-found-actions" aria-label="Навигация по сайту">
            <a className="not-found-primary" href="/"><ArrowLeft size={17} />Открыть карту</a>
            <a className="not-found-secondary" href="/results">Результаты проекта<ChartLineUp size={17} /></a>
          </nav>
        </div>
      </main>

      <footer className="not-found-footer">
        <span>Карта проектов ЕАО</span>
        <a href="/privacy">Информация о данных</a>
      </footer>
    </div>
  );
}
