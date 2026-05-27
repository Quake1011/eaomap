# AGENTS.md — EAO Map

## Stack

Python 3.11 / Flask 3.1 / SQLite / vanilla JS + OpenLayers. No build step for frontend; no test framework configured.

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
```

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

SQLite at `data/eao_map.db` (gitignored). Auto-initialized on first request (`initialize_database()`). Auto-seeds demo objects (≈540) on empty DB via `generate_eao_svg.default_repair_objects()`. Demo seed version tracked in `app_state` table; re-seed only happens on empty DBs.

Schema tables: `admins`, `objects`, `categories`, `object_feedback_votes`, `admin_audit_log`, `app_state`.

Object frontend IDs use `db-{integer}` format (e.g. `db-42`). The `id` field in public API responses is this string; `db_id` is the raw integer.

## Proxies

- **NPM proxy** (`/npm/<path>`): whitelisted packages only (defined in `proxies.npm.allowed_packages` in TOML). Caches to `cache/npm_proxy/`.
- **OSM tile proxy** (`/api/map-tiles/osm/<z>/<x>/<y>.png`): proxies OpenStreetMap tiles. No local cache (pass-through with upstream cache headers).
- **Demo photo proxy** (`/api/demo-photo/<key>.svg`): generates SVG placeholders on-the-fly — no external image CDN.

## Map snapshot

`eao_snapshot.svg` is a static SVG map of the EAO region. Built by `generate_eao_svg.py` which queries the Overpass API and OpenTopoData for relief contours. Results are cached in `cache/eao_osm.json` and `cache/eao_relief_grid.json`. Rebuilding requires internet access and is slow (minutes).

`app/osm_bundle.py` builds a JSON map bundle (`cache/eao_map_bundle.json`) used by the frontend for district geometries, settlement positions, and geocoding.

## Admin

Admin UI at `http://127.0.0.1:8001/admin`. Default accounts: `admin/admin12345`, `editor/editor12345`, `monitor/monitor12345`. Delete confirmation requires typing `УДАЛИТЬ`.

## Frontend

Public map at `http://127.0.0.1:8000/`. Client-side JS only — `app/static/site/openlayers-app.js` (map), `app/static/site/app.js` (UI), `app/static/site/api.js` (API calls). No bundler; all JS loaded via `<script>` tags.

## Gotchas

- `generate_eao_svg.py` is imported as a module by `app/database.py` and `app/web.py` (for `default_repair_objects`, `normalize_lookup_key`, etc.) — it is both a runnable script and a library.
- `cache/` directory contains runtime caches (npm proxy, OSM data, map bundle, relief grid) — not committed to git.
- The project runs on Windows; `server.py` has a `win32` signal handler guard.
- OSM geosearch has rate-limiting (`min_interval` config) to avoid Nominatim throttling.
- Feedback vote deduplication uses both IP hash and client cookie token.
- The `data/eao_map.db` file is gitignored — every fresh clone starts with auto-seeded demo data.
