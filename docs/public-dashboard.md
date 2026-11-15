# Public results dashboard

The public dashboard is available at `/results`. The cumulative indicators use aggregated, non-identifying data from the application. The annual table covers 2020–2026 and can be opened at a selected year with `/results?year=2024`.

## Annual indicator definitions

- **Objects:** records marked verified, with a checked coordinate method (`address_geocode`, `official_registry`, or `manual_checked`), grouped by implementation year. Approximate, unverified, demo records are excluded.
- **Localities covered:** distinct locality names among verified objects with checked coordinates. Case, punctuation, `ё/е`, and common settlement-type prefixes are normalized; the project brief sets a target of 30 localities.
- **Completed share:** verified geocoded objects whose current status indicates completion, divided by all verified geocoded objects for that implementation year. It reflects the current status, not a historical status snapshot.
- **Control reports:** all reports grouped by their submission year. The resolved share uses the current `resolved` status.
- **Public inspections:** only inspection reports confirmed by a coordinator, grouped by confirmation year. A submitted message and a completed field inspection are separate indicators.
- **Quality:** approved and published reviews grouped by submission year; the rating is their arithmetic mean.
- **Beautification ideas:** published ideas and their platform votes, grouped by submission year. Pending and rejected submissions are excluded; votes do not represent an official public hearing or a commitment to fund the idea.
- **Project activities:** confirmed publications, volunteer-training participants, and partner organizations are grouped by activity date. Partner support is counted once per unique partner. Annual rows show the same three values in that order; cumulative totals and campaign targets are shown separately.

The public API returns aggregate-only annual values at `GET /api/public/results`. It does not expose review text, report contents, client identifiers, or administrator notes.

The visitor goal is 10,000 by 31 December 2026, taken from the explicit “Цель” field in the published winning application for this project. The application text also contains other visitor figures; the dashboard labels the source and counts only browsers that consented to anonymous measurement. This opt-in count is not a full analytics measure of all visitors.

## Data readiness

The 500-object registry target counts records with a confirmed source, checked coordinates, and at least one image photo. `verified_with_coordinates` reports source-backed, precisely located records; `verified_with_photos` is the subset that also has a real photo, and `verified_photo_missing` is their difference. A video alone or a demo-photo placeholder does not satisfy the photo part of the target.

Production defaults `EAO_DEMO_DATA_ENABLED=0`: new databases are not seeded with demo objects, and demo records already in a reused database remain available to administrators while public object lists, details, and quick ratings omit them. Local development keeps demo content enabled unless the setting is overridden.

An empty year means that the database has no qualifying records for that annual indicator. The imported demo map is intentionally excluded from these figures. Approximate points are displayed with a distinct marker and do not contribute to totals; points without a checked method remain available in the object list but are hidden from the map. The official Government of EAO registry, geocoding, photo materials, and authenticated source evidence are still required before the platform can report official infrastructure totals.
