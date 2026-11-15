# Deployment and uptime

## Local development

Use `python server.py` or `docker compose up --build`. The local TOML config keeps development mode on so changes are easy to inspect. The Compose development stack publishes all three services for local diagnostics and now waits for the DB and backend health checks before starting dependent containers.

## Production with Docker Compose

1. Copy `.env.production.example` to `.env` and set the public HTTPS URL.
2. Generate a different value for `EAO_ADMIN_SECRET` and `EAO_INTERNAL_TOKEN` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Set three different administrator, editor, and monitor passwords, each at least 12 characters. Set these values before the database is initialized; changing the environment does not rotate passwords already stored in SQLite.
4. Start the production stack with `docker compose -f docker-compose.prod.yml up -d --build`.
5. Put an HTTPS reverse proxy in front of `127.0.0.1:8000`. The backend and DB service are reachable only on the internal Compose network.

`EAO_DEMO_DATA_ENABLED` defaults to `0` in the production Compose file. A new production database therefore starts with the project categories and admin accounts, without seeded demo objects. Demo rows already present in a reused database stay available in the admin catalog but are omitted from the public map, object details, and quick ratings. Set `EAO_DEMO_DATA_ENABLED=1` only for a deliberately demo-facing environment.

Production mode uses Waitress instead of Flask's development server. The frontend and backend use 24 request threads; the SQLite DB service uses 8. `EAO_DEV=0` is also available when running the Python orchestrator directly. Set `FRONTEND_HOST`, `BACKEND_HOST`, and `DB_HOST` to the appropriate interface when exposing those services on a private network.

The Compose stack restarts exited containers and checks `/health` before starting dependent services. SQLite and map/proxy caches use named Docker volumes. `docker compose -f docker-compose.prod.yml down` preserves those volumes; do not add `-v` unless deleting the database is intended. Back up the SQLite volume regularly and copy backups off the server.

The `.env` file is excluded from Git and from Docker build contexts. Keep it private and do not include it in support bundles.
