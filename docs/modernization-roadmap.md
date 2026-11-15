# EAO Map modernization

## Direction

Move the public map and administration interface to React, TypeScript, Vite, and Tailwind CSS. Keep the existing public API and SQLite database stable while the interfaces move, so each stage can ship and run without a destructive data migration. Keep OpenLayers for geographic rendering and use the local tile proxy.

The visual direction follows the previously supplied jnyhtyd reference: restrained slate surfaces, white panels, a deep teal accent, compact data controls, and clear typography. Map content remains the focus.

## Stages

1. **Public map foundation** — add a typed React client, responsive map shell, typed data access, object search and filters, clustered markers, selected-object details, and a production build served beside the current map.
2. **Public map parity** — move the remaining existing layers, charts, feedback, galleries, deep links, loading and error states; compare the new client against current API behavior before changing the default route.
3. **Administration** — replace Jinja admin pages with a responsive React workspace for login, monitoring, object search and editing, category management, CSV import/export, and audit history.
4. **Backend structure** — split the Flask monolith into explicit API, domain, and infrastructure modules; validate request and response shapes; improve error handling, security boundaries, and configuration. Keep the existing data schema until a reviewed migration is justified.
5. **Runtime simplification** — consolidate service startup and static asset delivery, preserve supported environment variables and Docker operation, and update operator documentation.
6. **Cutover and verification** — make the new interfaces the default, remove obsolete client code and proxy dependencies, verify real map, admin, and mobile flows, and document rollback and remaining external-service limits.

## Progress

- [x] Added the React, TypeScript, Vite, Tailwind, and OpenLayers public client at /modern/.
- [x] Moved the initial map, object search and filters, clustered markers, object details, feedback controls, and responsive layouts.
- [x] Added a disk tile cache that follows OSM cache headers, revalidates expired tiles, and serves stale tiles only during upstream errors.
- [x] Moved district borders and labels, settlement points, photo galleries with visible and screen-reader-friendly before/during/after work labels, a keyboard-operable before/after photo comparison slider, editor guidance for completing photo pairs, and shareable object/district deep links.
- [x] Added one consistent status, category, and district filter set and fuzzy search across names, settlements, addresses, categories, statuses, years, stages, and descriptions; legacy exact-status links normalize to the same group filter, and multiword queries require every significant term.
- [x] Switched the public default route to React at / and kept the legacy map available at /legacy/ for rollback.
- [x] Added the React admin workspace at /admin/modern/ with login, monitoring, object editing, category management, CSV import/export, and audit history.
- [x] Matched the legacy monitoring metrics and audit filters, including actor, action, entity, district, category, status, and date range; added an authenticated map-snapshot regeneration action.
- [x] Verified admin browser flows on desktop and a 390 px viewport, including object create/edit/delete, category listing, audit filters, and CSV export/import against the isolated preview database.
- [x] Made the React admin the default at /admin; kept the legacy Jinja panel available at /admin/legacy/ and on the backend port for rollback.
- [x] Added data and coordinate provenance fields; the 500-object target counts verified records with a checked coordinate method and a real photo, while geolocation-only coverage remains visible separately.
- [x] Added the seven categories named in the project brief.
- [x] Added resident reviews with moderation, public-control reports with private receipt codes and status lookup, and resident polls with open/close controls; poll options can link to verified, precisely located, photo-backed map objects.
- [x] Added a resident beautification-ideas workflow with moderation, public pagination, one vote per browser, basic abuse limits, annual aggregates, and admin audit events. Ideas stay on this platform and are not routed to TsUR.
- [x] Unified map rendering uses one ID-deduplicated object source and one animated OpenLayers cluster layer; each usable record becomes one map feature. Every marker uses the same teal visual language, cluster bubbles show only the object count, and status is represented by one filter rather than repeated map/list colors or a second district-chart mode. Status, category, and district are matching dropdown filters with contextual counts; zero-count categories remain visible and disabled. The filters apply to the same map and list dataset. The object source reconciles additions, removals, and coordinate changes by db_id without clearing and recreating all points. The cluster layer animates transitions over 420 ms and respects reduced-motion settings. Mobile keeps the map available with a re-openable object sheet; selecting a record returns to its details.
- [x] Added an opt-in unique-browser metric that stores a hashed random browser token and does not use raw IP or user-agent data.
- [x] Added an evidence-backed project-results log for media publications, volunteer training, and partner support; only confirmed entries contribute to its totals.
- [x] Added a public `/results` dashboard backed by aggregate-only API data: verified geocoded objects, moderated feedback, control reports, votes, consented visitor counts, and confirmed project activities.
- [x] Added a 30-locality coverage indicator based only on distinct verified objects with coordinates.
- [x] Added annual `/results?year=YYYY` indicators for verified geocoded projects, completion, received and resolved reports, approved review ratings, and confirmed publications, volunteer training, and partners across 2020–2026; demo data and personal records are excluded.
- [x] Added a separate public-inspection workflow: coordinators assign verified, precisely located objects to volunteer accounts; volunteers see only their own tasks, submit a text report with a required PDF and optional photos, and coordinators confirm or return reports. Every transition is retained in an inspection history, only confirmed checks count toward the 50-check target, and annual statistics distinguish completed inspections from resident reports.
- [x] Added private inspection attachments with per-file and batch limits, generated storage keys, role-scoped downloads, content-type checks, and server-side image re-encoding that removes EXIF/XMP metadata.
- [x] Added a Windows-compatible Waitress production runner, production-only credential checks and secure session-cookie flags, health-ordered Compose services, and a production Compose setup that keeps SQLite/cache volumes and does not publish internal service ports.
- [x] Added installable PWA metadata, map-themed icons, and an install prompt; the build now generates a precache manifest for the public entry bundle and lazy map chunks, while the service worker keeps APIs and map tiles network-only.
- [x] Added shared keyboard focus trapping, Escape-to-close behavior, and focus restoration for participation and photo dialogs.
- [x] Extracted public object-summary and map-bundle reads into a dedicated Flask Blueprint while retaining their URLs, response shapes, and cache policies.
- [x] Moved public object details and feedback voting into the map API Blueprint, retaining feedback cookies, duplicate/rate-limit responses, audit records, and the existing URLs.
- [x] Extracted admin session, authentication, metadata, and monitoring endpoints into `app/admin_api.py`; the existing login audit and session response contracts remain intact.
- [x] Moved object listing, details, CRUD, CSV import, and category APIs into the admin Blueprint; extracted shared object form validation and serialization for both React and legacy admin screens.
- [x] Preserved media type and video poster fields when the React admin saves an object, so image/video gallery settings survive edits.
- [x] Moved the filtered, paginated admin audit API into the admin Blueprint and shared its pagination helpers with the legacy panel.
- [x] Extracted OSM address-search normalization, matching, caching, throttling, and ranking into `app/geosearch.py`; moved the admin address lookup and approximate-coordinate routes into `app/admin_api.py`.
- [x] Extracted SVG snapshot generation and freshness checks into `app/map_snapshot.py`; moved modern-admin regeneration into the admin Blueprint.
- [x] Moved npm assets, OSM tile delivery, and demo-photo placeholders into `app/proxy_api.py`; retained cache endpoint exemptions and proxy URLs.
- [x] Removed synthetic demo reviews and administrator activity from the seeded dataset; legacy demo objects are explicitly marked as demo.
- [x] Made demo content opt-in outside development: production Compose defaults it off, while existing demo rows stay available to admins and are omitted from public object lists, details, and quick ratings.
- [x] Added a blank CSV template and a non-mutating Excel/CSV import preflight with Russian header recognition, manual required-column and optional photo/video URL mapping, stable external `registry_id` matching, duplicate-key checks, photo/video counts in the preview, create/update, coordinate, and provenance counts; blank media cells preserve existing materials and the admin must confirm before rows are written.
- [x] Added a data-quality queue for missing sources, verified coordinates, and real project photos; the catalog badges match the public readiness rules, demo records have their own filter, and CSV export carries the active filters.
- [x] Restricted public reviews and object-linked control reports to source-verified records; demo/unverified records cannot inflate public review or report indicators, and the UI explains when a report must use a place instead of an unverified card.
- [x] Stopped generating demo-style coordinates for real records; approximate locations are visibly distinguished, unverified locations stay off the public map, and coordinate edits reset their verification method.
- [x] Split the Flask monolith into API Blueprints plus domain and infrastructure helpers; `app/web.py` is now the composition root, and legacy admin URLs and template endpoint names remain available for rollback.
- [x] Added persisted `admin`, `editor`, and `monitor` roles with an in-place SQLite migration; enforced role permissions across the React API, resident-engagement endpoints, media uploads, and legacy admin routes, and matched panel navigation to each role.
- [x] Added administrator-only account management with create, role update, password reset, and access revocation; database transactions protect the final administrator and audit records never include passwords.
- [x] Added keyboard-accessible object editing, unsaved-change protection for in-panel navigation and browser exit, one-action removal of a gallery item from its object card, and readable 12 px controls in the admin data workflow. Metadata loading no longer replaces an active object draft.
- [x] Raised supporting-text readability across the public map, provenance labels, participation forms, results dashboard, and compact admin controls while keeping the slate and teal interface direction; renamed the public map eyebrow to match the infrastructure-transparency project.
- [x] Added “save and next” navigation that follows the current filtered object page, so editors can review sources, coordinates, and photos without returning to the catalog after every record.
- [ ] Remove the legacy map and Jinja admin after the rollback period and a final production-data review.

## Current implementation constraints

- The existing backend has public map/object APIs, voting, geosearch, tile and npm proxies, CSV import/export, admin sessions, audit logging, and map-snapshot generation. Those behaviors must be accounted for before removing old routes.
- The local SQLite snapshot inspected during this work held 540 demo object summaries and a separate map bundle. The official Government of EAO registry was not provided. Demo records do not count toward the 500-object result; registry data still needs to be obtained, imported, geocoded, and sourced.
- The public [2024 EAO road-program table](https://eao.bkdrf.ru/Home/Programs) reports an aggregate count of 11 road objects, while a separate [year-end portal article](https://eao.bkdrf.ru/news/read/evreyskaya-avtonomnaya-oblast-bolee-20-km-dorog-otremontirovano-po-natsproektu-v-etom-godu) describes 12 completed road objects. These are different published scopes, not a single row-level 2020–2026 cross-sector registry with the coordinates and media needed for verified public cards.
- The supplied brief includes visitor figures of 1,000 and 20,000, while the published winning application states 10,000 in its explicit project-goal field. The public dashboard uses that primary goal, links its source, and clearly labels the count as consent-based browser measurement.
- External-project targets are 100 media publications, 20 trained volunteers, and 3 supporting partners. Their evidence-backed log starts empty and requires operator review; no sample achievements are inserted.
- TsUR routing is a 2027–2028 roadmap item. The supplied brief does not define an integration endpoint, authentication scheme, report-field mapping, response identifiers, failure semantics, or the consent and retention rules for forwarding resident messages. Keep reports in the local moderation workflow until the regional operator supplies and approves that contract; do not send report text to a guessed webhook.
- Object records without an authenticated source or coordinates do not count toward registry readiness. An editor can attach a source and set verification status in the object form or through CSV import.
- The client must handle missing coordinates and preserve the db-{integer} public identifier.
- The OSM tile proxy must preserve attribution and Referer, honor upstream cache directives, revalidate expired tiles, and use cached tiles only as a temporary fallback during upstream errors. It must not prefetch map areas for offline use.
- The existing application uses three Python processes. This first stage does not change their startup contract.
- The React map is the public default at /, with /modern/ as an alias and /legacy/ as rollback. The React admin is the default at /admin/; the legacy Jinja admin remains reachable at /admin/legacy/ and directly through the backend service.

## Completion evidence

- Production client build succeeds from a clean dependency install.
- Public and admin workflows work against the existing local SQLite data.
- Desktop and narrow-screen layouts render without console errors.
- Current browser QA covered public status/category filters, five zoom actions, layer-mode switching, object details, all resident-participation tabs, annual year selection, admin login, mobile admin navigation, and mobile object-sheet open/close/selection. At 320 and 390 px there was no horizontal page overflow; a 250 ms / 3G throttled zoom sweep kept the map canvas present with 133 successful tile responses and no failed requests or browser errors.
- Latest browser smoke check (2026-11-15) used the running local app at 1440×960 and 390×844. The combined status/category filter returned 69 list entries and 69 mapped objects; five rapid zoom actions left the map canvas visible. The mobile object sheet opened with both facet rows and no horizontal document overflow. The run recorded no browser errors or failed requests. This checks the local demo dataset only.
- Historical map-filter QA (2026-11-15, before the current facet-control revision): the earlier build used “Все” reset chips and contextual counts. Its screenshots document that earlier layout and do not verify the current controls.
- Historical cluster-color QA (2026-11-15, before the single-circle marker revision): earlier screenshots show the former independent color-mode controls and cluster colors; they document a previous interface state.
- Historical segmented-cluster QA (2026-11-15, superseded): that build rendered segmented cluster rings and a temporary crossfade layer. The current implementation removed both; these screenshots are retained only as historical evidence.
- Narrow-phone layout QA (2026-11-15) found and fixed the visitor-consent card overlapping the object sheet at 320×780. While consent is pending, the open sheet now leaves a 39 px gap; after a choice it expands to its full available height. The page remained 320 px wide with no browser errors.
- PWA refresh QA (2026-11-15) advanced the shell and asset cache names to v11, embedded a content-derived build ID, and retained two prior hashed-asset caches for tabs that have not reloaded. A stale-page simulation showed the update notice; the active v11 worker kept v10 assets available.
- Historical consolidated-facet QA (2026-11-15, before the current stable-color and animation revision): status plus category filtering produced 69 mapped objects, and the map kept one cluster layer through five zoom clicks. Its screenshots document the previous filter panel.
- Historical unified-cluster and category QA (2026-11-15, before the filter revision): production build passed; the local demo API returned 540 rows with 540 unique `db_id`s. Status plus category filtering returned 69 objects; status chips and category/district selects occupied one panel. These screenshots document the previous filter styling.
- Current centralized-cluster QA (2026-11-15): production build passed; the public page returned HTTP 200 and showed 540 demo objects in one animated cluster layer. The filter panel contains three matching selects; status plus category returned 69 objects and the same 69 list rows. One zoom action left one cluster layer. At 320 px, all select controls fit within the viewport and document width stayed 320 px; desktop also had no horizontal overflow. Chromium recorded no browser errors or failed requests. This check used local demo data only.
- Results-motion QA (2026-11-15): the production build succeeded; `/results` returned HTTP 200 in Chromium at 1440×960 and 390×844. Both progress components use `transform` for the fill, and under `prefers-reduced-motion` their transitions resolve to `none`. The 390 px page had no horizontal overflow, with no browser errors or failed requests.
- Participation QA (2026-11-15) opened the resident dialog at 320×780 and switched through all four tabs without submitting a report or vote. Each tab stayed inside the viewport, the document remained 320 px wide, and the browser recorded no errors.
- Admin import QA (2026-11-15) logged in locally, opened the object catalog, and previewed a one-row CSV without confirming the import. The preview displayed “Изменения пока не записаны”; a direct SQLite check afterward still showed 540 objects and zero rows with the test registry ID. The 390 px viewport had no horizontal overflow, and the browser recorded no errors or failed requests.
- QA screenshots are generated locally under `output/screenshots/` and are intentionally excluded from Git.
- The modern admin exposes every existing monitoring filter and the map-snapshot regeneration control.
- Map pan/zoom, filters, selection, feedback, and layer controls behave consistently; a five-level zoom sweep was checked with network throttling and no blank canvas areas or failed tile responses. Tile opacity now uses OpenLayers' 250 ms default transition.
- git diff --check and Python compilation checks pass after backend changes.
- Startup and deployment docs describe the final supported commands.

## Source brief limits

This implementation supplies the platform workflows and progress accounting. It cannot establish real-world results by itself: the official registry, publication evidence, attendance records, and partner confirmations must be provided and reviewed by the project team. The visitor dashboard uses the 10,000 goal from the published winning application's explicit goal field and identifies its consent-based counting method. Future roadmap: integration with the EAO regional Situational Center remains unimplemented. PWA installation is available; API data and map tiles remain network-dependent and are not downloaded for offline use.
