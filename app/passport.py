"""Public object passports and staff-only snapshots, stored with the object transaction."""
import json
import re
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlsplit


def setup(connection):
    if "fields_json" not in {r["name"] for r in connection.execute("PRAGMA table_info(categories)")}:
        connection.execute("ALTER TABLE categories ADD COLUMN fields_json TEXT NOT NULL DEFAULT '[]'")
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS object_passports (
            object_id INTEGER PRIMARY KEY REFERENCES objects(id) ON DELETE CASCADE,
            content TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS object_versions (
            id INTEGER PRIMARY KEY,
            object_id INTEGER NOT NULL REFERENCES objects(id) ON DELETE CASCADE,
            changed_at TEXT NOT NULL,
            changed_by TEXT NOT NULL,
            snapshot TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_object_versions ON object_versions(object_id, id);
    """)


def check(valid, error="Проверьте данные паспорта объекта."):
    if not valid:
        raise ValueError(error)


def text(value, limit=200, required=False):
    check(isinstance(value, str))
    value = value.strip()
    check(len(value) <= limit, f"Сократите текст до {limit} символов.")
    check(value or not required, "Заполните название или удалите пустую строку.")
    return value


def rows(value, limit):
    check(isinstance(value, list) and len(value) <= limit and all(isinstance(v, dict) for v in value),
          f"Допустимо до {limit} записей в разделе.")
    return value


def fields_json(fields):
    result = []
    for field in rows(fields, 24):
        key = text(field.get("id"), 64, True)
        label = text(field.get("label"), 60, True)
        kind = field.get("kind")
        check(re.fullmatch(r"[a-zA-Z0-9_-]+", key) and key not in {"__proto__", "constructor", "prototype"})
        check(kind in ("number", "text", "boolean", "date"))
        check(all(f["id"] != key and f["label"].casefold() != label.casefold() for f in result),
              "Названия характеристик должны отличаться.")
        result.append(dict(id=key, label=label, kind=kind, unit=text(field.get("unit", ""), 16),
                           required=field.get("required") is True))
    return json.dumps(result, ensure_ascii=False)


def checked_date(value, required=False):
    if not value and not required:
        return ""
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise ValueError("Проверьте дату окончания работ, события или осмотра.") from None


def link(value, required=False):
    url = text(value, 1500, required)
    if url:
        try:
            parts = urlsplit(url)
            valid = parts.scheme == "https" and parts.hostname and not parts.username and not parts.password
        except ValueError:
            valid = False
        check(valid and not re.search(r"[\s\\\x00-\x1f]", url), "Укажите полную ссылку с https://")
    return url


def validate_shapes(shapes):
    total = 0
    result = []
    for shape in rows(shapes, 32):
        kind = shape.get("type")
        coords = shape.get("coordinates")
        check(kind in ("LineString", "Polygon") and isinstance(coords, list) and coords,
              "Для границы используйте линию или полигон.")
        rings = [coords] if kind == "LineString" else coords
        for ring in rings:
            check(isinstance(ring, list) and len(ring) >= (2 if kind == "LineString" else 4),
                  "Недостаточно точек в контуре.")
            total += len(ring)
            check(total <= 3000, "Упростите границу до 3000 точек.")
            for point in ring:
                check(isinstance(point, list) and len(point) == 2 and
                      all(type(x) in (float, int) and -180 <= x <= 180 for x in point) and abs(point[1]) <= 85,
                      "Проверьте долготу и широту в GeoJSON (WGS 84).")
            check(len(set(map(tuple, ring))) >= (2 if kind == "LineString" else 3), "Точки контура совпадают.")
            if kind == "Polygon":
                check(ring[0] == ring[-1], "Замкните границу территории.")
                check(sum(a[0]*b[1] - b[0]*a[1] for a, b in zip(ring, ring[1:])) != 0, "Площадь контура равна нулю.")
        result.append(dict(type=kind, coordinates=coords))
    return result


def schema(connection, category):
    row = connection.execute("SELECT fields_json FROM categories WHERE name=?", (category,)).fetchone()
    return json.loads(row[0]) if row else []


def eao_today():
    return datetime.now(timezone(timedelta(hours=10))).date().isoformat()


def inspection_entries(raw):
    """Expose the old single visit in the same list, including partially filled records."""
    if "inspections" in raw:
        return raw["inspections"]
    day, note = raw.get("inspected", ""), raw.get("inspectionNote", "")
    return [{"date": day, "description": note}] if day or note else []


def upgrade_passport(raw):
    raw.pop("contribution", None)
    raw["inspections"] = inspection_entries(raw)
    raw.pop("inspected", None)
    raw.pop("inspectionNote", None)
    return raw


def save(connection, oid, category, data):
    row = connection.execute("SELECT content FROM object_passports WHERE object_id=?", (oid,)).fetchone()
    previous = json.loads(row[0]) if row else {}
    raw = data.get("passport", previous)
    check(isinstance(raw, dict))
    result = {k: text(raw.get(k, ""), 600) for k in (
        "program", "initiative", "outcome", "funding", "spent")}
    # Retain previously entered participation text privately, outside the editor.
    if previous.get("contribution"):
        result["contribution"] = previous["contribution"]
    result["completedOn"] = checked_date(raw.get("completedOn", previous.get("completedOn")))
    check(result["completedOn"] <= eao_today(), "Дата окончания работ не может быть в будущем.")
    old_visits = inspection_entries(previous)
    visits = inspection_entries(raw) if "inspections" in raw or not old_visits else old_visits
    result["inspections"] = []
    for entry in rows(visits, 60):
        day = checked_date(entry.get("date"))
        description = text(entry.get("description", ""), 1200)
        visit = {"date": day, "description": description}
        check(day <= eao_today() or visit in old_visits, "Дата осмотра не может быть в будущем.")
        check((day and description) or visit in old_visits,
              "Для каждой проверки укажите дату осмотра и описание.")
        result["inspections"].append(visit)
    result["inspections"].sort(key=lambda visit: visit["date"], reverse=True)
    result["condition"] = raw.get("condition", "")
    check(result["condition"] in ("", "Отличное", "Хорошее", "Удовлетворительное", "Требует ремонта", "Аварийное"))
    result["shapes"] = validate_shapes(raw.get("shapes", []))
    result["events"] = []
    media = {p["src"] for p in data.get("photos", []) if isinstance(p, dict) and p.get("src")}
    for item in rows(raw.get("events", []), 60):
        photo = text(item.get("photo", ""), 2048)
        check(not photo or photo in media, "Выберите для события фото из текущей галереи или уберите привязку.")
        result["events"].append(dict(date=checked_date(item.get("date"), True), title=text(item.get("title"), 150, True),
                                     body=text(item.get("body", ""), 1200), url=link(item.get("url", "")), photo=photo))
    result["events"].sort(key=lambda event: event["date"], reverse=True)
    result["documents"] = [dict(title=text(doc.get("title"), 120, True), url=link(doc.get("url"), True))
                           for doc in rows(raw.get("documents", []), 20)]
    values = raw.get("values", {})
    check(isinstance(values, dict))
    result["values"] = {}
    for field in schema(connection, category):
        key = field["id"]
        value = text(values.get(key, ""), 240)
        error = "Проверьте поле «" + field["label"] + "»."
        check(value or not field["required"], error)
        if value:
            if field["kind"] == "number":
                value = value.replace(",", ".")
                check(re.fullmatch(r"-?[0-9]{1,15}(\.[0-9]{1,8})?", value), error)
            if field["kind"] == "boolean":
                check(value in ("Да", "Нет"), error)
            if field["kind"] == "date":
                value = checked_date(value, True)
            result["values"][key] = value
    content = json.dumps(result, ensure_ascii=False)
    check(len(content.encode()) <= 256000, "Сократите объём паспорта до 250 КБ.")
    connection.execute("INSERT OR REPLACE INTO object_passports VALUES (?,?)", (oid, content))


def read(connection, item, public=False):
    row = connection.execute("SELECT content FROM object_passports WHERE object_id=?", (item["db_id"],)).fetchone()
    passport = json.loads(row[0]) if row else {}
    if passport:
        upgrade_passport(passport)
    if public and passport:
        today = eao_today()
        passport["inspections"] = [v for v in passport["inspections"] if v["date"] <= today]
        current_media = {v.get("src") for v in item.get("photos", [])}
        for event in passport.get("events", []):
            if event.get("photo") not in current_media:
                event["photo"] = ""
        values = passport.pop("values", {})
        passport["attributes"] = [dict(label=f["label"], unit=f["unit"], value=values[f["id"]], kind=f["kind"])
                                  for f in schema(connection, item["category"]) if f["id"] in values]
    item["passport"] = passport
    return item


def remember(connection, item, author, now):
    oid = item["db_id"]
    snapshot = read(connection, item)
    for key in ("likes", "dislikes", "feedback"):
        snapshot.pop(key, None)
    connection.execute("INSERT INTO object_versions(object_id,changed_at,changed_by,snapshot) VALUES(?,?,?,?)",
                       (oid, now, author, json.dumps(snapshot, ensure_ascii=False)))
    connection.execute("""DELETE FROM object_versions WHERE object_id=? AND id NOT IN
        (SELECT id FROM object_versions WHERE object_id=? ORDER BY id DESC LIMIT 20)""", (oid, oid))


def versions(connection, oid):
    return [dict(row) for row in connection.execute(
        "SELECT id,changed_at,changed_by FROM object_versions WHERE object_id=? ORDER BY id DESC", (oid,))]
