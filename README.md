# EAO Map

DB-first веб-проект для карты развития ЕАО: публичная карта, объектные карточки, голосование жителей, админ-панель, аудит действий и мониторинг.

## Документация

- [Руководство администратора](docs/admin-guide.md)

## Архитектура

- `app/web.py` — Flask-приложение, публичные и admin роуты, API, пересборка карты.
- `app/database.py` — SQLite, сиды, аудит, голосование, агрегаты мониторинга.
- `generate_eao_svg.py` — генератор `eao_snapshot.svg` только с картой и картографическими слоями.
- `app/templates/public/` — HTML-шаблоны публичного интерфейса.
- `app/static/site/` — CSS/JS публичного интерфейса.
- `app/templates/admin/` — HTML-шаблоны админ-панели и мониторинга.
- `app/static/admin/` — стили админки.
- `app/templates/svg/document.svg.tpl` и `app/static/svg/styles.css` — map-only SVG шаблон и стили.

## Что хранится в БД

- `admins` — администраторы.
- `objects` — объекты карты, карточки, фото, координаты, счетчики лайков/дизлайков.
- `object_feedback_votes` — голоса по объектам с ограничением один голос на объект с одного IP hash.
- `admin_audit_log` — аудит входов, CRUD, пересборок карты, публичных голосов.
- `app_state` — служебное состояние сидов.

## Запуск

```bash
python -m pip install -r requirements.txt
python server.py
```

После старта:

- публичная карта: `http://127.0.0.1:8000/`
- админ-панель: `http://127.0.0.1:8000/admin`

## Демо-данные

При первом запуске БД инициализируется автоматически и наполняется тестовым датасетом:

- `540` объектов
- несколько администраторов
- голоса лайк/дизлайк
- история аудита

Повторная перезаливка доступна из `/admin/monitoring` кнопкой `Перезалить демо-данные`.

## Учётные записи по умолчанию

- `admin / admin12345`
- `editor / editor12345`
- `monitor / monitor12345`

Можно переопределить через переменные окружения:

- `EAO_ADMIN_USERNAME`
- `EAO_ADMIN_PASSWORD`
- `EAO_EDITOR_PASSWORD`
- `EAO_MONITOR_PASSWORD`
- `EAO_ADMIN_SECRET`

## Карта и данные

- В итоговом `eao_snapshot.svg` остаются только карта и картографические overlay-слои.
- Объектные данные, карточки, фильтры, легенда, модалки и голосование не сериализуются в SVG.
- Публичный интерфейс получает данные через API:
  - `GET /api/public/objects`
  - `GET /api/public/objects/<id>`
  - `GET /api/objects/<id>/feedback`
  - `POST /api/objects/<id>/feedback`

## Отдельная пересборка карты

```bash
python generate_eao_svg.py
```

Или программно:

```bash
python - <<'PY'
from app.web import regenerate_map_snapshot
regenerate_map_snapshot()
PY
```
