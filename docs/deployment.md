# Deployment and uptime

## Local development

Use `python server.py` or `docker compose up --build`. The local TOML config keeps development mode on so changes are easy to inspect. The Compose development stack publishes all three services for local diagnostics and now waits for the DB and backend health checks before starting dependent containers.

## Public forms and rate limits

The frontend and backend each apply the limits in `app/public_limits.py` before processing public API requests. Text submissions share a budget of six attempts per browser and twelve per IP per minute. Votes, status lookups, visits and reads have separate windows. Up to six public submissions can be processed simultaneously per process. Short windows reset on restart. SQLite retains submission quotas and duplicate checks across restarts.

For deployments behind a reverse proxy, set `EAO_FRONTEND_TRUSTED_PROXY` to the exact IP of the immediate proxy as seen by the frontend. Set `EAO_BACKEND_TRUSTED_PROXY` to the IP of the frontend as seen by the backend. The local Python launcher defaults to a loopback frontend on the backend side. Compose requires explicit proxy IPs. Use stable addresses and have the edge proxy replace `X-Forwarded-For` with the actual client IP. Never trust arbitrary forwarded headers. Verify attribution from two client networks before enabling public submissions. Without those settings users may share the proxy's quota.

At the HTTPS edge, enforce connection and request-body limits before buffering requests, and configure upstream traffic filtering for volumetric attacks. Application limits are process-local and cannot protect the network link. Keep authenticated uploads separate from small public JSON forms. Follow [OWASP API4](https://owasp.org/API-Security/editions/2023/en/0xa4-unrestricted-resource-consumption/) and [Waitress proxy settings](https://docs.pylonsproject.org/projects/waitress/en/latest/arguments.html#trusted-proxy).

## Production with Docker Compose

1. Copy `.env.production.example` to `.env` and set the public HTTPS URL.
2. Generate a different value for `EAO_ADMIN_SECRET` and `EAO_INTERNAL_TOKEN` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Set three different administrator, editor, and monitor passwords, each at least 12 characters. Set these values before the database is initialized; changing the environment does not rotate passwords already stored in SQLite.
4. On the existing VPS keep the production `.env` in `/opt/eao-map/current` with permissions 0600. The Docker Compose project name must remain `eao` to reuse its data volumes.
5. Keep the HTTPS reverse proxy in front of `127.0.0.1:8000`. The backend and DB service are reachable only on the internal Compose network.

### Обновление действующего сайта

На компьютере разработчика нужны Docker Desktop в режиме Linux, Python 3.11 или новее с Paramiko и Node.js с npm. После первого клонирования или изменения lock-файла выполните `npm --prefix frontend ci`. Из корня проекта запустите

```powershell
python deploy/release.py --deploy
```

Для сборки без публикации выполните `python deploy/release.py`. Готовый образ и файл Compose сохраняются в `output/release/`. Для повторной отправки этой сборки используйте `python deploy/release.py --publish-existing`.

Скрипт собирает React локально, компилирует Python и Jinja в отдельном этапе Docker и проверяет слои итогового образа. Сервер получает образ Linux amd64 и файл Compose по SSH. Скрипт проверяет закреплённый ключ VPS. Если SSH-ключ пользователя недоступен, пароль вводится в скрытом приглашении терминала. Серверные секреты остаются в `.env`.

При обновлении Compose перезапускает службы. Возможен короткий перерыв. Скрипт сверяет контрольные суммы, проверяет состояние контейнеров и ответы сайта через HTTPS. При ошибке активации он возвращает прежний образ и Compose. Это не отменяет изменений схемы базы данных. Перед миграциями сохраняйте отдельную резервную копию данных.

После смены релиза предыдущий образ доступен под тегом `eao-map:previous`, а его конфигурация находится в `/opt/eao-map/previous-compose.yml`. На первом переходе со сборки из исходников предыдущего скомпилированного образа ещё нет. Для восстановления можно снова опубликовать сохранённый локальный релиз.

Байткод Python можно анализировать и декомпилировать. Готовые JS, CSS и другие публичные ресурсы доступны браузерам. Не включайте в них секреты.

`EAO_DEMO_DATA_ENABLED` defaults to `0` in the production Compose file. A new production database therefore starts with the project categories and admin accounts, without seeded demo objects. Demo rows already present in a reused database stay available in the admin catalog but are omitted from the public map, object details, and quick ratings. Set `EAO_DEMO_DATA_ENABLED=1` only for a deliberately demo-facing environment.

Production mode uses Waitress instead of Flask's development server. The frontend and backend use 24 request threads; the SQLite DB service uses 8. `EAO_DEV=0` is also available when running the Python orchestrator directly. Set `FRONTEND_HOST`, `BACKEND_HOST`, and `DB_HOST` to the appropriate interface when exposing those services on a private network.

The Compose stack restarts exited containers and checks `/health` before starting dependent services. SQLite and map/proxy caches use named Docker volumes. `docker compose -f docker-compose.prod.yml down` preserves those volumes; do not add `-v` unless deleting the database is intended. Back up the SQLite volume regularly and copy backups off the server.

The `.env` file is excluded from Git and from Docker build contexts. Keep it private and do not include it in support bundles.
