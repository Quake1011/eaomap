from __future__ import annotations

import argparse
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


REGION_RELATION_ID = 147167
REGION_NAME = "Р•РІСЂРµР№СЃРєР°СЏ Р°РІС‚РѕРЅРѕРјРЅР°СЏ РѕР±Р»Р°СЃС‚СЊ"

OVERPASS_ENDPOINTS = [
    "https://overpass.private.coffee/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

OPENTOPO_ENDPOINT = "https://api.opentopodata.org/v1/srtm30m,srtm90m"
RELIEF_GRID_COLUMNS = 64
RELIEF_GRID_ROWS = 34
RELIEF_CACHE_PATH = Path("cache/eao_relief_grid.json")

OVERPASS_QUERY = f"""
[out:json][timeout:300];
rel({REGION_RELATION_ID})->.region;
.region map_to_area->.regionArea;
(
  .region;
  rel(area.regionArea)["boundary"="administrative"]["admin_level"="6"];
  node(area.regionArea)["place"~"city|town|village|hamlet"]["name"];
  way(area.regionArea)["waterway"~"river|stream|canal"]["name"];
  way(area.regionArea)["natural"="water"]["name"];
  relation(area.regionArea)["natural"="water"]["name"];
  way(area.regionArea)["water"~"lake|reservoir|pond"]["name"];
  relation(area.regionArea)["water"~"lake|reservoir|pond"]["name"];
);
(._;>;);
out body;
""".strip()


@dataclass
class Node:
    node_id: int
    lon: float
    lat: float
    tags: dict[str, str]


@dataclass
class Way:
    way_id: int
    node_ids: list[int]
    tags: dict[str, str]


@dataclass
class RelationMember:
    member_type: str
    ref: int
    role: str


@dataclass
class Relation:
    relation_id: int
    members: list[RelationMember]
    tags: dict[str, str]


@dataclass
class PolygonShape:
    name: str
    outers: list[list[tuple[float, float]]]
    inners: list[list[tuple[float, float]]]
    tags: dict[str, str]


@dataclass
class PolylineShape:
    name: str
    points: list[tuple[float, float]]
    tags: dict[str, str]


@dataclass
class Settlement:
    name: str
    lon: float
    lat: float
    tags: dict[str, str]


class OverpassError(RuntimeError):
    pass


def fix_mojibake(text: str) -> str:
    suspicious = (
        any(0x80 <= ord(ch) <= 0xFF for ch in text)
        or any(ch in "‚„…†‡€‰ЃЉ‹ЊЋЏђ‘’“”•–—™љ›њћџ" for ch in text)
    )
    if not text or not suspicious:
        return text
    try:
        fixed = text.encode("cp1251").decode("utf-8")
    except UnicodeError:
        return text
    return fixed


def fix_xml_text_nodes(text: str) -> str:
    return re.sub(r">([^<>]+)<", lambda match: f">{fix_mojibake(match.group(1))}<", text)


def fix_js_string_literals(text: str) -> str:
    patterns = [
        re.compile(r"'([^'\\\\]*(?:\\\\.[^'\\\\]*)*)'"),
        re.compile(r'"([^"\\\\]*(?:\\\\.[^"\\\\]*)*)\"'),
        re.compile(r"`([^`\\\\]*(?:\\\\.[^`\\\\]*)*)`"),
    ]

    for pattern in patterns:
        text = pattern.sub(lambda match: match.group(0)[0] + fix_mojibake(match.group(1)) + match.group(0)[-1], text)
    return text


def normalize_strings(value):
    if isinstance(value, str):
        return fix_mojibake(value)
    if isinstance(value, list):
        return [normalize_strings(item) for item in value]
    if isinstance(value, tuple):
        return tuple(normalize_strings(item) for item in value)
    if isinstance(value, dict):
        return {key: normalize_strings(item) for key, item in value.items()}
    return value


def split_label_lines(text: str, limit: int = 18, max_lines: int = 2) -> list[str]:
    words = text.split()
    if not words:
        return [text]

    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= limit or not current:
            current = candidate
            continue
        lines.append(current)
        current = word

    if current:
        lines.append(current)

    if len(lines) <= max_lines:
        return lines

    trimmed = lines[: max_lines - 1]
    tail = " ".join(lines[max_lines - 1 :])
    if len(tail) > limit:
        tail = f"{tail[: max(1, limit - 1)].rstrip()}…"
    trimmed.append(tail)
    return trimmed


def enrich_repair_objects(items: list[dict[str, object]]) -> list[dict[str, object]]:
    category_defaults = {
        "Образование": {
            "customer": "Департамент образования ЕАО",
            "supervisor": "региональный проектный офис социальной инфраструктуры",
            "tags": ["капремонт", "образование", "соцобъект"],
            "contractors": ["ООО Стройшкола ДВ", "ГК Академстрой", "ООО Восток Инжиниринг"],
        },
        "Здравоохранение": {
            "customer": "Департамент здравоохранения ЕАО",
            "supervisor": "служба заказчика по медобъектам",
            "tags": ["капремонт", "медицина", "здравоохранение"],
            "contractors": ["ООО Медтехстрой", "ГК Дальмедстрой", "ООО Амур Профстрой"],
        },
        "ЖКХ": {
            "customer": "Департамент ЖКХ и энергетики ЕАО",
            "supervisor": "инженерный центр коммунальной инфраструктуры",
            "tags": ["капремонт", "ЖКХ", "инфраструктура"],
            "contractors": ["ООО Тепло Сервис", "ГК Коммунальные системы", "ООО Инженерный поток"],
        },
        "Культура": {
            "customer": "Департамент культуры ЕАО",
            "supervisor": "региональная служба эксплуатации учреждений культуры",
            "tags": ["капремонт", "культура", "общественное пространство"],
            "contractors": ["ООО Сценастрой", "ГК Культпроект", "ООО Восток Реновация"],
        },
    }
    district_responsibles = {
        "городской округ Биробиджан": "мэрия Биробиджана",
        "Биробиджанский район": "администрация Биробиджанского района",
        "Ленинский район": "администрация Ленинского района",
        "Облученский район": "администрация Облученского района",
        "Октябрьский район": "администрация Октябрьского района",
        "Смидовичский район": "администрация Смидовичского района",
    }
    status_progress = {"В работе": 62, "План": 18, "Завершен": 100, "Пауза": 41}
    status_notes = {
        "В работе": "Работы выполняются в активной фазе, объект остается на еженедельном контроле.",
        "План": "Проект находится в подготовительном контуре и ожидает выход на строительно-монтажную стадию.",
        "Завершен": "Основные работы завершены, объект переведен в эксплуатационный контроль.",
        "Пауза": "Ход работ временно ограничен, требуется управленческое решение по следующему этапу.",
    }
    quarter_names = ["I кв.", "II кв.", "III кв.", "IV кв."]
    start_months = [
        "январь",
        "февраль",
        "март",
        "апрель",
        "май",
        "июнь",
        "июль",
        "август",
        "сентябрь",
        "октябрь",
        "ноябрь",
        "декабрь",
    ]

    enriched: list[dict[str, object]] = []
    for index, item in enumerate(items):
        category = str(item.get("category", ""))
        district = str(item.get("district", ""))
        locality = str(item.get("locality", ""))
        status = str(item.get("status", ""))
        year = str(item.get("year", "2026"))
        stage = str(item.get("stage", ""))
        defaults = category_defaults.get(
            category,
            {
                "customer": "Региональный оператор капитального ремонта ЕАО",
                "supervisor": "региональный строительный контроль",
                "tags": ["капремонт", "объект", "регион"],
                "contractors": ["ООО Дальстрой"],
            },
        )

        progress = max(0, min(100, status_progress.get(status, 30) + ((index % 3) - 1) * 7))
        if status == "Завершен":
            progress = 100
        if status == "План":
            progress = min(progress, 28)

        month_index = index % len(start_months)
        start_month = start_months[month_index]
        current_quarter_index = min(3, month_index // 3)
        deadline_quarter_index = current_quarter_index if status == "Завершен" else min(3, current_quarter_index + 1)
        contractor = defaults["contractors"][index % len(defaults["contractors"])]
        tags = list(defaults["tags"]) + [locality, "ЕАО"]

        enriched_item = dict(item)
        enriched_item.update(
            {
                "id": f"repair-{index + 1}",
                "description": (
                    f"{item['name']} в {locality}. Текущий контур работ: {stage.lower()}. "
                    f"{status_notes.get(status, 'Объект находится в мониторинге регионального штаба.')}"
                ),
                "responsible": district_responsibles.get(district, "региональный строительный штаб"),
                "customer": defaults["customer"],
                "supervisor": defaults["supervisor"],
                "contractor": contractor,
                "progress": progress,
                "start_date": f"{start_month} {year}",
                "deadline": f"{quarter_names[deadline_quarter_index]} {year}",
                "updated_at": f"{quarter_names[current_quarter_index]} 2026",
                "budget": f"{24 + (index * 5)} млн ₽",
                "risk": (
                    "Риски минимальны, график подтвержден подрядчиком."
                    if status in {"В работе", "Завершен"}
                    else "Есть зависимость от корректировки графика и подтверждения финансирования."
                ),
                "tags": tags,
            }
        )
        enriched.append(enriched_item)

    return enriched


def fetch_overpass(query: str) -> dict:
    payload = urllib.parse.urlencode({"data": query}).encode("utf-8")
    last_error: Exception | None = None
    for endpoint in OVERPASS_ENDPOINTS:
        for attempt in range(3):
            try:
                request = urllib.request.Request(
                    endpoint,
                    data=payload,
                    headers={
                        "User-Agent": "Codex OSM SVG generator",
                        "Content-Type": "application/x-www-form-urlencoded",
                    },
                )
                with urllib.request.urlopen(request, timeout=360) as response:
                    return json.load(response)
            except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError) as exc:
                last_error = exc
                if isinstance(exc, urllib.error.HTTPError) and exc.code < 500 and exc.code != 429:
                    break
                time.sleep(1.5 * (attempt + 1))
    raise OverpassError(f"РќРµ СѓРґР°Р»РѕСЃСЊ РїРѕР»СѓС‡РёС‚СЊ РґР°РЅРЅС‹Рµ Overpass: {last_error}")


def load_osm_data(cache_path: Path | None) -> dict:
    if cache_path and cache_path.exists():
        return json.loads(cache_path.read_text(encoding="utf-8"))

    data = fetch_overpass(OVERPASS_QUERY)
    if cache_path:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def parse_osm(data: dict) -> tuple[dict[int, Node], dict[int, Way], dict[int, Relation]]:
    nodes: dict[int, Node] = {}
    ways: dict[int, Way] = {}
    relations: dict[int, Relation] = {}

    for element in data.get("elements", []):
        element_type = element["type"]
        tags = element.get("tags", {})
        if element_type == "node":
            nodes[element["id"]] = Node(
                node_id=element["id"],
                lon=element["lon"],
                lat=element["lat"],
                tags=tags,
            )
        elif element_type == "way":
            ways[element["id"]] = Way(
                way_id=element["id"],
                node_ids=element.get("nodes", []),
                tags=tags,
            )
        elif element_type == "relation":
            relations[element["id"]] = Relation(
                relation_id=element["id"],
                members=[
                    RelationMember(
                        member_type=member["type"],
                        ref=member["ref"],
                        role=member.get("role", ""),
                    )
                    for member in element.get("members", [])
                ],
                tags=tags,
            )

    return nodes, ways, relations


def strip_consecutive_duplicates(node_ids: list[int]) -> list[int]:
    if not node_ids:
        return []
    deduped = [node_ids[0]]
    for node_id in node_ids[1:]:
        if node_id != deduped[-1]:
            deduped.append(node_id)
    return deduped


def join_segments(segments: list[list[int]]) -> list[list[int]]:
    pending = [strip_consecutive_duplicates(segment) for segment in segments if len(segment) >= 2]
    rings: list[list[int]] = []

    while pending:
        current = pending.pop(0)
        changed = True
        while changed and pending:
            changed = False
            for index, segment in enumerate(pending):
                if current[-1] == segment[0]:
                    current.extend(segment[1:])
                elif current[-1] == segment[-1]:
                    current.extend(reversed(segment[:-1]))
                elif current[0] == segment[-1]:
                    current = segment[:-1] + current
                elif current[0] == segment[0]:
                    current = list(reversed(segment[1:])) + current
                else:
                    continue
                pending.pop(index)
                changed = True
                break
        rings.append(strip_consecutive_duplicates(current))

    return rings


def nodes_to_coords(node_ids: Iterable[int], nodes: dict[int, Node]) -> list[tuple[float, float]]:
    coords: list[tuple[float, float]] = []
    for node_id in node_ids:
        node = nodes.get(node_id)
        if node:
            coords.append((node.lon, node.lat))
    return coords


def relation_rings(
    relation: Relation,
    ways: dict[int, Way],
    nodes: dict[int, Node],
) -> tuple[list[list[tuple[float, float]]], list[list[tuple[float, float]]]]:
    role_to_segments: dict[str, list[list[int]]] = {"outer": [], "inner": []}

    for member in relation.members:
        if member.member_type != "way":
            continue
        if member.role not in role_to_segments:
            continue
        way = ways.get(member.ref)
        if way and len(way.node_ids) >= 2:
            role_to_segments[member.role].append(way.node_ids)

    if not role_to_segments["outer"]:
        role_to_segments["outer"] = [
            ways[member.ref].node_ids
            for member in relation.members
            if member.member_type == "way" and member.ref in ways and len(ways[member.ref].node_ids) >= 2
        ]

    outers = [
        close_ring(nodes_to_coords(ring, nodes))
        for ring in join_segments(role_to_segments["outer"])
        if len(ring) >= 3
    ]
    inners = [
        close_ring(nodes_to_coords(ring, nodes))
        for ring in join_segments(role_to_segments["inner"])
        if len(ring) >= 3
    ]
    outers = [ring for ring in outers if len(ring) >= 4]
    inners = [ring for ring in inners if len(ring) >= 4]
    return outers, inners


def close_ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if points and points[0] != points[-1]:
        return points + [points[0]]
    return points


def polygon_area(points: list[tuple[float, float]]) -> float:
    area = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        area += (x1 * y2) - (x2 * y1)
    return area / 2.0


def polyline_length(points: list[tuple[float, float]]) -> float:
    return sum(math.dist(a, b) for a, b in zip(points, points[1:]))


def polygon_centroid(points: list[tuple[float, float]]) -> tuple[float, float]:
    area = polygon_area(points)
    if abs(area) < 1e-9:
        xs = [point[0] for point in points]
        ys = [point[1] for point in points]
        return sum(xs) / len(xs), sum(ys) / len(ys)

    cx = 0.0
    cy = 0.0
    for (x1, y1), (x2, y2) in zip(points, points[1:]):
        factor = (x1 * y2) - (x2 * y1)
        cx += (x1 + x2) * factor
        cy += (y1 + y2) * factor
    scale = 1 / (6 * area)
    return cx * scale, cy * scale


def project_mercator(lon: float, lat: float) -> tuple[float, float]:
    lat = max(min(lat, 85.0), -85.0)
    x = math.radians(lon)
    y = math.log(math.tan((math.pi / 4) + (math.radians(lat) / 2)))
    return x, y


def project_point(
    lon: float,
    lat: float,
    min_x: float,
    max_x: float,
    min_y: float,
    max_y: float,
    width: int,
    height: int,
    padding: int,
) -> tuple[float, float]:
    projected_x, projected_y = project_mercator(lon, lat)
    drawable_width = width - (padding * 2)
    drawable_height = height - (padding * 2)
    x = padding + ((projected_x - min_x) / (max_x - min_x) * drawable_width)
    y = padding + ((max_y - projected_y) / (max_y - min_y) * drawable_height)
    return x, y


def simplify_points(points: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    if len(points) <= 2:
        return points

    def perpendicular_distance(
        point: tuple[float, float],
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> float:
        if start == end:
            return math.dist(point, start)
        numerator = abs(
            ((end[1] - start[1]) * point[0])
            - ((end[0] - start[0]) * point[1])
            + (end[0] * start[1])
            - (end[1] * start[0])
        )
        denominator = math.dist(start, end)
        return numerator / denominator

    max_distance = 0.0
    index = 0
    start = points[0]
    end = points[-1]
    for current_index in range(1, len(points) - 1):
        distance = perpendicular_distance(points[current_index], start, end)
        if distance > max_distance:
            max_distance = distance
            index = current_index

    if max_distance <= tolerance:
        return [start, end]

    first = simplify_points(points[: index + 1], tolerance)
    second = simplify_points(points[index:], tolerance)
    return first[:-1] + second


def simplify_ring(points: list[tuple[float, float]], tolerance: float) -> list[tuple[float, float]]:
    if len(points) <= 4:
        return points
    open_points = points[:-1]
    simplified = simplify_points(open_points, tolerance)
    if simplified[0] != simplified[-1]:
        simplified.append(simplified[0])
    return simplified


def svg_path_from_ring(points: list[tuple[float, float]]) -> str:
    command = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    command.extend(f"L {x:.2f} {y:.2f}" for x, y in points[1:])
    command.append("Z")
    return " ".join(command)


def svg_path_from_polyline(points: list[tuple[float, float]]) -> str:
    command = [f"M {points[0][0]:.2f} {points[0][1]:.2f}"]
    command.extend(f"L {x:.2f} {y:.2f}" for x, y in points[1:])
    return " ".join(command)


def estimate_text_box(
    x: float,
    y: float,
    text: str,
    font_size: int,
    anchor: str = "start",
) -> tuple[float, float, float, float]:
    width = max(len(text), 1) * font_size * 0.58
    height = font_size * 1.2
    left = x - (width / 2) if anchor == "middle" else x
    top = y - height
    return left, top, width, height


def boxes_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    padding: float = 4.0,
) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (
        ax + aw + padding < bx
        or bx + bw + padding < ax
        or ay + ah + padding < by
        or by + bh + padding < ay
    )


def classify_waterway(tags: dict[str, str]) -> str:
    waterway_type = tags.get("waterway", "")
    if waterway_type == "river":
        return "river"
    if waterway_type == "canal":
        return "canal"
    return "stream"


def settlement_priority(tags: dict[str, str]) -> tuple[int, int]:
    place = tags.get("place", "")
    place_rank = {
        "city": 4,
        "town": 3,
        "village": 2,
        "hamlet": 1,
    }.get(place, 0)
    population = parse_int(tags.get("population")) or 0
    return place_rank, population


def parse_int(value: str | None) -> int | None:
    if not value:
        return None
    digits = "".join(character for character in value if character.isdigit())
    if not digits:
        return None
    return int(digits)


def line_label_position(points: list[tuple[float, float]]) -> tuple[float, float, float]:
    total = polyline_length(points)
    if total <= 0:
        x, y = points[len(points) // 2]
        return x, y, 0.0

    halfway = total / 2
    walked = 0.0
    for start, end in zip(points, points[1:]):
        segment_length = math.dist(start, end)
        if walked + segment_length >= halfway and segment_length > 0:
            ratio = (halfway - walked) / segment_length
            x = start[0] + ((end[0] - start[0]) * ratio)
            y = start[1] + ((end[1] - start[1]) * ratio)
            angle = math.degrees(math.atan2(end[1] - start[1], end[0] - start[0]))
            if angle > 90 or angle < -90:
                angle += 180
            return x, y, angle
        walked += segment_length
    x, y = points[len(points) // 2]
    return x, y, 0.0


def ring_bbox(points: list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [point[0] for point in points]
    ys = [point[1] for point in points]
    return min(xs), min(ys), max(xs), max(ys)


def interpolate_contour_point(
    first_point: tuple[float, float],
    first_value: float,
    second_point: tuple[float, float],
    second_value: float,
    level: float,
) -> tuple[float, float] | None:
    delta = second_value - first_value
    if abs(delta) < 1e-9:
        return None
    ratio = (level - first_value) / delta
    if ratio < 0 or ratio > 1:
        return None
    x = first_point[0] + ((second_point[0] - first_point[0]) * ratio)
    y = first_point[1] + ((second_point[1] - first_point[1]) * ratio)
    return x, y


def fetch_opentopodata_batch(locations: list[tuple[float, float]]) -> list[float | None]:
    payload = json.dumps(
        {
            "locations": "|".join(f"{lat:.6f},{lon:.6f}" for lon, lat in locations),
            "interpolation": "cubic",
        }
    ).encode("utf-8")
    last_error: Exception | None = None

    for attempt in range(4):
        try:
            request = urllib.request.Request(
                OPENTOPO_ENDPOINT,
                data=payload,
                headers={
                    "User-Agent": "Codex OSM SVG generator",
                    "Content-Type": "application/json",
                },
            )
            with urllib.request.urlopen(request, timeout=240) as response:
                data = json.load(response)
            return [item.get("elevation") for item in data.get("results", [])]
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            time.sleep(1.3 * (attempt + 1))

    raise OverpassError(f"РќРµ СѓРґР°Р»РѕСЃСЊ РїРѕР»СѓС‡РёС‚СЊ РґР°РЅРЅС‹Рµ РІС‹СЃРѕС‚: {last_error}")


def fill_missing_elevations(grid: list[list[list[float | None]]]) -> list[list[list[float | None]]]:
    rows = len(grid)
    columns = len(grid[0]) if rows else 0
    updated = [[cell[:] for cell in row] for row in grid]

    for _ in range(8):
        missing_before = sum(1 for row in updated for _lon, _lat, value in row if value is None)
        if not missing_before:
            break

        next_grid = [[cell[:] for cell in row] for row in updated]
        for row_index in range(rows):
            for column_index in range(columns):
                lon, lat, value = updated[row_index][column_index]
                if value is not None:
                    continue
                neighbors: list[float] = []
                for delta_row in (-1, 0, 1):
                    for delta_column in (-1, 0, 1):
                        if delta_row == 0 and delta_column == 0:
                            continue
                        neighbor_row = row_index + delta_row
                        neighbor_column = column_index + delta_column
                        if 0 <= neighbor_row < rows and 0 <= neighbor_column < columns:
                            neighbor_value = updated[neighbor_row][neighbor_column][2]
                            if neighbor_value is not None:
                                neighbors.append(float(neighbor_value))
                if neighbors:
                    next_grid[row_index][column_index][2] = sum(neighbors) / len(neighbors)
        updated = next_grid

    fallback_values = [float(value) for row in updated for _lon, _lat, value in row if value is not None]
    fallback = sum(fallback_values) / len(fallback_values) if fallback_values else 0.0
    for row in updated:
        for cell in row:
            if cell[2] is None:
                cell[2] = fallback
    return updated


def load_relief_grid(
    cache_path: Path,
    min_lon: float,
    min_lat: float,
    max_lon: float,
    max_lat: float,
    columns: int = RELIEF_GRID_COLUMNS,
    rows: int = RELIEF_GRID_ROWS,
) -> list[list[tuple[float, float, float]]]:
    cache_key = {
        "bbox": [round(min_lon, 6), round(min_lat, 6), round(max_lon, 6), round(max_lat, 6)],
        "columns": columns,
        "rows": rows,
        "source": OPENTOPO_ENDPOINT,
    }

    if cache_path.exists():
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("meta") == cache_key:
            return [
                [(float(lon), float(lat), float(elevation)) for lon, lat, elevation in row]
                for row in cached.get("grid", [])
            ]

    lon_step = (max_lon - min_lon) / columns
    lat_step = (max_lat - min_lat) / rows
    sample_points = [
        [
            (min_lon + (column_index * lon_step), max_lat - (row_index * lat_step))
            for column_index in range(columns + 1)
        ]
        for row_index in range(rows + 1)
    ]

    flat_points = [point for row in sample_points for point in row]
    flat_elevations: list[float | None] = []
    batch_size = 50
    for start in range(0, len(flat_points), batch_size):
        batch = flat_points[start : start + batch_size]
        flat_elevations.extend(fetch_opentopodata_batch(batch))
        time.sleep(0.2)

    if len(flat_elevations) != len(flat_points):
        raise OverpassError("РћС‚РІРµС‚ СЃРµСЂРІРёСЃР° РІС‹СЃРѕС‚ РЅРµ СЃРѕРІРїР°Р» СЃ СЂР°Р·РјРµСЂРѕРј СЃРµС‚РєРё.")

    grid_with_nodata: list[list[list[float | None]]] = []
    index = 0
    for row in sample_points:
        grid_row: list[list[float | None]] = []
        for lon, lat in row:
            grid_row.append([lon, lat, flat_elevations[index]])
            index += 1
        grid_with_nodata.append(grid_row)

    filled_grid = fill_missing_elevations(grid_with_nodata)
    normalized_grid = [
        [(float(lon), float(lat), float(elevation or 0.0)) for lon, lat, elevation in row]
        for row in filled_grid
    ]

    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps({"meta": cache_key, "grid": normalized_grid}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return normalized_grid


def downsample_relief_grid(
    grid_points: list[list[tuple[float, float, float]]],
    row_step: int = 2,
    column_step: int = 2,
) -> list[list[tuple[float, float, float]]]:
    if not grid_points:
        return []

    row_indexes = list(range(0, len(grid_points), max(1, row_step)))
    if row_indexes[-1] != len(grid_points) - 1:
        row_indexes.append(len(grid_points) - 1)

    column_indexes = list(range(0, len(grid_points[0]), max(1, column_step)))
    if column_indexes[-1] != len(grid_points[0]) - 1:
        column_indexes.append(len(grid_points[0]) - 1)

    return [
        [grid_points[row_index][column_index] for column_index in column_indexes]
        for row_index in row_indexes
    ]


def build_relief_segments(
    grid_points: list[list[tuple[float, float, float]]],
    levels: list[float] | None = None,
) -> list[tuple[float, str, bool]]:
    rows = len(grid_points) - 1
    columns = len(grid_points[0]) - 1 if grid_points else 0
    valid_values = [value for row in grid_points for _x, _y, value in row]
    min_value = min(valid_values)
    max_value = max(valid_values)
    relief_range = max_value - min_value

    if levels is None:
        interval = 25 if relief_range <= 600 else 50 if relief_range <= 1200 else 100
        start_level = math.floor(min_value / interval) * interval
        end_level = math.ceil(max_value / interval) * interval
        levels = [float(level) for level in range(int(start_level + interval), int(end_level), interval)]
    else:
        interval = 50

    major_interval = interval * 2
    relief_segments: list[tuple[float, str, bool]] = []
    for level in levels:
        is_major = abs(level % major_interval) < 1e-6
        for row_index in range(rows):
            for column_index in range(columns):
                top_left = grid_points[row_index][column_index]
                top_right = grid_points[row_index][column_index + 1]
                bottom_right = grid_points[row_index + 1][column_index + 1]
                bottom_left = grid_points[row_index + 1][column_index]

                edges = [
                    interpolate_contour_point((top_left[0], top_left[1]), top_left[2], (top_right[0], top_right[1]), top_right[2], level),
                    interpolate_contour_point((top_right[0], top_right[1]), top_right[2], (bottom_right[0], bottom_right[1]), bottom_right[2], level),
                    interpolate_contour_point((bottom_right[0], bottom_right[1]), bottom_right[2], (bottom_left[0], bottom_left[1]), bottom_left[2], level),
                    interpolate_contour_point((bottom_left[0], bottom_left[1]), bottom_left[2], (top_left[0], top_left[1]), top_left[2], level),
                ]
                points = [point for point in edges if point]
                if len(points) == 2:
                    relief_segments.append(
                        (level, f"M {points[0][0]:.2f} {points[0][1]:.2f} L {points[1][0]:.2f} {points[1][1]:.2f}", is_major)
                    )
                elif len(points) == 4:
                    relief_segments.append(
                        (level, f"M {points[0][0]:.2f} {points[0][1]:.2f} L {points[1][0]:.2f} {points[1][1]:.2f}", is_major)
                    )
                    relief_segments.append(
                        (level, f"M {points[2][0]:.2f} {points[2][1]:.2f} L {points[3][0]:.2f} {points[3][1]:.2f}", is_major)
                    )
    return relief_segments


def build_shapes(
    nodes: dict[int, Node],
    ways: dict[int, Way],
    relations: dict[int, Relation],
) -> tuple[PolygonShape, list[PolygonShape], list[Settlement], list[PolylineShape], list[PolygonShape]]:
    region_relation = relations[REGION_RELATION_ID]
    region_outers, region_inners = relation_rings(region_relation, ways, nodes)
    region = PolygonShape(REGION_NAME, region_outers, region_inners, region_relation.tags)

    districts: list[PolygonShape] = []
    for relation in relations.values():
        if relation.tags.get("boundary") == "administrative" and relation.tags.get("admin_level") == "6":
            outers, inners = relation_rings(relation, ways, nodes)
            if outers:
                districts.append(
                    PolygonShape(
                        name=relation.tags.get("name:ru") or relation.tags.get("name") or f"district-{relation.relation_id}",
                        outers=outers,
                        inners=inners,
                        tags=relation.tags,
                    )
                )

    settlements: list[Settlement] = []
    for node in nodes.values():
        if node.tags.get("place") in {"city", "town", "village", "hamlet"} and node.tags.get("name"):
            settlements.append(
                Settlement(
                    name=node.tags.get("name:ru") or node.tags["name"],
                    lon=node.lon,
                    lat=node.lat,
                    tags=node.tags,
                )
            )

    waterways: list[PolylineShape] = []
    for way in ways.values():
        if way.tags.get("waterway") in {"river", "stream", "canal"} and way.tags.get("name"):
            points = nodes_to_coords(way.node_ids, nodes)
            if len(points) >= 2:
                waterways.append(
                    PolylineShape(
                        name=way.tags.get("name:ru") or way.tags["name"],
                        points=points,
                        tags=way.tags,
                    )
                )

    waters: list[PolygonShape] = []
    for relation in relations.values():
        if relation.tags.get("name") and (
            relation.tags.get("natural") == "water"
            or relation.tags.get("water") in {"lake", "reservoir", "pond"}
        ):
            outers, inners = relation_rings(relation, ways, nodes)
            if outers:
                waters.append(
                    PolygonShape(
                        name=relation.tags.get("name:ru") or relation.tags["name"],
                        outers=outers,
                        inners=inners,
                        tags=relation.tags,
                    )
                )

    for way in ways.values():
        if not way.tags.get("name"):
            continue
        is_water = way.tags.get("natural") == "water" or way.tags.get("water") in {"lake", "reservoir", "pond"}
        if is_water and len(way.node_ids) >= 4 and way.node_ids[0] == way.node_ids[-1]:
            ring = close_ring(nodes_to_coords(way.node_ids, nodes))
            if len(ring) >= 4:
                waters.append(
                    PolygonShape(
                        name=way.tags.get("name:ru") or way.tags["name"],
                        outers=[ring],
                        inners=[],
                        tags=way.tags,
                    )
                )

    districts.sort(key=lambda item: item.name)
    settlements.sort(key=lambda item: settlement_priority(item.tags), reverse=True)
    waterways.sort(key=lambda item: item.name)
    waters.sort(key=lambda item: item.name)
    return region, districts, settlements, waterways, waters


def render_svg(
    region: PolygonShape,
    districts: list[PolygonShape],
    settlements: list[Settlement],
    waterways: list[PolylineShape],
    waters: list[PolygonShape],
    width: int,
    height: int,
    output_path: Path,
) -> None:
    outer_margin = 10
    panel_gap = 14
    panel_width = 396
    panel_inner_width = panel_width - 44
    legend_width = 388
    map_left_padding = outer_margin + panel_width + panel_gap
    map_right_padding = outer_margin
    map_top_padding = outer_margin
    map_bottom_padding = outer_margin

    region_points = [point for ring in region.outers for point in ring]
    projected_region = [project_mercator(lon, lat) for lon, lat in region_points]
    min_x = min(point[0] for point in projected_region)
    max_x = max(point[0] for point in projected_region)
    min_y = min(point[1] for point in projected_region)
    max_y = max(point[1] for point in projected_region)

    drawable_width = width - map_left_padding - map_right_padding
    drawable_height = height - map_top_padding - map_bottom_padding

    def project_svg_point(lon: float, lat: float) -> tuple[float, float]:
        projected_x, projected_y = project_mercator(lon, lat)
        x = map_left_padding + ((projected_x - min_x) / (max_x - min_x) * drawable_width)
        y = map_top_padding + ((max_y - projected_y) / (max_y - min_y) * drawable_height)
        return x, y

    def project_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [project_svg_point(lon, lat) for lon, lat in points]

    region_projected = PolygonShape(
        name=region.name,
        outers=[simplify_ring(project_points(ring), 0.7) for ring in region.outers],
        inners=[simplify_ring(project_points(ring), 0.7) for ring in region.inners],
        tags=region.tags,
    )

    district_palette = [
        "#f4d35e",
        "#ee964b",
        "#a8d5ba",
        "#9ad1d4",
        "#cbb2fe",
        "#f7b2bd",
    ]

    district_projected: list[tuple[PolygonShape, str]] = []
    for index, district in enumerate(districts):
        district_projected.append(
            (
                PolygonShape(
                    name=district.name,
                    outers=[simplify_ring(project_points(ring), 0.7) for ring in district.outers],
                    inners=[simplify_ring(project_points(ring), 0.7) for ring in district.inners],
                    tags=district.tags,
                ),
                district_palette[index % len(district_palette)],
            )
        )

    water_projected: list[PolygonShape] = [
        PolygonShape(
            name=water.name,
            outers=[simplify_ring(project_points(ring), 0.6) for ring in water.outers],
            inners=[simplify_ring(project_points(ring), 0.6) for ring in water.inners],
            tags=water.tags,
        )
        for water in waters
    ]

    waterway_projected: list[PolylineShape] = [
        PolylineShape(
            name=waterway.name,
            points=simplify_points(project_points(waterway.points), 0.8),
            tags=waterway.tags,
        )
        for waterway in waterways
    ]

    settlement_projected: list[Settlement] = []
    for settlement in settlements:
        x, y = project_svg_point(settlement.lon, settlement.lat)
        settlement_projected.append(Settlement(name=settlement.name, lon=x, lat=y, tags=settlement.tags))

    region_path = " ".join(svg_path_from_ring(ring) for ring in region_projected.outers + region_projected.inners)
    min_lon = min(point[0] for point in region_points)
    max_lon = max(point[0] for point in region_points)
    min_lat = min(point[1] for point in region_points)
    max_lat = max(point[1] for point in region_points)
    relief_grid = downsample_relief_grid(
        load_relief_grid(RELIEF_CACHE_PATH, min_lon, min_lat, max_lon, max_lat),
        row_step=2,
        column_step=2,
    )
    projected_relief_grid = []
    for row in relief_grid:
        projected_row: list[tuple[float, float, float]] = []
        for lon, lat, elevation in row:
            x, y = project_svg_point(lon, lat)
            projected_row.append((x, y, elevation))
        projected_relief_grid.append(projected_row)
    relief_segments = build_relief_segments(projected_relief_grid)

    chart_category_colors = normalize_strings(
        {
            "РћР±СЂР°Р·РѕРІР°РЅРёРµ": "#3478f6",
            "Р—РґСЂР°РІРѕРѕС…СЂР°РЅРµРЅРёРµ": "#0f9f6e",
            "Р–РљРҐ": "#e38b1f",
            "РљСѓР»СЊС‚СѓСЂР°": "#a855f7",
        }
    )

    district_layouts: list[dict[str, object]] = []
    for district, _color in district_projected:
        label_ring = max(district.outers, key=lambda ring: abs(polygon_area(ring)))
        x, y = polygon_centroid(label_ring)
        min_box_x, min_box_y, max_box_x, max_box_y = ring_bbox(label_ring)
        shortest_side = min(max_box_x - min_box_x, max_box_y - min_box_y)
        chart_radius = 23.0 if shortest_side < 80 else 28.0 if shortest_side < 130 else 34.0
        chart_offset = 2.0 if shortest_side < 80 else 6.0 if shortest_side < 130 else 10.0
        chart_y = y - chart_offset
        label_y = chart_y + chart_radius + 20.0
        if label_y > max_box_y - 8:
            label_y = chart_y - chart_radius - 14.0
        district_layouts.append(
            {
                "district": district,
                "label_ring": label_ring,
                "label_x": x,
                "label_y": label_y,
                "font_size": 18 if shortest_side < 90 else 20,
                "chart_x": x,
                "chart_y": chart_y,
                "chart_radius": chart_radius,
            }
        )

    placed_boxes: list[tuple[float, float, float, float]] = []
    district_labels: list[str] = []
    district_chart_slots: list[str] = []
    for layout in district_layouts:
        district = layout["district"]
        assert isinstance(district, PolygonShape)
        label_x = float(layout["label_x"])
        label_y = float(layout["label_y"])
        font_size = int(layout["font_size"])
        label_ring = layout["label_ring"]
        assert isinstance(label_ring, list)
        box = estimate_text_box(label_x, label_y, district.name, font_size, anchor="middle")
        if any(boxes_overlap(box, existing, padding=8.0) for existing in placed_boxes):
            min_box_x, min_box_y, max_box_x, max_box_y = ring_bbox(label_ring)
            label_x = (min_box_x + max_box_x) / 2
            label_y = min(max_box_y - 12.0, max(min_box_y + 18.0, label_y))
            box = estimate_text_box(label_x, label_y, district.name, font_size, anchor="middle")
        placed_boxes.append(box)
        district_labels.append(
            f'<text x="{label_x:.2f}" y="{label_y:.2f}" class="district-label" style="font-size:{font_size}px">{escape_xml(district.name)}</text>'
        )
        district_chart_slots.append(
            f'<g class="district-chart-slot" data-district="{escape_xml(district.name)}" data-radius="{float(layout["chart_radius"]):.2f}" transform="translate({float(layout["chart_x"]):.2f} {float(layout["chart_y"]):.2f})"></g>'
        )

    settlement_labels: list[str] = []
    settlement_points: list[str] = []
    for settlement in settlement_projected:
        x = settlement.lon
        y = settlement.lat
        place_type = settlement.tags.get("place", "")
        radius = {"city": 6.0, "town": 4.8, "village": 3.6, "hamlet": 2.8}.get(place_type, 2.5)
        settlement_class = f"settlement-{place_type}" if place_type else "settlement-default"
        settlement_points.append(
            f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{radius:.2f}" class="{settlement_class}" />'
        )

    for settlement in settlement_projected[:38]:
        x = settlement.lon + 8
        y = settlement.lat - 7
        font_size = 15 if settlement.tags.get("place") in {"city", "town"} else 12
        box = estimate_text_box(x, y, settlement.name, font_size)
        if any(boxes_overlap(box, existing) for existing in placed_boxes):
            continue
        placed_boxes.append(box)
        settlement_labels.append(
            f'<text x="{x:.2f}" y="{y:.2f}" class="settlement-label size-{font_size}">{escape_xml(settlement.name)}</text>'
        )

    water_labels: list[str] = []
    lake_candidates = sorted(
        water_projected,
        key=lambda water: max(abs(polygon_area(ring)) for ring in water.outers),
        reverse=True,
    )
    for water in lake_candidates[:10]:
        ring = max(water.outers, key=lambda item: abs(polygon_area(item)))
        x, y = polygon_centroid(ring)
        box = estimate_text_box(x, y, water.name, 15, anchor="middle")
        if any(boxes_overlap(box, existing, padding=5.0) for existing in placed_boxes):
            continue
        placed_boxes.append(box)
        water_labels.append(f'<text x="{x:.2f}" y="{y:.2f}" class="lake-label">{escape_xml(water.name)}</text>')

    river_groups: dict[str, list[PolylineShape]] = {}
    for waterway in waterway_projected:
        river_groups.setdefault(waterway.name, []).append(waterway)

    river_candidates: list[PolylineShape] = []
    for segments in river_groups.values():
        longest = max(segments, key=lambda segment: polyline_length(segment.points))
        river_candidates.append(longest)
    river_candidates.sort(key=lambda river: polyline_length(river.points), reverse=True)

    river_labels: list[str] = []
    for river in river_candidates[:12]:
        if len(river.points) < 2:
            continue
        x, y, angle = line_label_position(river.points)
        box = estimate_text_box(x, y, river.name, 14, anchor="middle")
        if any(boxes_overlap(box, existing, padding=3.0) for existing in placed_boxes):
            continue
        placed_boxes.append(box)
        river_labels.append(
            f'<text x="{x:.2f}" y="{y:.2f}" transform="rotate({angle:.2f} {x:.2f} {y:.2f})" class="river-label">{escape_xml(river.name)}</text>'
        )

    district_paths = []
    district_overlays = []
    for index, (district, color) in enumerate(district_projected):
        path = " ".join(svg_path_from_ring(ring) for ring in district.outers + district.inners)
        district_paths.append(
            f'<path d="{path}" fill="{color}" fill-opacity="0.40" stroke="#ffffff" stroke-width="2.2" stroke-linejoin="round" fill-rule="evenodd" />'
        )
        district_overlays.append(
            f'<path id="district-zone-{index}" class="district-zone" data-name="{escape_xml(district.name)}" d="{path}" fill="transparent" stroke="transparent" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" fill-rule="evenodd" focusable="false"><title>{escape_xml(district.name)}</title></path>'
        )
    region_outline_path = (
        f'<path d="{region_path}" fill="none" stroke="#ffffff" stroke-width="2.2" '
        'stroke-linejoin="round" fill-rule="evenodd" />'
    )
    active_district_outline = (
        '<g id="layer-active-district">'
        '<path id="active-district-outline" class="active-district-outline" d="" fill="none" />'
        "</g>"
    )

    water_paths = []
    for water in water_projected:
        path = " ".join(svg_path_from_ring(ring) for ring in water.outers + water.inners)
        water_paths.append(
            f'<path d="{path}" fill="#9cd4f5" fill-opacity="0.92" stroke="#4f9bd1" stroke-width="1.6" stroke-linejoin="round" fill-rule="evenodd" />'
        )

    waterway_paths = []
    for waterway in waterway_projected:
        if len(waterway.points) < 2:
            continue
        waterway_type = classify_waterway(waterway.tags)
        stroke_width = {"river": 2.8, "canal": 2.0, "stream": 1.5}[waterway_type]
        opacity = {"river": 0.95, "canal": 0.8, "stream": 0.72}[waterway_type]
        waterway_paths.append(
            f'<path d="{svg_path_from_polyline(waterway.points)}" fill="none" stroke="#2b7bbb" stroke-opacity="{opacity:.2f}" stroke-width="{stroke_width:.2f}" stroke-linecap="round" stroke-linejoin="round" />'
        )

    relief_minor_segments: list[str] = []
    relief_major_segments: list[str] = []
    for _level, segment, is_major in relief_segments:
        if is_major:
            relief_major_segments.append(segment)
        else:
            relief_minor_segments.append(segment)

    relief_paths = []
    if relief_minor_segments:
        relief_paths.append(
            f'<path d="{" ".join(relief_minor_segments)}" class="relief-line relief-minor" fill="none" stroke="#9f8f72" stroke-opacity="0.16" stroke-width="0.72" stroke-linecap="round" stroke-linejoin="round" />'
        )
    if relief_major_segments:
        relief_paths.append(
            f'<path d="{" ".join(relief_major_segments)}" class="relief-line relief-major" fill="none" stroke="#8f7e60" stroke-opacity="0.28" stroke-width="1.18" stroke-linecap="round" stroke-linejoin="round" />'
        )

    repair_objects = [
        {"name": "РћР±Р»Р°СЃС‚РЅР°СЏ РїРѕР»РёРєР»РёРЅРёРєР°", "category": "Р—РґСЂР°РІРѕРѕС…СЂР°РЅРµРЅРёРµ", "district": "РіРѕСЂРѕРґСЃРєРѕР№ РѕРєСЂСѓРі Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "locality": "Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "status": "Р’ СЂР°Р±РѕС‚Рµ", "year": "2026", "stage": "Р¤Р°СЃР°Рґ Рё РёРЅР¶РµРЅРµСЂРЅС‹Рµ СЃРµС‚Рё"},
        {"name": "РЁРєРѕР»Р° в„– 5", "category": "РћР±СЂР°Р·РѕРІР°РЅРёРµ", "district": "РіРѕСЂРѕРґСЃРєРѕР№ РѕРєСЂСѓРі Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "locality": "Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "status": "РџР»Р°РЅ", "year": "2026", "stage": "РџРѕРґРіРѕС‚РѕРІРєР° СЃРјРµС‚С‹"},
        {"name": "Р”РѕРј РєСѓР»СЊС‚СѓСЂС‹", "category": "РљСѓР»СЊС‚СѓСЂР°", "district": "РћРєС‚СЏР±СЂСЊСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РђРјСѓСЂР·РµС‚", "status": "РџР»Р°РЅ", "year": "2026", "stage": "РћРєРЅР° Рё РєСЂРѕРІР»СЏ"},
        {"name": "Р¦РµРЅС‚СЂР°Р»СЊРЅР°СЏ РєРѕС‚РµР»СЊРЅР°СЏ", "category": "Р–РљРҐ", "district": "РЎРјРёРґРѕРІРёС‡СЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РЎРјРёРґРѕРІРёС‡", "status": "Р’ СЂР°Р±РѕС‚Рµ", "year": "2026", "stage": "Р—Р°РјРµРЅР° РѕР±РѕСЂСѓРґРѕРІР°РЅРёСЏ"},
        {"name": "РЁРєРѕР»Р° СЃ. Р’Р°Р»РґРіРµР№Рј", "category": "РћР±СЂР°Р·РѕРІР°РЅРёРµ", "district": "Р‘РёСЂРѕР±РёРґР¶Р°РЅСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "Р’Р°Р»РґРіРµР№Рј", "status": "Р—Р°РІРµСЂС€РµРЅ", "year": "2025", "stage": "РљР°РїСЂРµРјРѕРЅС‚ Р·Р°РІРµСЂС€С‘РЅ"},
        {"name": "Р Р°Р№РѕРЅРЅР°СЏ Р±РѕР»СЊРЅРёС†Р°", "category": "Р—РґСЂР°РІРѕРѕС…СЂР°РЅРµРЅРёРµ", "district": "Р›РµРЅРёРЅСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "Р›РµРЅРёРЅСЃРєРѕРµ", "status": "РџР°СѓР·Р°", "year": "2026", "stage": "РћР¶РёРґР°РЅРёРµ РєРѕСЂСЂРµРєС‚РёСЂРѕРІРєРё РїСЂРѕРµРєС‚Р°"},
        {"name": "Р”РѕРј РєСѓР»СЊС‚СѓСЂС‹", "category": "РљСѓР»СЊС‚СѓСЂР°", "district": "РћР±Р»СѓС‡РµРЅСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РћР±Р»СѓС‡СЊРµ", "status": "Р’ СЂР°Р±РѕС‚Рµ", "year": "2026", "stage": "Р’РЅСѓС‚СЂРµРЅРЅРёРµ РїРѕРјРµС‰РµРЅРёСЏ"},
        {"name": "Р”РµС‚СЃРєРёР№ СЃР°Рґ", "category": "РћР±СЂР°Р·РѕРІР°РЅРёРµ", "district": "РЎРјРёРґРѕРІРёС‡СЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РќРёРєРѕР»Р°РµРІРєР°", "status": "РџР»Р°РЅ", "year": "2026", "stage": "РџРѕРґСЂСЏРґС‡РёРє РЅР° РѕС‚Р±РѕСЂРµ"},
        {"name": "РўРµРїР»РѕС‚СЂР°СЃСЃР° РєРІР°СЂС‚Р°Р»Р° Р®Р¶РЅС‹Р№", "category": "Р–РљРҐ", "district": "РіРѕСЂРѕРґСЃРєРѕР№ РѕРєСЂСѓРі Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "locality": "Р‘РёСЂРѕР±РёРґР¶Р°РЅ", "status": "Р’ СЂР°Р±РѕС‚Рµ", "year": "2026", "stage": "Р—Р°РјРµРЅР° СѓС‡Р°СЃС‚РєР° РјР°РіРёСЃС‚СЂР°Р»Рё"},
        {"name": "РЎРµР»СЊСЃРєРёР№ РєР»СѓР±", "category": "РљСѓР»СЊС‚СѓСЂР°", "district": "Р›РµРЅРёРЅСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "Р‘Р°Р±СЃС‚РѕРІРѕ", "status": "Р—Р°РІРµСЂС€РµРЅ", "year": "2025", "stage": "РЎРґР°РЅ РІ СЌРєСЃРїР»СѓР°С‚Р°С†РёСЋ"},
        {"name": "РЁРєРѕР»СЊРЅС‹Р№ РєРѕСЂРїСѓСЃ", "category": "РћР±СЂР°Р·РѕРІР°РЅРёРµ", "district": "РћР±Р»СѓС‡РµРЅСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РўРµРїР»РѕРѕР·С‘СЂСЃРє", "status": "РџР°СѓР·Р°", "year": "2026", "stage": "РўСЂРµР±СѓРµС‚СЃСЏ РїРµСЂРµСЃС‡С‘С‚ СЃРјРµС‚С‹"},
        {"name": "Р’РѕРґРѕР·Р°Р±РѕСЂРЅС‹Р№ СѓР·РµР»", "category": "Р–РљРҐ", "district": "РћРєС‚СЏР±СЂСЊСЃРєРёР№ СЂР°Р№РѕРЅ", "locality": "РђРјСѓСЂР·РµС‚", "status": "Р’ СЂР°Р±РѕС‚Рµ", "year": "2026", "stage": "РњРѕРґРµСЂРЅРёР·Р°С†РёСЏ РЅР°СЃРѕСЃРЅРѕР№"},
    ]
    repair_objects = normalize_strings(enrich_repair_objects(normalize_strings(repair_objects)))
    repair_registry_json = escape_xml(json.dumps(repair_objects, ensure_ascii=False))

    legend_items = normalize_strings(
        [
            (
                "layer-region",
                "Контур и фон области",
                '<rect x="-11" y="-7" width="22" height="14" fill="#f7e8c3" stroke="#ffffff" stroke-width="1.6" />',
            ),
            (
                "layer-relief",
                "Рельеф",
                '<path d="M -11 4 C -6 -3, 0 -3, 6 4 S 14 10, 10 1" fill="none" stroke="#9f8f72" stroke-width="1.4" />',
            ),
            (
                "layer-districts,layer-hit-zones,layer-active-district",
                "Районы и округ",
                '<rect x="-11" y="-7" width="22" height="14" fill="#f4d35e" fill-opacity="0.45" stroke="#ffffff" stroke-width="1.3" />',
            ),
            (
                "layer-district-labels",
                "Подписи районов",
                '<text x="-10" y="4" class="legend-sample-text strong">Район</text>',
            ),
            (
                "layer-district-charts,legend-chart-key",
                "Диаграммы объектов",
                '<g transform="translate(0 0)"><path d="M 0 -10 A 10 10 0 0 1 9 4 L 4 2 A 5 5 0 0 0 0 -5 Z" fill="#3478f6" /><path d="M 9 4 A 10 10 0 0 1 -4 9 L -2 4 A 5 5 0 0 0 4 2 Z" fill="#0f9f6e" /><path d="M -4 9 A 10 10 0 0 1 -10 -1 L -5 -1 A 5 5 0 0 0 -2 4 Z" fill="#e38b1f" /><path d="M -10 -1 A 10 10 0 0 1 0 -10 L 0 -5 A 5 5 0 0 0 -5 -1 Z" fill="#a855f7" /></g>',
            ),
            (
                "layer-waterways",
                "Реки и каналы",
                '<line x1="-12" y1="0" x2="12" y2="0" stroke="#2b7bbb" stroke-width="3" stroke-linecap="round" />',
            ),
            (
                "layer-river-labels",
                "Подписи рек",
                '<text x="-10" y="4" class="legend-sample-text water">р. Амур</text>',
            ),
            (
                "layer-waters",
                "Озёра и водоёмы",
                '<rect x="-11" y="-7" width="22" height="14" fill="#9cd4f5" stroke="#4f9bd1" stroke-width="1.3" />',
            ),
            (
                "layer-water-labels",
                "Подписи водоёмов",
                '<text x="-10" y="4" class="legend-sample-text water">озеро</text>',
            ),
            (
                "layer-settlement-points",
                "Населённые пункты",
                '<circle cx="0" cy="0" r="4.2" fill="#2f3437" stroke="rgba(255, 249, 240, 0.9)" stroke-width="1.2" />',
            ),
            (
                "layer-settlement-labels",
                "Подписи населённых пунктов",
                '<text x="-10" y="4" class="legend-sample-text">посёлок</text>',
            ),
        ]
    )

    chart_key_rows: list[str] = []
    chart_key_items = list(chart_category_colors.items())
    for index, (label, color) in enumerate(chart_key_items):
        key_x = (index % 2) * 162
        key_y = (index // 2) * 18
        chart_key_rows.append(
            f'''
      <g class="legend-category-chip" transform="translate({key_x} {key_y})">
        <circle cx="0" cy="0" r="4.5" fill="{color}" />
        <text x="10" y="4" class="legend-category-label">{escape_xml(label)}</text>
      </g>
            '''.strip()
        )

    legend_presets = normalize_strings(
        [
            ("full", "Полный"),
            ("analytics", "Аналитика"),
            ("hydro", "Гидро"),
            ("settlements", "Поселения"),
        ]
    )
    legend_preset_rows: list[str] = []
    for index, (preset_id, label) in enumerate(legend_presets):
        preset_x = 20 + ((index % 2) * 170)
        preset_y = 72 + ((index // 2) * 34)
        legend_preset_rows.append(
            f'''
      <g class="legend-preset{' is-active' if preset_id == 'full' else ''}" data-preset="{preset_id}" transform="translate({preset_x} {preset_y})" tabindex="0" role="button">
        <rect x="0" y="0" width="160" height="28" rx="11" class="legend-preset-bg" />
        <text x="80" y="18" class="legend-preset-text">{escape_xml(label)}</text>
      </g>
            '''.strip()
        )

    legend_rows: list[str] = []
    legend_columns = 2
    legend_gap = 10
    legend_cell_width = 158
    legend_cell_height = 36
    legend_rows_top = 194
    legend_row_step = 40
    legend_x = width - legend_width - outer_margin
    legend_y = outer_margin
    legend_rows_count = math.ceil(len(legend_items) / legend_columns)
    legend_height = legend_rows_top + (legend_rows_count * legend_row_step) + 16

    for index, (targets, label, sample) in enumerate(legend_items):
        cell_x = 18 + ((index % legend_columns) * (legend_cell_width + legend_gap))
        cell_y = legend_rows_top + ((index // legend_columns) * legend_row_step)
        label_lines = split_label_lines(label, limit=18, max_lines=2)
        label_markup = []
        if len(label_lines) == 1:
            label_markup.append(
                f'<text x="52" y="21" class="legend-item">{escape_xml(label_lines[0])}</text>'
            )
        else:
            for line_index, line in enumerate(label_lines):
                label_markup.append(
                    f'<text x="52" y="{14 + (line_index * 11)}" class="legend-item">{escape_xml(line)}</text>'
                )

        legend_rows.append(
            f'''
      <g class="legend-toggle" data-index="{index}" data-targets="{targets}" transform="translate({cell_x} {cell_y})" tabindex="0" role="switch" aria-checked="true">
        <rect x="0" y="0" width="{legend_cell_width}" height="{legend_cell_height}" rx="12" class="legend-row-bg" />
        <rect x="9" y="11" width="12" height="12" rx="3" class="legend-check" />
        <path d="M 12 17 L 14.8 19.8 L 19.5 14" class="legend-check-mark" />
        <g transform="translate(33 18)" class="legend-swatch">{sample}</g>
        {"".join(label_markup)}
      </g>
            '''.strip()
        )

    legend = f"""
    <g id="legend-panel" transform="translate({legend_x} {legend_y})">
      <rect id="legend-surface" x="0" y="0" width="{legend_width}" height="{legend_height}" rx="18" class="legend-bg" />
      <text id="legend-title" x="20" y="30" class="legend-title">Легенда</text>
      <text id="legend-note" x="20" y="46" class="legend-note">Слои карты, диаграммы и шаблоны</text>
      <text id="legend-presets-title" x="20" y="64" class="legend-mini-title">Быстрые наборы</text>
      <g id="legend-presets">
        {"".join(legend_preset_rows)}
      </g>
      <g id="legend-chart-key" transform="translate(20 136)">
        {"".join(chart_key_rows)}
      </g>
      <g id="legend-items">
        {"".join(legend_rows)}
      </g>
    </g>
    """.strip()
    legend = fix_xml_text_nodes(legend)

    left_panel = f"""
    <g id="left-panel" transform="translate({outer_margin} {outer_margin})">
      <rect id="left-panel-surface" x="0" y="0" width="{panel_width}" height="{height - (outer_margin * 2)}" rx="22" class="panel-bg" />
      <text x="22" y="34" class="panel-title">Р¤РёР»СЊС‚СЂС‹ РѕР±СЉРµРєС‚РѕРІ</text>
      <text x="22" y="56" class="panel-subtitle">Р’С‹Р±РѕСЂ СЂР°Р№РѕРЅР° РЅР° РєР°СЂС‚Рµ</text>
      <text x="22" y="72" class="panel-subtitle">СЃСЂР°Р·Сѓ РѕР±РЅРѕРІР»СЏРµС‚ РєР°СЂС‚РѕС‡РєРё.</text>
      <g id="section-category" transform="translate(22 96)">
        <text x="0" y="0" class="panel-section-title">РљР°С‚РµРіРѕСЂРёСЏ</text>
        <g id="filter-category-group" transform="translate(0 18)"></g>
      </g>
      <g id="section-status" transform="translate(22 232)">
        <text x="0" y="0" class="panel-section-title">РЎС‚Р°С‚СѓСЃ</text>
        <g id="filter-status-group" transform="translate(0 18)"></g>
      </g>
      <g id="section-district" transform="translate(22 368)">
        <text x="0" y="0" class="panel-section-title">Р Р°Р№РѕРЅ</text>
        <rect x="0" y="14" width="{panel_inner_width}" height="46" rx="12" class="filter-info-bg" />
        <text id="district-filter-label" x="14" y="42" class="filter-info-text">Р’СЃРµ СЂР°Р№РѕРЅС‹</text>
        <text id="district-filter-hint" x="{panel_width - 66}" y="42" class="filter-clear" tabindex="0" role="button">СЃРЅСЏС‚СЊ</text>
      </g>
      <g id="section-cards" transform="translate(22 460)">
        <text x="0" y="0" class="panel-section-title">Р РµРµСЃС‚СЂ РѕР±СЉРµРєС‚РѕРІ</text>
        <text id="cards-counter" x="{panel_width - 44}" y="0" class="cards-counter">0</text>
        <rect id="cards-viewport-bg" x="0" y="30" width="{panel_inner_width}" height="420" rx="18" class="cards-viewport-bg" />
        <g id="cards-container" transform="translate(0 42)"></g>
      </g>
      <metadata id="repair-registry-data">{repair_registry_json}</metadata>
    </g>
    """.strip()
    left_panel = fix_xml_text_nodes(left_panel)

    object_modal = f"""
    <g id="object-modal" class="is-hidden" aria-hidden="true">
      <rect id="object-modal-backdrop" x="0" y="0" width="{width}" height="{height}" class="modal-backdrop" />
      <g id="object-modal-window" transform="translate({width / 2 - 410:.0f} {height / 2 - 340:.0f})">
        <rect id="object-modal-surface" x="0" y="0" width="820" height="680" rx="28" class="modal-surface" />
        <g id="object-modal-content" transform="translate(32 34)"></g>
        <g id="object-modal-close" transform="translate(760 22)" tabindex="0" role="button" aria-label="Закрыть карточку объекта">
          <rect x="0" y="0" width="40" height="40" rx="14" class="modal-close-bg" />
          <path d="M 13 13 L 27 27 M 27 13 L 13 27" class="modal-close-icon" />
        </g>
      </g>
    </g>
    """.strip()
    object_modal = fix_xml_text_nodes(object_modal)

    interaction_script = """
  <script><![CDATA[
    (function () {
      const svgNs = 'http://www.w3.org/2000/svg';
      const svgRoot = document.documentElement;
      const viewBox = svgRoot && svgRoot.viewBox ? svgRoot.viewBox.baseVal : null;
      const canvasWidth = Number(viewBox ? viewBox.width : 1920) || 1920;
      const canvasHeight = Number(viewBox ? viewBox.height : 1080) || 1080;
      const zones = Array.from(document.querySelectorAll('.district-zone'));
      const toggles = Array.from(document.querySelectorAll('.legend-toggle'));
      const districtChartSlots = Array.from(document.querySelectorAll('.district-chart-slot'));
      const pageBackground = document.getElementById('page-background');
      const activeDistrictOutline = document.getElementById('active-district-outline');
      const districtFilterLabel = document.getElementById('district-filter-label');
      const districtFilterHint = document.getElementById('district-filter-hint');
      const categoryGroup = document.getElementById('filter-category-group');
      const statusGroup = document.getElementById('filter-status-group');
      const leftPanelSurface = document.getElementById('left-panel-surface');
      const sectionCategory = document.getElementById('section-category');
      const sectionStatus = document.getElementById('section-status');
      const sectionDistrict = document.getElementById('section-district');
      const sectionCards = document.getElementById('section-cards');
      const cardsViewportBg = document.getElementById('cards-viewport-bg');
      const cardsContainer = document.getElementById('cards-container');
      const cardsCounter = document.getElementById('cards-counter');
      const modalGroup = document.getElementById('object-modal');
      const modalBackdrop = document.getElementById('object-modal-backdrop');
      const modalWindow = document.getElementById('object-modal-window');
      const modalSurface = document.getElementById('object-modal-surface');
      const modalContent = document.getElementById('object-modal-content');
      const modalClose = document.getElementById('object-modal-close');
      const legendPanel = document.getElementById('legend-panel');
      const legendSurface = document.getElementById('legend-surface');
      const legendPresets = document.getElementById('legend-presets');
      const legendChartKey = document.getElementById('legend-chart-key');
      const presetButtons = Array.from(document.querySelectorAll('.legend-preset'));
      const legendCategoryChips = Array.from(document.querySelectorAll('.legend-category-chip'));
      const registryNode = document.getElementById('repair-registry-data');
      const repairObjects = JSON.parse((registryNode ? registryNode.textContent : '[]') || '[]');
      const panelHeight = Number(leftPanelSurface ? leftPanelSurface.getAttribute('height') : '1036') || 1036;
      const panelInnerWidth = (Number(leftPanelSurface ? leftPanelSurface.getAttribute('width') : '396') || 396) - 44;
      const statusColors = {
        'В работе': '#d97706',
        'План': '#2563eb',
        'Завершен': '#15803d',
        'Пауза': '#b42318'
      };
      const chartCategoryOrder = ['Образование', 'Здравоохранение', 'ЖКХ', 'Культура'];
      const chartCategoryColors = {
        'Образование': '#3478f6',
        'Здравоохранение': '#0f9f6e',
        'ЖКХ': '#e38b1f',
        'Культура': '#a855f7'
      };
      const presetDefinitions = {
        full: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
        analytics: [0, 2, 3, 4],
        hydro: [0, 1, 5, 6, 7, 8],
        settlements: [0, 2, 3, 9, 10]
      };
      let activeCategory = 'Все';
      let activeStatus = 'Все';
      let activeDistrict = null;
      let activeLegendPreset = 'full';
      let activeModalObject = null;
      let modalWidth = 820;
      let modalHeight = 620;
      let visibleCardLimit = 3;
      let cardsPanelHeight = 420;

      function activate(zone) {
        if (activeDistrictOutline) {
          activeDistrictOutline.setAttribute('d', zone ? (zone.getAttribute('d') || '') : '');
        }
        activeDistrict = zone ? zone.getAttribute('data-name') : null;
        updateDistrictFilter();
        renderCards();
      }

      function clearActiveZone() {
        activate(null);
      }

      function setToggleState(toggle, isVisible) {
        const targets = (toggle.getAttribute('data-targets') || '')
          .split(',')
          .map((value) => value.trim())
          .filter(Boolean);

        targets.forEach((targetId) => {
          const layer = document.getElementById(targetId);
          if (layer) {
            layer.classList.toggle('is-hidden', !isVisible);
          }
        });

        toggle.classList.toggle('is-off', !isVisible);
        toggle.setAttribute('aria-checked', isVisible ? 'true' : 'false');
      }

      function syncPresetButtons() {
        presetButtons.forEach((button) => {
          const isActive = activeLegendPreset && button.getAttribute('data-preset') === activeLegendPreset;
          button.classList.toggle('is-active', Boolean(isActive));
          button.setAttribute('aria-pressed', isActive ? 'true' : 'false');
        });
      }

      function applyLegendPreset(presetName) {
        const visibleIndexes = new Set(presetDefinitions[presetName] || []);
        toggles.forEach((toggle) => {
          const toggleIndex = Number(toggle.getAttribute('data-index') || '-1');
          setToggleState(toggle, visibleIndexes.has(toggleIndex));
        });
        activeLegendPreset = presetName;
        syncPresetButtons();
      }

      function createSvgElement(tagName, attrs) {
        const element = document.createElementNS(svgNs, tagName);
        Object.entries(attrs || {}).forEach(([key, value]) => {
          element.setAttribute(key, value);
        });
        return element;
      }

      function clearNode(node) {
        while (node.firstChild) {
          node.removeChild(node.firstChild);
        }
      }

      function getViewportWidth() {
        const rect = svgRoot.getBoundingClientRect();
        return rect.width || window.innerWidth || 1920;
      }

      function setTranslate(node, x, y) {
        if (node) {
          node.setAttribute('transform', `translate(${x} ${y})`);
        }
      }

      function measureGroupHeight(node) {
        if (!node || !node.childNodes.length) {
          return 0;
        }
        try {
          return Math.ceil(node.getBBox().height);
        } catch (_error) {
          return 0;
        }
      }

      function splitText(value, limit, maxLines) {
        if (!value) {
          return [];
        }
        const words = String(value).split(/\\s+/).filter(Boolean);
        if (!words.length) {
          return [''];
        }

        const lines = [];
        let current = '';
        words.forEach((word) => {
          const candidate = current ? `${current} ${word}` : word;
          if (candidate.length <= limit || !current) {
            current = candidate;
            return;
          }
          lines.push(current);
          current = word;
        });
        if (current) {
          lines.push(current);
        }
        if (lines.length <= maxLines) {
          return lines;
        }

        const trimmed = lines.slice(0, maxLines);
        const lastIndex = trimmed.length - 1;
        trimmed[lastIndex] = truncateText(trimmed[lastIndex], Math.max(6, limit - 1));
        return trimmed;
      }

      function appendTextLines(parent, lines, x, y, className, lineHeight) {
        lines.forEach((line, index) => {
          const textNode = createSvgElement('text', { x: String(x), y: String(y + (index * lineHeight)), class: className });
          textNode.textContent = line;
          parent.appendChild(textNode);
        });
      }

      function appendObjectPreview(parent, item, x, y, size) {
        const palette = cardPalette(item.category);
        const preview = createSvgElement('g', { transform: `translate(${x} ${y})` });
        preview.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(size), height: String(size), rx: '24', class: 'modal-stat-shell' }));
        preview.appendChild(createSvgElement('rect', {
          x: '0',
          y: '0',
          width: String(size),
          height: String(Math.round(size * 0.38)),
          rx: '24',
          fill: palette.bg
        }));
        preview.appendChild(createSvgElement('circle', {
          cx: String(Math.round(size * 0.72)),
          cy: String(Math.round(size * 0.18)),
          r: String(Math.round(size * 0.1)),
          fill: palette.glow,
          'fill-opacity': '0.34'
        }));
        preview.appendChild(createSvgElement('path', {
          d: `M 0 ${Math.round(size * 0.65)} C ${Math.round(size * 0.16)} ${Math.round(size * 0.53)}, ${Math.round(size * 0.34)} ${Math.round(size * 0.6)}, ${Math.round(size * 0.46)} ${Math.round(size * 0.47)} S ${Math.round(size * 0.7)} ${Math.round(size * 0.34)}, ${size} ${Math.round(size * 0.48)} L ${size} ${size} L 0 ${size} Z`,
          fill: palette.accent,
          'fill-opacity': '0.14'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(size * 0.12)),
          y: String(Math.round(size * 0.3)),
          width: String(Math.round(size * 0.42)),
          height: String(Math.round(size * 0.18)),
          rx: '14',
          fill: '#ffffff',
          'fill-opacity': '0.74'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(size * 0.16)),
          y: String(Math.round(size * 0.7)),
          width: String(Math.round(size * 0.56)),
          height: String(Math.round(size * 0.12)),
          rx: '12',
          fill: '#16202a',
          'fill-opacity': '0.62'
        }));
        const emblem = createSvgElement('text', {
          x: String(Math.round(size * 0.33)),
          y: String(Math.round(size * 0.41)),
          class: 'card-thumb-emblem',
          fill: palette.accent
        });
        emblem.textContent = palette.symbol;
        preview.appendChild(emblem);
        const locality = createSvgElement('text', {
          x: String(Math.round(size * 0.44)),
          y: String(Math.round(size * 0.78)),
          class: 'card-thumb-title'
        });
        locality.textContent = truncateText(item.locality, 18);
        preview.appendChild(locality);
        const subtitle = createSvgElement('text', {
          x: String(Math.round(size * 0.44)),
          y: String(Math.round(size * 0.87)),
          class: 'card-thumb-subtitle'
        });
        subtitle.textContent = truncateText(item.category, 16);
        preview.appendChild(subtitle);
        parent.appendChild(preview);
      }

      function appendModalInfoCard(parent, label, value, x, y, width) {
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });
        group.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(width), height: '68', rx: '18', class: 'modal-info-card' }));
        const labelNode = createSvgElement('text', { x: '16', y: '20', class: 'modal-section-title' });
        labelNode.textContent = label;
        group.appendChild(labelNode);
        const valueLines = splitText(String(value || '—'), Math.max(18, Math.floor(width / 10)), 2);
        appendTextLines(group, valueLines, 16, 40, 'modal-value', 16);
        parent.appendChild(group);
      }

      function appendModalTags(parent, tags, x, y, maxWidth) {
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });
        let cursorX = 0;
        let cursorY = 0;
        const gap = 8;
        (tags || []).slice(0, 7).forEach((tag) => {
          const width = Math.max(76, (String(tag).length * 7) + 22);
          if (cursorX + width > maxWidth) {
            cursorX = 0;
            cursorY += 32;
          }
          const chip = createSvgElement('g', { transform: `translate(${cursorX} ${cursorY})` });
          chip.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(width), height: '24', rx: '12', class: 'modal-chip-bg' }));
          const chipText = createSvgElement('text', { x: String(Math.round(width / 2)), y: '16', class: 'modal-chip-text' });
          chipText.textContent = tag;
          chip.appendChild(chipText);
          group.appendChild(chip);
          cursorX += width + gap;
        });
        parent.appendChild(group);
      }

      function updateDistrictFilter() {
        districtFilterLabel.textContent = activeDistrict || 'Все районы';
        districtFilterHint.textContent = activeDistrict ? 'снять' : '';
      }

      function polarPoint(radius, angleDegrees) {
        const radians = ((angleDegrees - 90) * Math.PI) / 180;
        return {
          x: Number((Math.cos(radians) * radius).toFixed(2)),
          y: Number((Math.sin(radians) * radius).toFixed(2))
        };
      }

      function donutSlicePath(outerRadius, innerRadius, startAngle, endAngle) {
        const sweep = Math.max(0, endAngle - startAngle);
        if (sweep <= 0) {
          return '';
        }

        if (sweep >= 359.999) {
          const outerStart = polarPoint(outerRadius, 0);
          const outerMid = polarPoint(outerRadius, 180);
          const innerStart = polarPoint(innerRadius, 0);
          const innerMid = polarPoint(innerRadius, 180);
          return [
            `M ${outerStart.x} ${outerStart.y}`,
            `A ${outerRadius} ${outerRadius} 0 1 1 ${outerMid.x} ${outerMid.y}`,
            `A ${outerRadius} ${outerRadius} 0 1 1 ${outerStart.x} ${outerStart.y}`,
            `L ${innerStart.x} ${innerStart.y}`,
            `A ${innerRadius} ${innerRadius} 0 1 0 ${innerMid.x} ${innerMid.y}`,
            `A ${innerRadius} ${innerRadius} 0 1 0 ${innerStart.x} ${innerStart.y}`,
            'Z'
          ].join(' ');
        }

        const largeArc = sweep > 180 ? 1 : 0;
        const outerStart = polarPoint(outerRadius, startAngle);
        const outerEnd = polarPoint(outerRadius, endAngle);
        const innerEnd = polarPoint(innerRadius, endAngle);
        const innerStart = polarPoint(innerRadius, startAngle);
        return [
          `M ${outerStart.x} ${outerStart.y}`,
          `A ${outerRadius} ${outerRadius} 0 ${largeArc} 1 ${outerEnd.x} ${outerEnd.y}`,
          `L ${innerEnd.x} ${innerEnd.y}`,
          `A ${innerRadius} ${innerRadius} 0 ${largeArc} 0 ${innerStart.x} ${innerStart.y}`,
          'Z'
        ].join(' ');
      }

      function buildChartTitle(districtName, counts, total) {
        const lines = [`${districtName}: ${total} объектов`];
        chartCategoryOrder.forEach((category) => {
          const count = counts[category] || 0;
          if (count > 0) {
            lines.push(`${category}: ${count}`);
          }
        });
        if (lines.length === 1) {
          lines.push('Нет объектов по текущим фильтрам');
        }
        return lines.join('\\n');
      }

      function renderObjectModal(item) {
        if (!modalContent || !item) {
          return;
        }

        clearNode(modalContent);
        const contentWidth = modalWidth - 64;
        const previewSize = modalWidth < 720 ? 158 : 182;
        const rightX = previewSize + 28;
        const rightWidth = contentWidth - rightX;
        const infoColumns = 2;
        const infoGap = 14;
        const infoWidth = infoColumns === 1 ? contentWidth : Math.floor((contentWidth - infoGap) / 2);
        const statusColor = statusColors[item.status] || '#6b7280';

        appendObjectPreview(modalContent, item, 0, 0, previewSize);

        const titleLines = splitText(item.name, modalWidth < 720 ? 26 : 34, 2);
        appendTextLines(modalContent, titleLines, rightX, 12, 'modal-title', 30);
        const subtitle = createSvgElement('text', { x: String(rightX), y: String(26 + (titleLines.length * 30)), class: 'modal-subtitle' });
        subtitle.textContent = `${item.category} · ${item.locality} · ${item.district}`;
        modalContent.appendChild(subtitle);

        const badgeWidth = Math.max(96, (String(item.status || '').length * 8) + 28);
        modalContent.appendChild(createSvgElement('rect', {
          x: String(rightX + rightWidth - badgeWidth),
          y: '0',
          width: String(badgeWidth),
          height: '28',
          rx: '14',
          fill: statusColor,
          'fill-opacity': '0.14',
          stroke: statusColor,
          'stroke-opacity': '0.32'
        }));
        const badgeText = createSvgElement('text', {
          x: String(rightX + rightWidth - (badgeWidth / 2)),
          y: '18',
          class: 'modal-status-badge-text',
          fill: statusColor
        });
        badgeText.textContent = item.status;
        modalContent.appendChild(badgeText);

        const progressY = Math.max(92, 40 + (titleLines.length * 30));
        modalContent.appendChild(createSvgElement('rect', {
          x: String(rightX),
          y: String(progressY),
          width: String(rightWidth),
          height: '88',
          rx: '20',
          class: 'modal-stat-shell'
        }));
        const progressTitle = createSvgElement('text', { x: String(rightX + 18), y: String(progressY + 24), class: 'modal-section-title' });
        progressTitle.textContent = 'Прогресс и сроки';
        modalContent.appendChild(progressTitle);
        const progressTrackWidth = rightWidth - 150;
        modalContent.appendChild(createSvgElement('rect', {
          x: String(rightX + 18),
          y: String(progressY + 42),
          width: String(progressTrackWidth),
          height: '14',
          rx: '7',
          class: 'modal-progress-track'
        }));
        modalContent.appendChild(createSvgElement('rect', {
          x: String(rightX + 18),
          y: String(progressY + 42),
          width: String(Math.max(16, (progressTrackWidth * (Number(item.progress || 0) / 100)))),
          height: '14',
          rx: '7',
          class: 'modal-progress-bar'
        }));
        const progressValue = createSvgElement('text', {
          x: String(rightX + rightWidth - 18),
          y: String(progressY + 28),
          class: 'modal-progress-value'
        });
        progressValue.textContent = `${item.progress || 0}%`;
        modalContent.appendChild(progressValue);
        const progressNote = createSvgElement('text', { x: String(rightX + 18), y: String(progressY + 72), class: 'modal-progress-note' });
        progressNote.textContent = `${item.start_date} → ${item.deadline}`;
        modalContent.appendChild(progressNote);

        const summaryY = previewSize + 26;
        const summaryTitle = createSvgElement('text', { x: '0', y: String(summaryY), class: 'modal-section-title' });
        summaryTitle.textContent = 'Описание объекта';
        modalContent.appendChild(summaryTitle);
        const summaryLines = splitText(item.description || '', modalWidth < 720 ? 74 : 96, 3);
        appendTextLines(modalContent, summaryLines, 0, summaryY + 22, 'modal-body', 18);

        const infoStartY = summaryY + 88;
        const infoPairs = [
          ['Срок завершения', item.deadline || '—'],
          ['Ответственный', item.responsible || '—'],
          ['Подрядчик', item.contractor || '—'],
          ['Заказчик', item.customer || '—'],
          ['Бюджет', item.budget || '—'],
          ['Обновлено', item.updated_at || '—'],
        ];
        infoPairs.forEach((pair, index) => {
          const column = infoColumns === 1 ? 0 : index % 2;
          const row = infoColumns === 1 ? index : Math.floor(index / 2);
          const x = column * (infoWidth + infoGap);
          const y = infoStartY + (row * 80);
          appendModalInfoCard(modalContent, pair[0], pair[1], x, y, infoWidth);
        });

        const afterInfoY = infoStartY + (Math.ceil(infoPairs.length / infoColumns) * 80);
        const controlTitle = createSvgElement('text', { x: '0', y: String(afterInfoY + 6), class: 'modal-section-title' });
        controlTitle.textContent = 'Контроль и теги';
        modalContent.appendChild(controlTitle);

        const riskLines = splitText(`Куратор: ${item.supervisor || '—'}. ${item.risk || ''}`, modalWidth < 720 ? 74 : 96, 2);
        appendTextLines(modalContent, riskLines, 0, afterInfoY + 28, 'modal-caption', 16);
        appendModalTags(modalContent, item.tags || [], 0, afterInfoY + 48, contentWidth);
      }

      function closeObjectModal() {
        activeModalObject = null;
        if (modalGroup) {
          modalGroup.classList.add('is-hidden');
          modalGroup.setAttribute('aria-hidden', 'true');
        }
      }

      function openObjectModal(item) {
        activeModalObject = item;
        if (modalGroup) {
          modalGroup.classList.remove('is-hidden');
          modalGroup.setAttribute('aria-hidden', 'false');
        }
        layoutModal(getViewportWidth());
        renderObjectModal(item);
      }

      function renderDistrictCharts(visibleObjects) {
        const countsByDistrict = new Map();
        visibleObjects.forEach((item) => {
          if (!countsByDistrict.has(item.district)) {
            countsByDistrict.set(item.district, {});
          }
          const districtCounts = countsByDistrict.get(item.district);
          districtCounts[item.category] = (districtCounts[item.category] || 0) + 1;
        });

        districtChartSlots.forEach((slot) => {
          clearNode(slot);
          const districtName = slot.getAttribute('data-district') || '';
          const radius = Number(slot.getAttribute('data-radius') || '20') || 20;
          const innerRadius = Math.max(8.5, radius * 0.52);
          const counts = countsByDistrict.get(districtName) || {};
          const total = chartCategoryOrder.reduce((sum, category) => sum + (counts[category] || 0), 0);

          slot.classList.toggle('is-empty', total === 0);
          slot.classList.toggle('is-muted', Boolean(activeDistrict && activeDistrict !== districtName));
          slot.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: String(radius), class: 'district-chart-base' }));

          if (total > 0) {
            let startAngle = 0;
            chartCategoryOrder.forEach((category) => {
              const count = counts[category] || 0;
              if (!count) {
                return;
              }
              const endAngle = startAngle + ((count / total) * 360);
              const segmentPath = donutSlicePath(radius, innerRadius, startAngle, endAngle);
              if (segmentPath) {
                slot.appendChild(createSvgElement('path', {
                  d: segmentPath,
                  fill: chartCategoryColors[category] || '#94a3b8',
                  class: 'district-chart-segment'
                }));
              }
              startAngle = endAngle;
            });
          }

          slot.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: String(Math.max(6.5, innerRadius - 1.1)), class: 'district-chart-core' }));
          const totalLabel = createSvgElement('text', { x: '0', y: '2', class: 'district-chart-total' });
          totalLabel.textContent = String(total);
          slot.appendChild(totalLabel);
          const titleNode = document.createElementNS(svgNs, 'title');
          titleNode.textContent = buildChartTitle(districtName, counts, total);
          slot.appendChild(titleNode);
        });
      }

      function layoutLegend(viewportWidth) {
        if (!legendPanel || !legendSurface || !legendChartKey || !legendPresets) {
          return;
        }

        const compact = viewportWidth < 1480;
        const singleColumn = viewportWidth < 1160;
        const edgeMargin = 10;
        const panelWidth = singleColumn ? 252 : compact ? 334 : 372;
        const columns = singleColumn ? 1 : 2;
        const gap = singleColumn ? 0 : 8;
        const paddingX = 18;
        const presetColumns = singleColumn ? 1 : 2;
        const presetGap = singleColumn ? 0 : 8;
        const presetStepY = 34;
        const presetWidth = Math.floor((panelWidth - (paddingX * 2) - (presetGap * (presetColumns - 1))) / presetColumns);
        const keyColumns = singleColumn ? 1 : 2;
        const keyStepX = singleColumn ? 0 : 158;
        const keyStepY = 18;
        const itemHeight = singleColumn ? 34 : 36;
        const itemStepY = singleColumn ? 38 : 40;
        const itemWidth = Math.floor((panelWidth - (paddingX * 2) - (gap * (columns - 1))) / columns);
        const chartKeyVisible = !legendChartKey.classList.contains('is-hidden');

        legendPanel.classList.toggle('is-compact', compact);
        legendCategoryChips.forEach((chip, index) => {
          const x = (index % keyColumns) * keyStepX;
          const y = Math.floor(index / keyColumns) * keyStepY;
          chip.setAttribute('transform', `translate(${x} ${y})`);
        });

        presetButtons.forEach((button, index) => {
          const x = (index % presetColumns) * (presetWidth + presetGap);
          const y = Math.floor(index / presetColumns) * presetStepY;
          button.setAttribute('transform', `translate(${x} ${y})`);
          const presetBg = button.querySelector('.legend-preset-bg');
          const presetText = button.querySelector('.legend-preset-text');
          if (presetBg) {
            presetBg.setAttribute('width', String(presetWidth));
          }
          if (presetText) {
            presetText.setAttribute('x', String(Math.round(presetWidth / 2)));
          }
        });

        const presetRows = Math.ceil(Math.max(presetButtons.length, 1) / presetColumns);
        const presetsTop = 74;
        const presetsHeight = (presetRows * presetStepY) - 6;
        legendPresets.setAttribute('transform', `translate(${paddingX} ${presetsTop})`);

        const keyRows = chartKeyVisible ? Math.ceil(Math.max(legendCategoryChips.length, 1) / keyColumns) : 0;
        const keyHeight = chartKeyVisible ? ((keyRows * keyStepY) - 2) : 0;
        const keyTop = presetsTop + presetsHeight + 12;
        const itemsTop = chartKeyVisible ? keyTop + keyHeight + 18 : keyTop + 4;
        const rowCount = Math.ceil(Math.max(toggles.length, 1) / columns);
        const panelHeight = itemsTop + (rowCount * itemStepY) + 12;

        legendChartKey.setAttribute('transform', `translate(${paddingX} ${keyTop})`);
        legendSurface.setAttribute('width', String(panelWidth));
        legendSurface.setAttribute('height', String(panelHeight));

        toggles.forEach((toggle, index) => {
          const x = paddingX + ((index % columns) * (itemWidth + gap));
          const y = itemsTop + (Math.floor(index / columns) * itemStepY);
          toggle.setAttribute('transform', `translate(${x} ${y})`);
          const rowBg = toggle.querySelector('.legend-row-bg');
          if (rowBg) {
            rowBg.setAttribute('width', String(itemWidth));
            rowBg.setAttribute('height', String(itemHeight));
          }
        });

        const panelY = viewportWidth < 980 ? Math.max(edgeMargin, canvasHeight - panelHeight - edgeMargin) : edgeMargin;
        legendPanel.setAttribute('transform', `translate(${canvasWidth - panelWidth - edgeMargin} ${panelY})`);
      }

      function layoutModal(viewportWidth) {
        if (!modalWindow || !modalSurface || !modalContent || !modalClose) {
          return;
        }
        const compact = viewportWidth < 1100;
        modalWidth = compact ? 680 : 820;
        modalHeight = compact ? 700 : 680;
        const modalX = Math.round((canvasWidth - modalWidth) / 2);
        const modalY = Math.round((canvasHeight - modalHeight) / 2);
        modalWindow.setAttribute('transform', `translate(${modalX} ${modalY})`);
        modalSurface.setAttribute('width', String(modalWidth));
        modalSurface.setAttribute('height', String(modalHeight));
        modalContent.setAttribute('transform', 'translate(32 34)');
        modalClose.setAttribute('transform', `translate(${modalWidth - 60} 22)`);
        if (activeModalObject) {
          renderObjectModal(activeModalObject);
        }
      }

      function layoutPanelSections(viewportWidth) {
        const sectionLeft = 22;
        const sectionGap = viewportWidth < 860 ? 22 : 26;
        const headerHeight = 22;
        const cardsViewportTop = 30;
        const bottomPadding = 24;
        let y = 96;

        setTranslate(sectionCategory, sectionLeft, y);
        y += headerHeight + measureGroupHeight(categoryGroup) + sectionGap;

        setTranslate(sectionStatus, sectionLeft, y);
        y += headerHeight + measureGroupHeight(statusGroup) + sectionGap;

        setTranslate(sectionDistrict, sectionLeft, y);
        y += 84;

        setTranslate(sectionCards, sectionLeft, y);
        cardsPanelHeight = Math.max(176, panelHeight - y - cardsViewportTop - bottomPadding);
        if (cardsViewportBg) {
          cardsViewportBg.setAttribute('height', String(cardsPanelHeight));
        }

        const byHeight = Math.max(1, Math.floor((cardsPanelHeight - 12) / 156));
        const byWidth = viewportWidth < 760 ? 1 : viewportWidth < 1180 ? 2 : 3;
        visibleCardLimit = Math.max(1, Math.min(byHeight, byWidth));
      }

      function applyResponsiveLayout() {
        const viewportWidth = getViewportWidth();
        layoutPanelSections(viewportWidth);
        layoutLegend(viewportWidth);
        layoutModal(viewportWidth);
        renderCards();
      }

      function renderFilterGroup(group, options, activeValue, setter) {
        clearNode(group);
        const columnGap = 12;
        const chipWidth = Math.floor((panelInnerWidth - columnGap) / 2);
        const columnWidth = chipWidth + columnGap;
        const rowHeight = 38;
        options.forEach((option, index) => {
          const x = (index % 2) * columnWidth;
          const y = Math.floor(index / 2) * rowHeight;
          const chip = createSvgElement('g', {
            transform: `translate(${x} ${y})`,
            class: `filter-chip ${activeValue === option ? 'is-active' : ''}`,
            tabindex: '0',
            role: 'button',
            'aria-pressed': activeValue === option ? 'true' : 'false'
          });
          chip.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(chipWidth), height: '28', rx: '11', class: 'filter-chip-bg' }));
          const label = createSvgElement('text', { x: '12', y: '18', class: 'filter-chip-text' });
          label.textContent = truncateText(option, 18);
          chip.appendChild(label);
          chip.addEventListener('click', function () {
            setter(option);
          });
          chip.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              setter(option);
            }
          });
          group.appendChild(chip);
        });
      }

      function truncateText(value, limit) {
        if (!value) {
          return '';
        }
        return value.length > limit ? `${value.slice(0, Math.max(0, limit - 1))}…` : value;
      }

      function cardPalette(category) {
        if (category === 'Образование') {
          return { bg: '#d9ecff', accent: '#2563eb', glow: '#93c5fd', symbol: 'ШКОЛА' };
        }
        if (category === 'Здравоохранение') {
          return { bg: '#dff6ec', accent: '#0f9f6e', glow: '#86efac', symbol: 'МЕД' };
        }
        if (category === 'ЖКХ') {
          return { bg: '#fff1d6', accent: '#d97706', glow: '#fdba74', symbol: 'ЖКХ' };
        }
        return { bg: '#f4e6ff', accent: '#7c3aed', glow: '#c4b5fd', symbol: 'КУЛЬТ' };
      }

      function appendCardThumbnail(card, item) {
        const palette = cardPalette(item.category);
        const thumb = createSvgElement('g', { transform: 'translate(14 16)' });
        thumb.appendChild(createSvgElement('rect', { x: '0', y: '0', width: '112', height: '112', rx: '18', fill: '#f4f7fb', stroke: '#d4dde6' }));
        thumb.appendChild(createSvgElement('rect', { x: '0', y: '0', width: '112', height: '46', rx: '18', fill: palette.bg }));
        thumb.appendChild(createSvgElement('circle', { cx: '84', cy: '20', r: '14', fill: palette.glow, 'fill-opacity': '0.34' }));
        thumb.appendChild(createSvgElement('path', { d: 'M 0 76 C 14 64, 30 70, 44 58 S 80 46, 112 60 L 112 112 L 0 112 Z', fill: palette.accent, 'fill-opacity': '0.14' }));
        thumb.appendChild(createSvgElement('rect', { x: '14', y: '36', width: '52', height: '30', rx: '10', fill: '#ffffff', 'fill-opacity': '0.72' }));
        thumb.appendChild(createSvgElement('rect', { x: '22', y: '74', width: '68', height: '18', rx: '9', fill: '#18212a', 'fill-opacity': '0.62' }));
        const emblem = createSvgElement('text', { x: '40', y: '55', class: 'card-thumb-emblem', fill: palette.accent });
        emblem.textContent = palette.symbol;
        thumb.appendChild(emblem);
        const locality = createSvgElement('text', { x: '56', y: '86', class: 'card-thumb-title' });
        locality.textContent = truncateText(item.locality, 14);
        thumb.appendChild(locality);
        const subtitle = createSvgElement('text', { x: '56', y: '100', class: 'card-thumb-subtitle' });
        subtitle.textContent = truncateText(item.category, 13);
        thumb.appendChild(subtitle);
        card.appendChild(thumb);
      }

      function filteredObjects() {
        return repairObjects.filter((item) => {
          const categoryMatches = activeCategory === 'Все' || item.category === activeCategory;
          const statusMatches = activeStatus === 'Все' || item.status === activeStatus;
          const districtMatches = !activeDistrict || item.district === activeDistrict;
          return categoryMatches && statusMatches && districtMatches;
        });
      }

      function renderCards() {
        const visibleObjects = filteredObjects();
        const cardWidth = panelInnerWidth;
        const cardHeight = 144;
        const cardStep = 156;
        const cardTextX = 142;
        clearNode(cardsContainer);
        cardsCounter.textContent = `${visibleObjects.length} шт.`;
        renderDistrictCharts(visibleObjects);

        if (!visibleObjects.length) {
          const emptyState = createSvgElement('g', { transform: 'translate(0 0)' });
          emptyState.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: '96', rx: '18', class: 'card-bg' }));
          const emptyTitle = createSvgElement('text', { x: '18', y: '34', class: 'card-title' });
          emptyTitle.textContent = 'Нет объектов по текущим фильтрам';
          emptyState.appendChild(emptyTitle);
          const emptyMeta = createSvgElement('text', { x: '18', y: '58', class: 'card-meta' });
          emptyMeta.textContent = 'Смените статус, категорию или снимите районный фильтр.';
          emptyState.appendChild(emptyMeta);
          cardsContainer.appendChild(emptyState);
          return;
        }

        visibleObjects.slice(0, visibleCardLimit).forEach((item, index) => {
          const y = index * cardStep;
          const card = createSvgElement('g', {
            transform: `translate(0 ${y})`,
            class: 'object-card',
            tabindex: '0',
            role: 'button',
            'aria-label': `Открыть карточку объекта ${item.name}`
          });
          card.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: String(cardHeight), rx: '20', class: 'card-bg' }));
          appendCardThumbnail(card, item);

          const titleLines = splitText(item.name, 22, 2);
          appendTextLines(card, titleLines, cardTextX, 30, 'card-title', 18);

          const metaBaseY = 30 + (titleLines.length * 18) + 10;
          const meta1 = createSvgElement('text', { x: String(cardTextX), y: String(metaBaseY), class: 'card-meta' });
          meta1.textContent = `${item.category} · ${item.locality}`;
          card.appendChild(meta1);

          const meta2 = createSvgElement('text', { x: String(cardTextX), y: String(metaBaseY + 18), class: 'card-meta subtle' });
          meta2.textContent = truncateText(`${item.district} · ${item.stage}`, 30);
          card.appendChild(meta2);

          const badgeWidth = Math.max(78, (item.status.length * 7) + 22);
          card.appendChild(createSvgElement('rect', {
            x: String(cardWidth - badgeWidth - 16),
            y: '102',
            width: String(badgeWidth),
            height: '22',
            rx: '11',
            fill: statusColors[item.status] || '#6b7280',
            'fill-opacity': '0.14',
            stroke: statusColors[item.status] || '#6b7280',
            'stroke-opacity': '0.42'
          }));
          const badgeText = createSvgElement('text', {
            x: String(cardWidth - (badgeWidth / 2) - 16),
            y: '117',
            class: 'status-badge-text',
            fill: statusColors[item.status] || '#6b7280'
          });
          badgeText.textContent = item.status;
          card.appendChild(badgeText);

          const yearText = createSvgElement('text', { x: String(cardTextX), y: '120', class: 'card-year' });
          yearText.textContent = `Период: ${item.year}`;
          card.appendChild(yearText);

          card.addEventListener('click', function () {
            openObjectModal(item);
          });
          card.addEventListener('keydown', function (event) {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              openObjectModal(item);
            }
          });

          cardsContainer.appendChild(card);
        });
      }

      function renderFilters() {
        const categories = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.category))));
        const statuses = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.status))));
        renderFilterGroup(categoryGroup, categories, activeCategory, function (option) {
          activeCategory = option;
          renderFilters();
          applyResponsiveLayout();
        });
        renderFilterGroup(statusGroup, statuses, activeStatus, function (option) {
          activeStatus = option;
          renderFilters();
          applyResponsiveLayout();
        });
      }

      zones.forEach((zone) => {
        zone.addEventListener('click', function () {
          activate(zone);
        });
      });

      if (pageBackground) {
        pageBackground.addEventListener('click', function () {
          clearActiveZone();
        });
      }

      if (districtFilterHint) {
        districtFilterHint.addEventListener('click', function () {
          clearActiveZone();
        });
        districtFilterHint.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            clearActiveZone();
          }
        });
      }

      if (modalBackdrop) {
        modalBackdrop.addEventListener('click', function () {
          closeObjectModal();
        });
      }

      if (modalClose) {
        modalClose.addEventListener('click', function () {
          closeObjectModal();
        });
        modalClose.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            closeObjectModal();
          }
        });
      }

      presetButtons.forEach((button) => {
        const presetName = button.getAttribute('data-preset') || '';
        button.addEventListener('click', function () {
          applyLegendPreset(presetName);
          applyResponsiveLayout();
        });
        button.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            applyLegendPreset(presetName);
            applyResponsiveLayout();
          }
        });
      });

      toggles.forEach((toggle) => {
        toggle.addEventListener('click', function () {
          setToggleState(toggle, toggle.classList.contains('is-off'));
          activeLegendPreset = null;
          syncPresetButtons();
          applyResponsiveLayout();
        });
        toggle.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setToggleState(toggle, toggle.classList.contains('is-off'));
            activeLegendPreset = null;
            syncPresetButtons();
            applyResponsiveLayout();
          }
        });
      });

      applyLegendPreset(activeLegendPreset);
      updateDistrictFilter();
      syncPresetButtons();
      renderFilters();
      applyResponsiveLayout();
      window.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && activeModalObject) {
          closeObjectModal();
        }
      });
      window.addEventListener('resize', applyResponsiveLayout);
    })();
  ]]></script>
    """.strip()
    interaction_script = fix_js_string_literals(interaction_script)

    svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="100%" height="100%" preserveAspectRatio="xMidYMid meet">
  <defs>
    <filter id="shadow" x="-20%" y="-20%" width="140%" height="140%">
      <feDropShadow dx="0" dy="8" stdDeviation="12" flood-color="#7b6949" flood-opacity="0.12" />
    </filter>
    <clipPath id="region-clip">
      <path d="{region_path}" />
    </clipPath>
  </defs>
  <style>
    text {{
      font-family: "Noto Sans", "DejaVu Sans", "Arial", sans-serif;
      letter-spacing: 0.1px;
      text-rendering: geometricPrecision;
    }}
    .panel-bg, .legend-bg {{
      fill: rgba(255, 255, 255, 0.96);
      stroke: #d9d5cf;
      stroke-width: 1.4;
      filter: url(#shadow);
    }}
    .legend-bg {{
      fill: rgba(255, 255, 255, 0.94);
    }}
    .legend-title {{
      font-size: 22px;
      font-weight: 700;
      fill: #3f3118;
    }}
    .legend-item {{
      font-size: 12.5px;
      fill: #4a4032;
    }}
    .legend-note {{
      font-size: 11px;
      fill: #746b5f;
    }}
    .legend-mini-title {{
      font-size: 10px;
      font-weight: 700;
      letter-spacing: 0.7px;
      fill: #7a6550;
      text-transform: uppercase;
    }}
    .panel-title {{
      font-size: 24px;
      font-weight: 700;
      fill: #24303b;
    }}
    .panel-subtitle {{
      font-size: 12px;
      fill: #5b6774;
    }}
    .panel-footnote {{
      font-size: 10px;
      fill: #7a8794;
    }}
    .panel-section-title {{
      font-size: 12px;
      font-weight: 700;
      fill: #44515d;
      text-transform: uppercase;
      letter-spacing: 0.8px;
    }}
    .filter-info-bg {{
      fill: #f4f6f8;
      stroke: #d7dde3;
      stroke-width: 1;
    }}
    .filter-info-text {{
      font-size: 14px;
      font-weight: 600;
      fill: #2f3a44;
    }}
    .filter-clear {{
      font-size: 12px;
      fill: #0f6dce;
      text-anchor: end;
      cursor: pointer;
    }}
    .cards-counter {{
      font-size: 12px;
      font-weight: 700;
      fill: #697684;
      text-anchor: end;
    }}
    .filter-chip {{
      cursor: pointer;
    }}
    .filter-chip-bg {{
      fill: #f6f8fa;
      stroke: #d3dae2;
      stroke-width: 1;
    }}
    .cards-viewport-bg {{
      fill: rgba(245, 248, 251, 0.88);
      stroke: #d8e1e9;
      stroke-width: 1;
    }}
    .filter-chip.is-active .filter-chip-bg {{
      fill: #183b56;
      stroke: #183b56;
    }}
    .filter-chip-text {{
      font-size: 12px;
      font-weight: 600;
      fill: #31404e;
    }}
    .filter-chip.is-active .filter-chip-text {{
      fill: #ffffff;
      font-weight: 700;
    }}
    .card-bg {{
      fill: #ffffff;
      stroke: #d9e0e7;
      stroke-width: 1;
    }}
    .object-card {{
      cursor: pointer;
    }}
    .object-card:hover .card-bg,
    .object-card:focus-visible .card-bg {{
      fill: #fbfdff;
      stroke: #b9c9d8;
    }}
    .card-title {{
      font-size: 15px;
      font-weight: 700;
      fill: #22313f;
    }}
    .card-meta {{
      font-size: 11px;
      fill: #51606d;
    }}
    .card-meta.subtle {{
      fill: #6c7b89;
    }}
    .status-badge-text {{
      font-size: 10px;
      font-weight: 700;
      text-anchor: middle;
    }}
    .card-year {{
      font-size: 10px;
      font-weight: 700;
      fill: #5c6a77;
    }}
    .card-thumb-emblem {{
      font-size: 11px;
      font-weight: 700;
      text-anchor: middle;
      letter-spacing: 0.4px;
    }}
    .card-thumb-title {{
      font-size: 12px;
      font-weight: 700;
      fill: #ffffff;
      text-anchor: middle;
    }}
    .card-thumb-subtitle {{
      font-size: 10px;
      fill: rgba(255, 255, 255, 0.92);
      text-anchor: middle;
    }}
    .modal-backdrop {{
      fill: rgba(15, 23, 42, 0.42);
    }}
    .modal-surface {{
      fill: rgba(255, 255, 255, 0.985);
      stroke: #d7e0e8;
      stroke-width: 1.4;
      filter: url(#shadow);
    }}
    .modal-close-bg {{
      fill: #f3f6f9;
      stroke: rgba(123, 138, 154, 0.34);
      stroke-width: 1;
      cursor: pointer;
    }}
    .modal-close-icon {{
      fill: none;
      stroke: #53616e;
      stroke-width: 2.2;
      stroke-linecap: round;
    }}
    .modal-title {{
      font-size: 28px;
      font-weight: 800;
      fill: #1c2d3d;
    }}
    .modal-subtitle {{
      font-size: 13px;
      fill: #647384;
    }}
    .modal-section-title {{
      font-size: 10.5px;
      font-weight: 700;
      letter-spacing: 0.8px;
      fill: #7a6550;
      text-transform: uppercase;
    }}
    .modal-body {{
      font-size: 13px;
      fill: #3d4955;
    }}
    .modal-caption {{
      font-size: 11px;
      fill: #7c8793;
    }}
    .modal-value {{
      font-size: 14px;
      font-weight: 700;
      fill: #22313f;
    }}
    .modal-info-card {{
      fill: #f7fafc;
      stroke: #dce6ee;
      stroke-width: 1;
    }}
    .modal-chip-bg {{
      fill: #eef3f8;
      stroke: rgba(132, 150, 171, 0.28);
      stroke-width: 1;
    }}
    .modal-chip-text {{
      font-size: 11px;
      font-weight: 700;
      fill: #44515d;
      text-anchor: middle;
    }}
    .modal-progress-track {{
      fill: #e5edf4;
    }}
    .modal-progress-bar {{
      fill: #1c7ed6;
    }}
    .modal-progress-value {{
      font-size: 26px;
      font-weight: 800;
      fill: #1f3142;
      text-anchor: end;
    }}
    .modal-progress-note {{
      font-size: 12px;
      fill: #667585;
    }}
    .modal-stat-shell {{
      fill: #ffffff;
      stroke: #dbe4ec;
      stroke-width: 1;
    }}
    .modal-status-badge-text {{
      font-size: 11px;
      font-weight: 800;
      text-anchor: middle;
    }}
    .legend-toggle {{
      cursor: pointer;
    }}
    .legend-row-bg {{
      fill: rgba(246, 242, 235, 0.88);
      stroke: rgba(186, 174, 156, 0.42);
      stroke-width: 1;
      transition: fill 0.18s ease, opacity 0.18s ease, stroke 0.18s ease;
    }}
    .legend-toggle:hover .legend-row-bg,
    .legend-toggle:focus-visible .legend-row-bg {{
      fill: rgba(232, 223, 205, 0.96);
      stroke: rgba(162, 142, 110, 0.5);
    }}
    .legend-check {{
      fill: #fffdf8;
      stroke: #b7a78e;
      stroke-width: 1.2;
    }}
    .legend-check-mark {{
      fill: none;
      stroke: #2d7a3e;
      stroke-width: 2;
      stroke-linecap: round;
      stroke-linejoin: round;
    }}
    .legend-sample-text {{
      font-size: 10px;
      fill: #4a4032;
    }}
    .legend-sample-text.strong {{
      font-size: 10px;
      font-weight: 700;
      fill: rgba(93, 56, 8, 0.8);
    }}
    .legend-sample-text.water {{
      font-size: 10px;
      font-style: italic;
      fill: #2b7bbb;
    }}
    .legend-category-chip {{
      pointer-events: none;
    }}
    .legend-category-label {{
      font-size: 11px;
      fill: #63594d;
    }}
    .legend-preset {{
      cursor: pointer;
    }}
    .legend-preset-bg {{
      fill: #eef3f8;
      stroke: rgba(132, 150, 171, 0.34);
      stroke-width: 1;
      transition: fill 0.18s ease, stroke 0.18s ease;
    }}
    .legend-preset-text {{
      font-size: 11px;
      font-weight: 700;
      fill: #324657;
      text-anchor: middle;
    }}
    .legend-preset:hover .legend-preset-bg,
    .legend-preset:focus-visible .legend-preset-bg {{
      fill: #e4edf7;
      stroke: rgba(75, 110, 149, 0.44);
    }}
    .legend-preset.is-active .legend-preset-bg {{
      fill: #183b56;
      stroke: #183b56;
    }}
    .legend-preset.is-active .legend-preset-text {{
      fill: #ffffff;
    }}
    #legend-panel.is-compact .legend-title {{
      font-size: 20px;
    }}
    #legend-panel.is-compact .legend-note {{
      font-size: 10px;
    }}
    #legend-panel.is-compact .legend-item {{
      font-size: 11.5px;
    }}
    #legend-panel.is-compact .legend-preset-text {{
      font-size: 10.5px;
    }}
    .legend-toggle.is-off {{
      opacity: 0.52;
    }}
    .legend-toggle.is-off .legend-check-mark {{
      opacity: 0;
    }}
    .legend-toggle:focus-visible {{
      outline: none;
    }}
    .district-label {{
      font-size: 22px;
      font-weight: 700;
      fill: rgba(93, 56, 8, 0.72);
      text-anchor: middle;
      dominant-baseline: middle;
      paint-order: stroke;
      stroke: rgba(255, 248, 232, 0.72);
      stroke-width: 4.2;
      stroke-linejoin: round;
      pointer-events: none;
    }}
    .settlement-label {{
      fill: #2f3437;
      paint-order: stroke;
      stroke: rgba(255, 250, 242, 0.88);
      stroke-width: 3.2;
      stroke-linejoin: round;
      pointer-events: none;
    }}
    .size-15 {{
      font-size: 15px;
      font-weight: 700;
    }}
    .size-12 {{
      font-size: 12px;
      font-weight: 500;
    }}
    .river-label {{
      font-size: 14px;
      font-style: italic;
      fill: #2b7bbb;
      text-anchor: middle;
      dominant-baseline: middle;
      paint-order: stroke;
      stroke: rgba(244, 249, 255, 0.92);
      stroke-width: 3;
      pointer-events: none;
    }}
    .lake-label {{
      font-size: 15px;
      font-style: italic;
      fill: #1f628d;
      text-anchor: middle;
      dominant-baseline: middle;
      paint-order: stroke;
      stroke: rgba(246, 251, 255, 0.9);
      stroke-width: 3;
      pointer-events: none;
    }}
    .district-zone {{
      cursor: pointer;
      pointer-events: fill;
      transition: stroke 0.16s ease, stroke-width 0.16s ease;
      vector-effect: non-scaling-stroke;
    }}
    .district-zone:hover {{
      stroke: #5f3a13;
      stroke-opacity: 0.48;
      stroke-width: 4.4;
    }}
    .district-chart-slot {{
      pointer-events: none;
      transform-box: fill-box;
      transform-origin: center;
      transition: opacity 0.16s ease;
    }}
    .district-chart-base {{
      fill: rgba(255, 255, 255, 0.82);
      stroke: rgba(120, 108, 88, 0.22);
      stroke-width: 1.2;
    }}
    .district-chart-segment {{
      opacity: 0.96;
    }}
    .district-chart-core {{
      fill: rgba(255, 255, 255, 0.96);
      stroke: rgba(96, 82, 60, 0.12);
      stroke-width: 0.9;
    }}
    .district-chart-total {{
      font-size: 12px;
      font-weight: 800;
      fill: #24303b;
      text-anchor: middle;
      dominant-baseline: middle;
    }}
    .district-chart-slot.is-empty .district-chart-base {{
      fill: rgba(255, 255, 255, 0.62);
      stroke: rgba(148, 140, 126, 0.18);
    }}
    .district-chart-slot.is-empty .district-chart-total {{
      fill: #8a96a3;
    }}
    .district-chart-slot.is-muted {{
      opacity: 0.28;
    }}
    .active-district-outline {{
      stroke: #8b1e1e;
      stroke-opacity: 1;
      stroke-width: 5;
      stroke-linecap: round;
      stroke-linejoin: round;
      vector-effect: non-scaling-stroke;
      pointer-events: none;
    }}
    .relief-line {{
      pointer-events: none;
      vector-effect: non-scaling-stroke;
    }}
    .is-hidden {{
      display: none;
    }}
    .settlement-city, .settlement-town, .settlement-village, .settlement-hamlet, .settlement-default {{
      fill: #2f3437;
      stroke: rgba(255, 249, 240, 0.9);
      stroke-width: 1.2;
      pointer-events: none;
    }}
  </style>
  <rect id="page-background" width="{width}" height="{height}" fill="#ffffff" />
  {left_panel}
  <g id="map-stage">
    <g id="layer-region">
      <path d="{region_path}" fill="#f7e8c3" stroke="none" fill-rule="evenodd" />
    </g>
    <g clip-path="url(#region-clip)">
      <g id="layer-relief">
        {"".join(relief_paths)}
      </g>
      <g id="layer-districts">
        {"".join(district_paths)}
      </g>
      <g id="layer-waters">
        {"".join(water_paths)}
      </g>
      <g id="layer-waterways">
        {"".join(waterway_paths)}
      </g>
    </g>
    {region_outline_path}
    {active_district_outline}
    <g id="layer-district-charts">
      {"".join(district_chart_slots)}
    </g>
    <g id="layer-district-labels">
      {"".join(district_labels)}
    </g>
    <g id="layer-water-labels">
      {"".join(water_labels)}
    </g>
    <g id="layer-river-labels">
      {"".join(river_labels)}
    </g>
    <g id="layer-settlement-points">
      {"".join(settlement_points)}
    </g>
    <g id="layer-settlement-labels">
      {"".join(settlement_labels)}
    </g>
    <g id="layer-hit-zones" aria-label="РљР»РёРєР°Р±РµР»СЊРЅС‹Рµ СЂР°Р№РѕРЅС‹ Рё РіРѕСЂРѕРґСЃРєРѕР№ РѕРєСЂСѓРі">
      {"".join(district_overlays)}
    </g>
  </g>
  {legend}
  {object_modal}
  {interaction_script}
</svg>
"""
    output_path.write_text(svg, encoding="utf-8")


def escape_xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate an SVG map of the Jewish Autonomous Oblast from OpenStreetMap data."
    )
    parser.add_argument("--output", type=Path, default=Path("eao_snapshot.svg"), help="Path to the generated SVG file.")
    parser.add_argument("--cache", type=Path, default=Path("cache/eao_osm.json"), help="Path to the cached OSM JSON payload.")
    parser.add_argument("--width", type=int, default=1920, help="SVG width.")
    parser.add_argument("--height", type=int, default=1080, help="SVG height.")
    args = parser.parse_args()

    data = load_osm_data(args.cache)
    nodes, ways, relations = parse_osm(data)
    region, districts, settlements, waterways, waters = build_shapes(nodes, ways, relations)
    render_svg(region, districts, settlements, waterways, waters, args.width, args.height, args.output)

    print(f"SVG generated: {args.output.resolve()}")
    print(f"Cache: {args.cache.resolve()}")
    print(
        f"Districts: {len(districts)}, settlements: {len(settlements)}, waterways: {len(waterways)}, water bodies: {len(waters)}"
    )


if __name__ == "__main__":
    main()
