# EAO Map

Сервисная карта развития ЕАО с публичным интерфейсом, объектными карточками, голосованием жителей и административной панелью.

## Архитектура

Проект разнесен на 3 отдельных сервиса:

- `frontend` — публичный интерфейс карты и статические клиентские ассеты.
- `backend` — API, админка, прокси тайлов/asset-ресурсов и сборка картографического snapshot.
- `db-service` — отдельный локальный HTTP-сервис доступа к БД.

Связи между сервисами:

- `frontend -> backend` по HTTP на localhost.
- `backend -> db-service` по HTTP на localhost.
- `db-service -> SQLite` как к локальному хранилищу данных.

## Структура

- `app/frontend_service.py` — отдельный frontend-сервис.
- `app/backend_service.py` — запуск backend-сервиса.
- `app/web.py` — Flask backend: admin, API, tile/npm proxy, карта.
- `app/db_service.py` — внутренний DB API поверх `app/database.py`.
- `app/data_access.py` — клиент backend к `db-service`.
- `app/database.py` — реальная логика работы с БД и доменные операции.
- `app/templates/public/` — HTML публичного интерфейса.
- `app/templates/admin/` — HTML админки.
- `app/static/site/` — CSS/JS публичной карты.
- `app/static/admin/` — CSS/JS админки.
- `server.py` — локальный оркестратор, который поднимает 3 отдельных процесса.
- `docker-compose.yml` — контейнерный запуск тех же 3 сервисов.
- `config/application.toml` — единый конфигурационный файл проекта.

## Конфигурация

Основной конфиг:

- `config/application.toml`

В нем собраны:

- режим `dev`
- пути к данным
- включение/отключение сервисов
- host/port/public URL для `frontend`, `backend`, `db-service`
- внутренний токен сервис-сервис
- секрет админки и дефолтные учетные записи
- категории, статусы и районы
- настройки `npm proxy`
- настройки `OSM tile proxy`
- настройки `OSM geosearch`

Структура секций:

- `[runtime]`
- `[security]`
- `[paths]`
- `[services.frontend]`
- `[services.backend]`
- `[services.db]`
- `[features]`
- `[domain]`
- `[proxies.npm]`
- `[proxies.osm_tiles]`
- `[osm.search]`

Env-переменные по-прежнему работают как override поверх TOML. Это удобно для Docker и CI, но базовая настройка теперь лежит в одном файле.

## Локальный запуск

Установка зависимостей:

```bash
python -m pip install -r requirements.txt
```

Запуск всего стека:

```bash
python server.py
```

После старта:

- frontend: `http://127.0.0.1:8000/`
- backend: `http://127.0.0.1:8001/`
- db-service: `http://127.0.0.1:8002/health`

## Раздельный запуск сервисов

Если нужно запускать вручную по отдельности:

```bash
python -m app.db_service
python -m app.backend_service
python -m app.frontend_service
```

Ключевые переменные окружения:

- `FRONTEND_PORT` — порт frontend, по умолчанию `8000`
- `BACKEND_PORT` — порт backend, по умолчанию `8001`
- `DB_PORT` — порт db-service, по умолчанию `8002`
- `EAO_BACKEND_PUBLIC_URL` — URL backend, который frontend отдаст в клиентский конфиг
- `EAO_FRONTEND_PUBLIC_URL` — внешний URL frontend, который backend использует в ссылках и CORS
- `EAO_DB_SERVICE_URL` — URL db-service для backend
- `EAO_INTERNAL_TOKEN` — внутренний токен между backend и db-service
- `EAO_CONFIG_FILE` — путь к альтернативному TOML-конфигу

## Docker Compose

```bash
docker compose up --build
```

Порты по умолчанию:

- `8000` — frontend
- `8001` — backend
- `8002` — db-service

## База данных

Содержимое БД:

- `admins` — администраторы.
- `objects` — объекты карты, карточки, фото, координаты, счетчики лайков и дизлайков.
- `object_feedback_votes` — голоса пользователей.
- `admin_audit_log` — аудит действий.
- `app_state` — служебное состояние инициализации.

По умолчанию используется файл:

- `data/eao_map.db`

Физически он остается SQLite-файлом, но backend больше не работает с ним напрямую и ходит к нему только через `db-service`.

## Публичный API

Основные публичные endpoint’ы backend:

- `GET /api/public/objects`
- `GET /api/public/map`
- `GET /api/public/objects/<id>`
- `GET /api/objects/<id>/feedback`
- `POST /api/objects/<id>/feedback`

Frontend получает их по конфигурируемому `apiBaseUrl`, поэтому публичный интерфейс можно держать отдельным сервисом.

## Админка

Админка живет на backend:

- `http://127.0.0.1:8001/admin`

Учетные записи по умолчанию:

- `admin / admin12345`
- `editor / editor12345`
- `monitor / monitor12345`

## Карта и сборка snapshot

Backend отвечает за:

- OSM tile proxy
- npm asset proxy
- map bundle
- сборку `eao_snapshot.svg`

Отдельная пересборка:

```bash
python generate_eao_svg.py
```

или программно:

```bash
python - <<'PY'
from app.web import regenerate_map_snapshot
regenerate_map_snapshot()
PY
```
