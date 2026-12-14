# AGENTS.md — EAO Map

## Stack

Python 3.11 / Flask 3.1 / SQLite / OpenLayers, plus a staged React 19 + TypeScript + Vite + Tailwind 4 client. No test framework is configured.

## Architecture

Three services launched as separate processes by `server.py` (orchestrator):

- **db-service** (`app.db_service`) → port 8002 — internal HTTP RPC layer over `app.database.py`
- **backend** (`app.backend_service`) → port 8001 — Flask app (`app.web.py`): admin UI, public API, tile/npm proxy, SVG snapshot
- **frontend** (`app.frontend_service`) → port 8000 — serves static public map interface

Startup order matters: `db → backend → frontend`. `server.py` health-checks each before starting the next.

## Commands

```bash
python server.py                    # full stack (all 3 services)
python -m app.db_service            # db-service only
python -m app.backend_service       # backend only
python -m app.frontend_service      # frontend only
python generate_eao_svg.py          # rebuild eao_snapshot.svg from OSM Overpass data
docker compose up --build           # containerized equivalent of server.py
npm --prefix frontend ci            # install modern frontend dependencies
npm --prefix frontend run build     # typecheck and build app/static/modern
python deploy/release.py            # build and verify the production image locally
python deploy/release.py --deploy   # build locally and publish when requested
```

For VPS updates use the compiled release workflow in `docs/deployment.md`. Keep source code, Git checkouts and Docker builds on the developer PC. Only transfer the verified image and production Compose file. Preserve the server's `.env` and the existing `eao` data and cache volumes.

No lint, typecheck, or test commands exist.

## Configuration

Single TOML file: `config/application.toml`. Env vars override TOML values (checked at runtime via `app/settings.py`).

Key overrides:
- `EAO_CONFIG_FILE` — path to alternative TOML config
- `EAO_INTERNAL_TOKEN` — shared token between backend and db-service (auto-generated if empty)
- `FRONTEND_PORT` / `BACKEND_PORT` / `DB_PORT` — service ports
- `EAO_DB_SERVICE_URL` — URL of db-service for backend
- `EAO_BACKEND_PUBLIC_URL` / `EAO_FRONTEND_PUBLIC_URL` — cross-service URLs

Feature flags in `[features]` control routes: `admin`, `npm_proxy`, `tile_proxy`, `demo_photo_proxy`, `map_snapshot`, `db_service`. When `db_service=false`, backend talks to SQLite directly via `app.database.py` (no RPC).

## Dual-mode data access

`app/data_access.py` switches at import time:
- **Remote mode** (db_service enabled): every DB function becomes an HTTP RPC call to db-service
- **Local mode** (db_service disabled): calls go directly to `app.database.py`

Importing from `app.data_access` is the correct way for `app/web.py` to reach DB logic — never import `app.database` directly in web code.

## Database

SQLite at `data/eao_map.db` (gitignored). Auto-initialized on first request (`initialize_database()`). Development mode seeds demo objects (≈540) on an empty DB via `generate_eao_svg.default_repair_objects()`; production Compose defaults `EAO_DEMO_DATA_ENABLED=0`. When disabled, demo rows already in a reused DB remain available to admins but are hidden from public object lists, details, and quick ratings. Demo seed version is tracked in `app_state`.

Schema tables: `admins`, `objects`, `categories`, `object_feedback_votes`, `quality_reviews`, `control_reports`, `public_polls`, `public_poll_options`, `public_poll_votes`, `site_visitors`, `project_activities`, `admin_audit_log`, `app_state`.

Object provenance columns are `source_name`, `source_url`, `source_date`, `verification_status` (`demo`, `unverified`, or `verified`), and `coordinate_method` (`unknown`, `address_geocode`, `official_registry`, `manual_checked`, `approximate`, or `demo`). A verified record needs a source name and source date. The 500-object readiness count includes only verified objects with a checked coordinate method (`address_geocode`, `official_registry`, or `manual_checked`) and at least one real photo. Demo placeholders, approximate or unverified points, and photo-less records do not count; unknown points stay off the public map. Never generate district-spread coordinates for real records. Seed rows are interface demo content and must never be presented as official project records; the seed no longer creates synthetic public votes or audit events.

The seven categories in `config/application.toml` are inserted during database initialization. Do not remove categories or rewrite existing object rows during ordinary startup.

Object frontend IDs use `db-{integer}` format (e.g. `db-42`). The `id` field in public API responses is this string; `db_id` is the raw integer.

The engagement domain lives in `app/civic_data.py`; public and admin routes live in `app/civic_api.py`. When adding a civic data function, add it to both the local and remote mappings in `app/data_access.py` and the RPC allowlist in `app/db_service.py`.

Public engagement includes moderated quality reviews, control reports with hashed one-time receipt codes, and polls with one vote per random browser token. Unique-browser analytics is opt-in; persist only the hash of the random token and do not add raw IP or user-agent to that metric. Admin-only project activities record publications, volunteer training, and partner support with evidence links; only confirmed records count toward totals.

## Proxies

- **NPM proxy** (`/npm/<path>`): whitelisted packages only (defined in `proxies.npm.allowed_packages` in TOML). Caches to `cache/npm_proxy/`.
- **OSM tile proxy** (`/api/map-tiles/osm/<z>/<x>/<y>.png`): caches viewed tiles under `cache/osm_tiles/`, honors upstream cache headers and conditional revalidation, and serves a stale tile only during temporary upstream errors. It forwards the page Referer and uses a stable EAO Map User-Agent. Do not prefetch regions or add offline tile downloads.
- **Demo photo proxy** (`/api/demo-photo/<key>.svg`): generates SVG placeholders on-the-fly — no external image CDN.

## Map snapshot

`eao_snapshot.svg` is a static SVG map of the EAO region. Built by `generate_eao_svg.py` which queries the Overpass API and OpenTopoData for relief contours. Results are cached in `cache/eao_osm.json` and `cache/eao_relief_grid.json`. Rebuilding requires internet access and is slow (minutes).

`app/osm_bundle.py` builds a JSON map bundle (`cache/eao_map_bundle.json`) used by the frontend for district geometries, settlement positions, and geocoding.

## Admin

Admin UI at `http://127.0.0.1:8001/admin`. Local default accounts: `admin/admin12345` (full access), `editor/editor12345` (object editing), and `monitor/monitor12345` (resident-engagement moderation). The React UI hides actions outside each role and Flask checks every protected endpoint. Administrators can manage accounts and roles in `Доступы команды`; new passwords are 12–256 characters, and the final administrator cannot be demoted or deleted. The legacy Jinja panel is admin-only. Object and category delete confirmation requires typing `УДАЛИТЬ`.

## Frontend

The React admin exposes overview, object management, categories, resident engagement, and evidence-backed project results.

The React map is the public default at http://127.0.0.1:8000/ and remains available at /modern/; legacy map rollback is at /legacy/. Its source is in frontend/, and its production build is written to app/static/modern/. The React admin is the default at /admin/; legacy Jinja admin is available at /admin/legacy/ and directly on backend port 8001. The Vite dev server proxies /api to the running frontend service.

The legacy map at /legacy/ still uses app/static/site/openlayers-app.js, app/static/site/app.js, and app/static/site/api.js. The React map covers the current layers, filters, charts, deep links, feedback, and galleries. The React admin uses the authenticated Flask JSON API. The frontend service serves /admin/ and proxies nested /admin/* actions and /api/* requests to the backend. The /admin/legacy/ path rewrites to the original Jinja admin for rollback.

## Gotchas

- `generate_eao_svg.py` is imported as a module by `app/database.py` and `app/web.py` (for `default_repair_objects`, `normalize_lookup_key`, etc.) — it is both a runnable script and a library.
- `cache/` directory contains runtime caches (npm proxy, OSM data, map bundle, relief grid) — not committed to git.
- The project runs on Windows; `server.py` has a `win32` signal handler guard.
- OSM geosearch has rate-limiting (`min_interval` config) to avoid Nominatim throttling.
- Feedback vote deduplication uses both IP hash and client cookie token.
- The `data/eao_map.db` file is gitignored — a fresh local development clone starts with demo data; production defaults demo data off.
