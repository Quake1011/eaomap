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
OVERPASS_QUERY_VERSION = 2

OVERPASS_QUERY = f"""
[out:json][timeout:300];
rel({REGION_RELATION_ID})->.region;
.region map_to_area->.regionArea;
(
  .region;
  rel(area.regionArea)["boundary"="administrative"]["admin_level"="6"];
  node(area.regionArea)["place"~"city|town|village|hamlet"]["name"];
  way(area.regionArea)["highway"~"motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|track"];
  way(area.regionArea)["railway"~"rail|narrow_gauge|light_rail"];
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


def build_demo_photo_manifest(
    item_id: str,
    item_name: str,
    locality: str,
    category: str,
    stage: str,
    year: str,
    month_index: int,
) -> list[dict[str, str]]:
    scene_titles = {
        "Образование": ["Общий вид", "Ход работ", "Учебные помещения"],
        "Здравоохранение": ["Фасад объекта", "Диагностический блок", "Внутренние помещения"],
        "ЖКХ": ["Инженерный узел", "Монтажные работы", "Контрольный осмотр"],
        "Культура": ["Общий вид", "Зал и сцена", "Интерьер объекта"],
    }
    scenes = scene_titles.get(category, ["Общий вид", "Ход работ", "Контрольный осмотр"])
    try:
        base_year = int(year)
    except (TypeError, ValueError):
        base_year = 2026

    seed = urllib.parse.quote(item_id, safe="")
    photos: list[dict[str, str]] = []
    for index, scene in enumerate(scenes):
        month = ((month_index + (index * 2)) % 12) + 1
        day = 8 + (index * 7)
        photos.append(
            {
                "src": f"https://picsum.photos/seed/{seed}-{index + 1}/1280/860",
                "alt": f"{item_name} — {scene}",
                "caption": f"{scene} · {locality}",
                "updated_at": f"{day:02d}.{month:02d}.{base_year}",
                "stage": stage,
            }
        )
    return photos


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
    budget_base = {"Образование": 48, "Здравоохранение": 72, "ЖКХ": 58, "Культура": 36}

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
        budget_value = budget_base.get(category, 42) + ((index % 9) * 6) + (((index // 9) % 5) * 4)
        photos = build_demo_photo_manifest(
            item_id=f"repair-{index + 1}",
            item_name=str(item.get("name", "")),
            locality=locality,
            category=category,
            stage=stage,
            year=year,
            month_index=month_index,
        )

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
                "budget": f"{budget_value} млн ₽",
                "risk": (
                    "Риски минимальны, график подтвержден подрядчиком."
                    if status in {"В работе", "Завершен"}
                    else "Есть зависимость от корректировки графика и подтверждения финансирования."
                ),
                "tags": tags,
                "photos": photos,
            }
        )
        enriched.append(enriched_item)

    return enriched


def expand_demo_repair_objects(
    base_items: list[dict[str, object]], target_count: int = 144
) -> list[dict[str, object]]:
    items = [dict(item) for item in base_items]
    if len(items) >= target_count:
        return items

    district_localities = [
        ("городской округ Биробиджан", ["Биробиджан"]),
        ("Биробиджанский район", ["Валдгейм", "Птичник", "Найфельд", "Дубовое"]),
        ("Ленинский район", ["Ленинское", "Бабстово", "Кукелево"]),
        ("Облученский район", ["Облучье", "Теплоозерск", "Хинганск"]),
        ("Октябрьский район", ["Амурзет", "Полевое"]),
        ("Смидовичский район", ["Смидович", "Николаевка", "Волочаевка-1"]),
    ]
    category_templates = {
        "Образование": {
            "names": [
                "Школа",
                "Детский сад",
                "Лицей",
                "Школьный корпус",
                "Центр образования",
            ],
            "stages": [
                "Подготовка сметы",
                "Фасад и инженерные сети",
                "Замена кровли",
                "Внутренние помещения",
                "Благоустройство территории",
            ],
            "suffix": "корпус",
        },
        "Здравоохранение": {
            "names": [
                "Поликлиника",
                "ФАП",
                "Районная больница",
                "Амбулатория",
                "Диагностический центр",
            ],
            "stages": [
                "Приемное отделение",
                "Диагностический блок",
                "Инженерные сети",
                "Поликлиническое крыло",
                "Капитальный ремонт палат",
            ],
            "suffix": "блок",
        },
        "ЖКХ": {
            "names": [
                "Котельная",
                "Теплотрасса",
                "Водозаборный узел",
                "Станция водоподготовки",
                "Насосная станция",
            ],
            "stages": [
                "Модернизация оборудования",
                "Замена участка магистрали",
                "Инженерный контур",
                "Подготовка к отопительному сезону",
                "Пусконаладочный этап",
            ],
            "suffix": "очередь",
        },
        "Культура": {
            "names": [
                "Дом культуры",
                "Библиотека",
                "Сельский клуб",
                "Центр творчества",
                "Музейный корпус",
            ],
            "stages": [
                "Сцена и зрительный зал",
                "Кровля и фасад",
                "Фойе и входная группа",
                "Капитальный ремонт помещений",
                "Свет и акустика",
            ],
            "suffix": "этап",
        },
    }
    categories = list(category_templates.keys())
    status_cycle = ["В работе", "В работе", "План", "В работе", "План", "Завершен", "В работе", "Пауза"]
    years_by_status = {"В работе": "2026", "План": "2026", "Завершен": "2025", "Пауза": "2026"}

    generated_index = 0
    while len(items) < target_count:
        district_index = generated_index % len(district_localities)
        round_index = generated_index // len(district_localities)
        district_name, localities = district_localities[district_index]
        locality = localities[round_index % len(localities)]
        category = categories[(generated_index + round_index) % len(categories)]
        template = category_templates[category]
        name_root = template["names"][(generated_index // 2 + round_index) % len(template["names"])]
        stage = template["stages"][(generated_index + len(base_items)) % len(template["stages"])]
        status = status_cycle[(generated_index + len(base_items)) % len(status_cycle)]
        serial = (round_index % 9) + 1

        if category == "Образование":
            object_name = f"{name_root} {locality} № {serial}"
        else:
            object_name = f"{name_root} {locality}, {template['suffix']} {serial}"

        items.append(
            {
                "name": object_name,
                "category": category,
                "district": district_name,
                "locality": locality,
                "status": status,
                "year": years_by_status[status],
                "stage": stage,
            }
        )
        generated_index += 1

    return items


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
        cached = json.loads(cache_path.read_text(encoding="utf-8"))
        if cached.get("_query_version") == OVERPASS_QUERY_VERSION:
            return cached

    data = fetch_overpass(OVERPASS_QUERY)
    data["_query_version"] = OVERPASS_QUERY_VERSION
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


def classify_transportway(tags: dict[str, str]) -> str | None:
    railway_type = tags.get("railway", "")
    if railway_type in {"rail", "narrow_gauge", "light_rail"}:
        return "rail"

    highway_type = tags.get("highway", "")
    if highway_type in {"motorway", "trunk"}:
        return "motorway"
    if highway_type == "primary":
        return "primary"
    if highway_type in {"secondary", "tertiary"}:
        return "secondary"
    if highway_type in {"unclassified", "residential", "living_street"}:
        return "local"
    if highway_type == "track":
        return "track"
    return None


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
) -> tuple[
    PolygonShape,
    list[PolygonShape],
    list[Settlement],
    list[PolylineShape],
    list[PolylineShape],
    list[PolygonShape],
]:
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

    transportways: list[PolylineShape] = []
    for way in ways.values():
        transport_type = classify_transportway(way.tags)
        if not transport_type:
            continue
        points = nodes_to_coords(way.node_ids, nodes)
        if len(points) < 2:
            continue
        if polyline_length(points) < 0.01:
            continue
        transportways.append(
            PolylineShape(
                name=way.tags.get("name:ru") or way.tags.get("name") or way.tags.get("ref") or "",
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
    transportways.sort(
        key=lambda item: (
            {"motorway": 0, "primary": 1, "secondary": 2, "local": 3, "track": 4, "rail": 5}.get(
                classify_transportway(item.tags) or "",
                6,
            ),
            -(polyline_length(item.points)),
            item.name,
        )
    )
    waters.sort(key=lambda item: item.name)
    return region, districts, settlements, waterways, transportways, waters


def render_svg(
    region: PolygonShape,
    districts: list[PolygonShape],
    settlements: list[Settlement],
    waterways: list[PolylineShape],
    transportways: list[PolylineShape],
    waters: list[PolygonShape],
    width: int,
    height: int,
    output_path: Path,
) -> None:
    outer_margin = 10
    panel_gap = 14
    panel_width = 396
    panel_inner_width = panel_width - 44
    legend_width = 404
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
    transportway_projected: list[PolylineShape] = [
        PolylineShape(
            name=transportway.name,
            points=simplify_points(project_points(transportway.points), 1.2),
            tags=transportway.tags,
        )
        for transportway in transportways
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
    district_border_paths = []
    district_overlays = []
    for index, (district, color) in enumerate(district_projected):
        path = " ".join(svg_path_from_ring(ring) for ring in district.outers + district.inners)
        district_paths.append(
            f'<path d="{path}" fill="{color}" fill-opacity="0.40" stroke="none" fill-rule="evenodd" />'
        )
        district_border_paths.append(
            f'<path d="{path}" fill="none" stroke="#ffffff" stroke-width="2.2" stroke-linejoin="round" fill-rule="evenodd" />'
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

    road_casing_paths: list[str] = []
    road_fill_paths: list[str] = []
    rail_paths: list[str] = []
    for transportway in transportway_projected:
        if len(transportway.points) < 2:
            continue
        transport_type = classify_transportway(transportway.tags)
        if not transport_type:
            continue
        path_data = svg_path_from_polyline(transportway.points)
        if transport_type == "rail":
            rail_paths.append(
                f'<path d="{path_data}" class="rail-line" fill="none" stroke="#6a5d4d" stroke-opacity="0.7" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" />'
            )
            continue

        style = {
            "motorway": {
                "casing": ("#fff7e6", 4.9, 0.88),
                "fill": ("#d97706", 2.7, 0.74),
            },
            "primary": {
                "casing": ("#fff7ef", 4.1, 0.84),
                "fill": ("#c9821f", 2.2, 0.65),
            },
            "secondary": {
                "casing": ("#fff8f0", 3.1, 0.72),
                "fill": ("#d4a163", 1.55, 0.56),
            },
            "local": {
                "casing": ("#ffffff", 2.2, 0.48),
                "fill": ("#d1bea4", 0.92, 0.46),
            },
            "track": {
                "casing": ("#fff7ed", 1.8, 0.3),
                "fill": ("#b78d5d", 0.86, 0.38),
            },
        }.get(transport_type)
        if not style:
            continue
        casing_color, casing_width, casing_opacity = style["casing"]
        fill_color, fill_width, fill_opacity = style["fill"]
        dash_attrs = ' stroke-dasharray="5 4"' if transport_type == "track" else ""
        road_casing_paths.append(
            f'<path d="{path_data}" fill="none" stroke="{casing_color}" stroke-opacity="{casing_opacity:.2f}" stroke-width="{casing_width:.2f}" stroke-linecap="round" stroke-linejoin="round"{dash_attrs} />'
        )
        road_fill_paths.append(
            f'<path d="{path_data}" fill="none" stroke="{fill_color}" stroke-opacity="{fill_opacity:.2f}" stroke-width="{fill_width:.2f}" stroke-linecap="round" stroke-linejoin="round"{dash_attrs} />'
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
    repair_objects = expand_demo_repair_objects(normalize_strings(repair_objects), target_count=144)
    repair_objects = normalize_strings(enrich_repair_objects(repair_objects))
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
                "layer-districts,layer-district-borders,layer-hit-zones,layer-active-district",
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
                "layer-roads",
                "Дороги, трассы и просёлки",
                '<g><line x1="-12" y1="0" x2="12" y2="0" stroke="#fff7ef" stroke-width="4.6" stroke-linecap="round" /><line x1="-12" y1="0" x2="12" y2="0" stroke="#c9821f" stroke-width="2.1" stroke-linecap="round" /></g>',
            ),
            (
                "layer-railways",
                "Железнодорожные линии",
                '<line x1="-12" y1="0" x2="12" y2="0" stroke="#6a5d4d" stroke-width="1.8" stroke-dasharray="4 3" stroke-linecap="round" />',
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
            ("districts", "Районы"),
            ("transport", "Транспорт"),
            ("terrain", "Рельеф"),
            ("hydro", "Гидро"),
            ("settlements", "Поселения"),
            ("labels", "Подписи"),
            ("minimal", "Минимум"),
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
    legend_x = width - legend_width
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
      <g class="legend-toggle" data-index="{index}" data-targets="{targets}" data-label="{escape_xml(label)}" transform="translate({cell_x} {cell_y})" tabindex="0" role="switch" aria-checked="true">
        <rect x="0" y="0" width="{legend_cell_width}" height="{legend_cell_height}" rx="12" class="legend-row-bg" />
        <rect x="9" y="11" width="12" height="12" rx="3" class="legend-check" />
        <path d="M 12 17 L 14.8 19.8 L 19.5 14" class="legend-check-mark" />
        <g transform="translate(33 18)" class="legend-swatch">{sample}</g>
        <g class="legend-label-group">{"".join(label_markup)}</g>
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
    <g id="left-panel" transform="translate(0 0)">
      <rect id="left-panel-surface" x="0" y="0" width="{panel_width}" height="{height}" rx="22" class="panel-bg" />
      <text x="22" y="34" class="panel-title">Р¤РёР»СЊС‚СЂС‹ РѕР±СЉРµРєС‚РѕРІ</text>
      <text x="22" y="56" class="panel-subtitle">Р’С‹Р±РѕСЂ СЂР°Р№РѕРЅР° РЅР° РєР°СЂС‚Рµ</text>
      <text x="22" y="72" class="panel-subtitle">СЃСЂР°Р·Сѓ РѕР±РЅРѕРІР»СЏРµС‚ РєР°СЂС‚РѕС‡РєРё.</text>
      <g id="section-category" transform="translate(22 96)">
        <g id="section-category-header" class="panel-section-header" tabindex="0" role="button" aria-expanded="false">
          <rect id="section-category-header-bg" x="0" y="0" width="{panel_inner_width}" height="34" rx="12" class="panel-section-header-bg" />
          <text x="14" y="21" class="panel-section-title">РљР°С‚РµРіРѕСЂРёСЏ</text>
          <text id="section-category-summary" x="{panel_inner_width - 36}" y="21" class="panel-section-summary">Р’СЃРµ</text>
          <path id="section-category-chevron" d="M 0 0 L 6 6 L 12 0" transform="translate({panel_inner_width - 20} 14)" class="panel-section-chevron" />
        </g>
        <g id="section-category-body" transform="translate(0 44)">
          <g id="filter-category-group"></g>
        </g>
      </g>
      <g id="section-status" transform="translate(22 152)">
        <g id="section-status-header" class="panel-section-header" tabindex="0" role="button" aria-expanded="false">
          <rect id="section-status-header-bg" x="0" y="0" width="{panel_inner_width}" height="34" rx="12" class="panel-section-header-bg" />
          <text x="14" y="21" class="panel-section-title">РЎС‚Р°С‚СѓСЃ</text>
          <text id="section-status-summary" x="{panel_inner_width - 36}" y="21" class="panel-section-summary">Р’СЃРµ</text>
          <path id="section-status-chevron" d="M 0 0 L 6 6 L 12 0" transform="translate({panel_inner_width - 20} 14)" class="panel-section-chevron" />
        </g>
        <g id="section-status-body" transform="translate(0 44)">
          <g id="filter-status-group"></g>
        </g>
      </g>
      <g id="section-district" transform="translate(22 208)">
        <g id="section-district-header" class="panel-section-header" tabindex="0" role="button" aria-expanded="true">
          <rect id="section-district-header-bg" x="0" y="0" width="{panel_inner_width}" height="34" rx="12" class="panel-section-header-bg" />
          <text x="14" y="21" class="panel-section-title">Р Р°Р№РѕРЅ</text>
          <text id="section-district-summary" x="{panel_inner_width - 36}" y="21" class="panel-section-summary">Р’СЃРµ СЂР°Р№РѕРЅС‹</text>
          <path id="section-district-chevron" d="M 0 0 L 6 6 L 12 0" transform="translate({panel_inner_width - 20} 14)" class="panel-section-chevron" />
        </g>
        <g id="section-district-body" transform="translate(0 44)">
          <rect x="0" y="0" width="{panel_inner_width}" height="46" rx="12" class="filter-info-bg" />
          <text id="district-filter-label" x="14" y="28" class="filter-info-text">Р’СЃРµ СЂР°Р№РѕРЅС‹</text>
          <text id="district-filter-hint" x="{panel_width - 66}" y="28" class="filter-clear" tabindex="0" role="button">СЃРЅСЏС‚СЊ</text>
        </g>
      </g>
      <g id="section-cards" transform="translate(22 300)">
        <text x="0" y="0" class="panel-section-title">Р РµРµСЃС‚СЂ РѕР±СЉРµРєС‚РѕРІ</text>
        <text id="cards-counter" x="{panel_width - 44}" y="0" class="cards-counter">0</text>
        <rect id="cards-viewport-bg" x="0" y="30" width="{panel_inner_width}" height="420" rx="18" class="cards-viewport-bg" />
        <g id="cards-scroll-viewport" transform="translate(8 42)" clip-path="url(#cards-viewport-clip)">
          <g id="cards-container"></g>
        </g>
        <g id="cards-scrollbar" transform="translate({panel_inner_width - 12} 42)">
          <rect id="cards-scroll-track" x="0" y="0" width="6" height="396" rx="3" class="cards-scroll-track" />
          <rect id="cards-scroll-thumb" x="-1" y="0" width="8" height="72" rx="4" class="cards-scroll-thumb" />
        </g>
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
          <rect id="object-modal-close-bg" x="0" y="0" width="40" height="40" rx="14" class="modal-close-bg" />
          <path id="object-modal-close-icon" d="M 13 13 L 27 27 M 27 13 L 13 27" class="modal-close-icon" />
        </g>
      </g>
    </g>
    """.strip()
    object_modal = fix_xml_text_nodes(object_modal)

    cookie_banner = """
    <g id="cookie-banner" class="is-hidden" aria-hidden="true">
      <g id="cookie-banner-window" transform="translate(0 0)">
        <rect id="cookie-banner-surface" x="0" y="0" width="520" height="112" rx="22" class="cookie-banner-bg" />
        <text id="cookie-banner-title" x="18" y="26" class="cookie-banner-title">Cookies и настройки интерфейса</text>
        <text id="cookie-banner-copy" x="18" y="48" class="cookie-banner-copy">Разрешите cookies для сохранения фильтров, района и слоёв карты.</text>
        <text id="cookie-banner-note" x="18" y="64" class="cookie-banner-note">Без согласия останутся только обязательные параметры интерфейса.</text>
        <g id="cookie-accept" transform="translate(18 76)" tabindex="0" role="button" aria-label="Разрешить cookies и сохранять параметры интерфейса">
          <rect id="cookie-accept-bg" x="0" y="0" width="218" height="28" rx="14" class="cookie-button-primary-bg" />
          <text id="cookie-accept-text" x="109" y="18" class="cookie-button-primary-text">Разрешить cookies</text>
        </g>
        <g id="cookie-essential" transform="translate(248 76)" tabindex="0" role="button" aria-label="Использовать только обязательные cookies">
          <rect id="cookie-essential-bg" x="0" y="0" width="254" height="28" rx="14" class="cookie-button-secondary-bg" />
          <text id="cookie-essential-text" x="127" y="18" class="cookie-button-secondary-text">Только обязательные</text>
        </g>
      </g>
    </g>
    """.strip()
    cookie_banner = fix_xml_text_nodes(cookie_banner)

    interaction_script = """
  <script><![CDATA[
    (function () {
      const svgNs = 'http://www.w3.org/2000/svg';
      const svgRoot = document.documentElement;
      const viewBox = svgRoot && svgRoot.viewBox ? svgRoot.viewBox.baseVal : null;
      const baseCanvasWidth = Number(viewBox ? viewBox.width : 1920) || 1920;
      const baseCanvasHeight = Number(viewBox ? viewBox.height : 1080) || 1080;
      const baseCanvasAspect = baseCanvasWidth / baseCanvasHeight;
      const zones = Array.from(document.querySelectorAll('.district-zone'));
      const toggles = Array.from(document.querySelectorAll('.legend-toggle'));
      const districtChartSlots = Array.from(document.querySelectorAll('.district-chart-slot'));
      const pageBackground = document.getElementById('page-background');
      const leftPanel = document.getElementById('left-panel');
      const mapStage = document.getElementById('map-stage');
      const activeDistrictOutline = document.getElementById('active-district-outline');
      const districtFilterLabel = document.getElementById('district-filter-label');
      const districtFilterHint = document.getElementById('district-filter-hint');
      const categoryGroup = document.getElementById('filter-category-group');
      const statusGroup = document.getElementById('filter-status-group');
      const leftPanelSurface = document.getElementById('left-panel-surface');
      const sectionCategory = document.getElementById('section-category');
      const sectionCategoryHeader = document.getElementById('section-category-header');
      const sectionCategoryHeaderBg = document.getElementById('section-category-header-bg');
      const sectionCategorySummary = document.getElementById('section-category-summary');
      const sectionCategoryChevron = document.getElementById('section-category-chevron');
      const sectionCategoryBody = document.getElementById('section-category-body');
      const sectionStatus = document.getElementById('section-status');
      const sectionStatusHeader = document.getElementById('section-status-header');
      const sectionStatusHeaderBg = document.getElementById('section-status-header-bg');
      const sectionStatusSummary = document.getElementById('section-status-summary');
      const sectionStatusChevron = document.getElementById('section-status-chevron');
      const sectionStatusBody = document.getElementById('section-status-body');
      const sectionDistrict = document.getElementById('section-district');
      const sectionDistrictHeader = document.getElementById('section-district-header');
      const sectionDistrictHeaderBg = document.getElementById('section-district-header-bg');
      const sectionDistrictSummary = document.getElementById('section-district-summary');
      const sectionDistrictChevron = document.getElementById('section-district-chevron');
      const sectionDistrictBody = document.getElementById('section-district-body');
      const sectionCards = document.getElementById('section-cards');
      const cardsViewportBg = document.getElementById('cards-viewport-bg');
      const cardsViewportClipRect = document.getElementById('cards-viewport-clip-rect');
      const cardsScrollViewport = document.getElementById('cards-scroll-viewport');
      const cardsContainer = document.getElementById('cards-container');
      const cardsScrollbar = document.getElementById('cards-scrollbar');
      const cardsScrollTrack = document.getElementById('cards-scroll-track');
      const cardsScrollThumb = document.getElementById('cards-scroll-thumb');
      const cardsCounter = document.getElementById('cards-counter');
      const modalGroup = document.getElementById('object-modal');
      const modalBackdrop = document.getElementById('object-modal-backdrop');
      const modalWindow = document.getElementById('object-modal-window');
      const modalSurface = document.getElementById('object-modal-surface');
      const modalContent = document.getElementById('object-modal-content');
      const modalClose = document.getElementById('object-modal-close');
      const modalCloseBg = document.getElementById('object-modal-close-bg');
      const modalCloseIcon = document.getElementById('object-modal-close-icon');
      const cookieBanner = document.getElementById('cookie-banner');
      const cookieBannerWindow = document.getElementById('cookie-banner-window');
      const cookieBannerSurface = document.getElementById('cookie-banner-surface');
      const cookieBannerTitle = document.getElementById('cookie-banner-title');
      const cookieBannerCopy = document.getElementById('cookie-banner-copy');
      const cookieBannerNote = document.getElementById('cookie-banner-note');
      const cookieAcceptButton = document.getElementById('cookie-accept');
      const cookieEssentialButton = document.getElementById('cookie-essential');
      const cookieAcceptBg = document.getElementById('cookie-accept-bg');
      const cookieEssentialBg = document.getElementById('cookie-essential-bg');
      const cookieAcceptText = document.getElementById('cookie-accept-text');
      const cookieEssentialText = document.getElementById('cookie-essential-text');
      const legendPanel = document.getElementById('legend-panel');
      const legendSurface = document.getElementById('legend-surface');
      const legendTitle = document.getElementById('legend-title');
      const legendNote = document.getElementById('legend-note');
      const legendPresetsTitle = document.getElementById('legend-presets-title');
      const legendPresets = document.getElementById('legend-presets');
      const legendChartKey = document.getElementById('legend-chart-key');
      const presetButtons = Array.from(document.querySelectorAll('.legend-preset'));
      const legendCategoryChips = Array.from(document.querySelectorAll('.legend-category-chip'));
      const chartsLegendToggle = toggles.find((toggle) => (toggle.getAttribute('data-targets') || '').includes('legend-chart-key')) || null;
      const registryNode = document.getElementById('repair-registry-data');
      const repairObjects = JSON.parse((registryNode ? registryNode.textContent : '[]') || '[]');
      const basePanelHeight = Number(leftPanelSurface ? leftPanelSurface.getAttribute('height') : '1080') || 1080;
      const basePanelWidth = Number(leftPanelSurface ? leftPanelSurface.getAttribute('width') : '396') || 396;
      const districtFilterBg = sectionDistrict ? sectionDistrict.querySelector('.filter-info-bg') : null;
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
        full: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12],
        analytics: [0, 2, 3, 4, 5, 7, 9],
        districts: [0, 2, 3, 4],
        transport: [0, 2, 5, 6, 11],
        terrain: [0, 1, 2, 5, 7, 9],
        hydro: [0, 1, 7, 8, 9, 10],
        settlements: [0, 2, 5, 11, 12],
        labels: [0, 3, 8, 10, 12],
        minimal: [0, 2, 4, 5]
      };
      const consentCookieName = 'eaomap_cookie_consent';
      const prefsCookieName = 'eaomap_interface_prefs';
      const storagePrefix = 'eaomap::';
      let activeCategory = 'Все';
      let activeStatus = 'Все';
      let activeDistrict = null;
      let activeLegendPreset = 'full';
      let activeModalObject = null;
      let activeModalPhotoIndex = 0;
      let currentCategoryOptionsCount = 0;
      let currentStatusOptionsCount = 0;
      let modalWidth = 820;
      let modalHeight = 620;
      let visibleCardLimit = 3;
      let cardsPanelHeight = 420;
      let activeCanvasWidth = baseCanvasWidth;
      let activeCanvasHeight = baseCanvasHeight;
      let activePanelHeight = basePanelHeight;
      let activePanelWidth = basePanelWidth;
      let activePanelInnerWidth = basePanelWidth - 44;
      let activeLegendWidth = Number(legendSurface ? legendSurface.getAttribute('width') : '404') || 404;
      let activeLegendHeight = Number(legendSurface ? legendSurface.getAttribute('height') : '720') || 720;
      let activeCardsViewportWidth = Math.max(180, activePanelInnerWidth - 28);
      let cardsViewportHeight = Math.max(120, cardsPanelHeight - 24);
      let cardsScrollTop = 0;
      let cardsScrollMax = 0;
      let cardsContentHeight = 0;
      let isDraggingCardsScroll = false;
      let cardsDragOffset = 0;
      let cookieConsentMode = null;
      let restoredToggleStates = null;
      let sectionExpandedState = {
        category: false,
        status: false,
        district: true
      };

      function syncActiveDistrictOutline() {
        if (!activeDistrictOutline) {
          return;
        }
        if (!activeDistrict) {
          activeDistrictOutline.setAttribute('d', '');
          return;
        }
        const zone = zones.find(function (entry) {
          return (entry.getAttribute('data-name') || '') === activeDistrict;
        });
        activeDistrictOutline.setAttribute('d', zone ? (zone.getAttribute('d') || '') : '');
      }

      function activate(zone) {
        activeDistrict = zone ? zone.getAttribute('data-name') : null;
        syncActiveDistrictOutline();
        cardsScrollTop = 0;
        updateDistrictFilter();
        renderCards();
        persistInterfacePrefs();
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

      function getCookie(name) {
        const prefix = `${name}=`;
        const fromCookie = document.cookie
          .split(';')
          .map((part) => part.trim())
          .filter(Boolean)
          .reduce(function (found, part) {
            if (found !== null || !part.startsWith(prefix)) {
              return found;
            }
            try {
              return decodeURIComponent(part.slice(prefix.length));
            } catch (_error) {
              return part.slice(prefix.length);
            }
          }, null);
        if (fromCookie !== null) {
          return fromCookie;
        }
        try {
          return window.localStorage.getItem(`${storagePrefix}${name}`);
        } catch (_error) {
          return null;
        }
      }

      function setCookie(name, value, days) {
        const expires = new Date(Date.now() + (days * 24 * 60 * 60 * 1000)).toUTCString();
        document.cookie = `${name}=${encodeURIComponent(String(value))}; expires=${expires}; path=/; SameSite=Lax`;
        try {
          window.localStorage.setItem(`${storagePrefix}${name}`, String(value));
        } catch (_error) {
          // ignore storage failures
        }
      }

      function deleteCookie(name) {
        document.cookie = `${name}=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/; SameSite=Lax`;
        try {
          window.localStorage.removeItem(`${storagePrefix}${name}`);
        } catch (_error) {
          // ignore storage failures
        }
      }

      function currentInterfacePrefs() {
        return {
          category: activeCategory,
          status: activeStatus,
          district: activeDistrict,
          legendPreset: activeLegendPreset,
          panelSections: sectionExpandedState,
          toggleStates: toggles.map(function (toggle) {
            return !toggle.classList.contains('is-off');
          })
        };
      }

      function persistInterfacePrefs() {
        if (cookieConsentMode !== 'accepted') {
          return;
        }
        setCookie(prefsCookieName, JSON.stringify(currentInterfacePrefs()), 180);
      }

      function restoreInterfacePrefs() {
        const consentValue = getCookie(consentCookieName);
        if (consentValue === 'accepted' || consentValue === 'essential') {
          cookieConsentMode = consentValue;
        }
        if (cookieConsentMode !== 'accepted') {
          restoredToggleStates = null;
          return;
        }

        const rawPrefs = getCookie(prefsCookieName);
        if (!rawPrefs) {
          return;
        }

        try {
          const parsed = JSON.parse(rawPrefs);
          const categories = new Set(['Все'].concat(Array.from(new Set(repairObjects.map(function (item) { return item.category; })))));
          const statuses = new Set(['Все'].concat(Array.from(new Set(repairObjects.map(function (item) { return item.status; })))));
          if (parsed && categories.has(parsed.category)) {
            activeCategory = parsed.category;
          }
          if (parsed && statuses.has(parsed.status)) {
            activeStatus = parsed.status;
          }
          if (parsed && typeof parsed.district === 'string' && parsed.district.length) {
            activeDistrict = parsed.district;
          } else if (parsed && parsed.district === null) {
            activeDistrict = null;
          }
          if (parsed && typeof parsed.legendPreset === 'string' && Object.prototype.hasOwnProperty.call(presetDefinitions, parsed.legendPreset)) {
            activeLegendPreset = parsed.legendPreset;
            restoredToggleStates = null;
          } else if (parsed && parsed.legendPreset === null && Array.isArray(parsed.toggleStates)) {
            activeLegendPreset = null;
            restoredToggleStates = parsed.toggleStates.map(Boolean);
          }
          if (parsed && parsed.panelSections && typeof parsed.panelSections === 'object') {
            sectionExpandedState = {
              category: parsed.panelSections.category === true,
              status: parsed.panelSections.status === true,
              district: parsed.panelSections.district !== false
            };
          }
        } catch (_error) {
          deleteCookie(prefsCookieName);
        }
      }

      function applyInitialLegendState() {
        if (activeLegendPreset && Object.prototype.hasOwnProperty.call(presetDefinitions, activeLegendPreset)) {
          applyLegendPreset(activeLegendPreset);
          return;
        }
        if (Array.isArray(restoredToggleStates) && restoredToggleStates.length) {
          toggles.forEach(function (toggle, index) {
            setToggleState(toggle, restoredToggleStates[index] !== false);
          });
          syncPresetButtons();
          return;
        }
        applyLegendPreset('full');
      }

      function updateCookieBannerVisibility() {
        if (!cookieBanner) {
          return;
        }
        const hasDecision = cookieConsentMode === 'accepted' || cookieConsentMode === 'essential';
        cookieBanner.classList.toggle('is-hidden', hasDecision);
        cookieBanner.setAttribute('aria-hidden', hasDecision ? 'true' : 'false');
      }

      function getViewportRect() {
        const rect = svgRoot.getBoundingClientRect();
        return {
          width: rect.width || window.innerWidth || baseCanvasWidth,
          height: rect.height || window.innerHeight || baseCanvasHeight
        };
      }

      function getViewportWidth() {
        return getViewportRect().width;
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

      function syncCanvas(viewport) {
        const safeHeight = Math.max(1, viewport.height || baseCanvasHeight);
        const viewportAspect = Math.max(0.6, (viewport.width || baseCanvasWidth) / safeHeight);

        if (viewportAspect >= baseCanvasAspect) {
          activeCanvasHeight = baseCanvasHeight;
          activeCanvasWidth = Math.max(baseCanvasWidth, Math.round(baseCanvasHeight * viewportAspect));
        } else {
          activeCanvasWidth = baseCanvasWidth;
          activeCanvasHeight = Math.max(baseCanvasHeight, Math.round(baseCanvasWidth / viewportAspect));
        }

        svgRoot.setAttribute('viewBox', `0 0 ${activeCanvasWidth} ${activeCanvasHeight}`);
        if (pageBackground) {
          pageBackground.setAttribute('width', String(activeCanvasWidth));
          pageBackground.setAttribute('height', String(activeCanvasHeight));
        }
        if (modalBackdrop) {
          modalBackdrop.setAttribute('width', String(activeCanvasWidth));
          modalBackdrop.setAttribute('height', String(activeCanvasHeight));
        }
        activePanelHeight = activeCanvasHeight;
        if (leftPanelSurface) {
          leftPanelSurface.setAttribute('height', String(activePanelHeight));
        }
      }

      function layoutLeftPanel(viewportWidth) {
        const compact = viewportWidth < 1520;
        const narrow = viewportWidth < 1220;
        const cardsInsetX = 8;
        const scrollbarWidth = 8;
        const scrollbarGap = 10;
        activePanelWidth = narrow ? 340 : compact ? 366 : basePanelWidth;
        activePanelInnerWidth = activePanelWidth - 44;
        activeCardsViewportWidth = Math.max(182, activePanelInnerWidth - (cardsInsetX * 2) - scrollbarWidth - scrollbarGap);

        if (leftPanelSurface) {
          leftPanelSurface.setAttribute('width', String(activePanelWidth));
          leftPanelSurface.setAttribute('height', String(activePanelHeight));
        }
        if (districtFilterBg) {
          districtFilterBg.setAttribute('width', String(activePanelInnerWidth));
        }
        if (districtFilterHint) {
          districtFilterHint.setAttribute('x', String(activePanelInnerWidth - 14));
        }
        [
          [sectionCategoryHeaderBg, sectionCategorySummary],
          [sectionStatusHeaderBg, sectionStatusSummary],
          [sectionDistrictHeaderBg, sectionDistrictSummary]
        ].forEach(function (entry) {
          const headerBg = entry[0];
          const summary = entry[1];
          if (headerBg) {
            headerBg.setAttribute('width', String(activePanelInnerWidth));
          }
          if (summary) {
            summary.setAttribute('x', String(activePanelInnerWidth - 36));
          }
        });
        if (cardsCounter) {
          cardsCounter.setAttribute('x', String(activePanelInnerWidth));
        }
        if (cardsViewportBg) {
          cardsViewportBg.setAttribute('width', String(activePanelInnerWidth));
        }
        if (cardsScrollViewport) {
          setTranslate(cardsScrollViewport, cardsInsetX, 42);
        }
        if (cardsScrollbar) {
          setTranslate(cardsScrollbar, activePanelInnerWidth - cardsInsetX - scrollbarWidth, 42);
        }
        if (leftPanel) {
          setTranslate(leftPanel, 0, 0);
        }
        updatePanelSectionSummaries();
      }

      function clampCardsScroll(nextValue) {
        return Math.max(0, Math.min(cardsScrollMax, nextValue));
      }

      function syncCardsScrollThumb() {
        if (!cardsScrollTrack || !cardsScrollThumb) {
          return;
        }

        const trackHeight = Math.max(0, cardsViewportHeight);
        cardsScrollTrack.setAttribute('height', String(trackHeight));

        if (cardsScrollMax <= 0 || cardsContentHeight <= cardsViewportHeight + 2) {
          cardsScrollThumb.classList.add('is-hidden');
          cardsScrollTrack.classList.add('is-hidden');
          return;
        }

        cardsScrollThumb.classList.remove('is-hidden');
        cardsScrollTrack.classList.remove('is-hidden');
        const thumbHeight = Math.max(46, Math.round((cardsViewportHeight / cardsContentHeight) * trackHeight));
        const thumbTravel = Math.max(0, trackHeight - thumbHeight);
        const thumbY = thumbTravel <= 0 ? 0 : Math.round((cardsScrollTop / cardsScrollMax) * thumbTravel);
        cardsScrollThumb.setAttribute('height', String(thumbHeight));
        cardsScrollThumb.setAttribute('y', String(thumbY));
      }

      function setCardsScroll(nextValue, shouldRender) {
        const clamped = clampCardsScroll(nextValue);
        if (clamped === cardsScrollTop) {
          syncCardsScrollThumb();
          return;
        }
        cardsScrollTop = clamped;
        if (shouldRender) {
          renderCards();
          return;
        }
        syncCardsScrollThumb();
      }

      function scrollCardsBy(delta) {
        if (cardsScrollMax <= 0) {
          return;
        }
        setCardsScroll(cardsScrollTop + delta, true);
      }

      function layoutMapStage(viewportWidth) {
        if (!mapStage) {
          return;
        }

        const horizontalGap = viewportWidth < 1280 ? 28 : 40;
        const verticalGap = viewportWidth < 1280 ? 26 : 14;
        const mapBox = mapStage.getBBox();
        const stageLeft = activePanelWidth + horizontalGap;
        const stageRight = activeCanvasWidth - activeLegendWidth - horizontalGap;
        const availableWidth = Math.max(280, stageRight - stageLeft);
        const targetX = stageLeft + Math.max(0, Math.round((availableWidth - mapBox.width) / 2));
        const targetY = Math.max(verticalGap, Math.round((activeCanvasHeight - mapBox.height) / 2));

        setTranslate(mapStage, targetX - mapBox.x, targetY - mapBox.y);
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

      function appendTextLines(parent, lines, x, y, className, lineHeight, extraAttrs) {
        lines.forEach((line, index) => {
          const textNode = createSvgElement('text', Object.assign({
            x: String(x),
            y: String(y + (index * lineHeight)),
            class: className
          }, extraAttrs || {}));
          textNode.textContent = line;
          parent.appendChild(textNode);
        });
      }

      function appendMiniIcon(parent, iconName, x, y, color, size) {
        const icon = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const unit = size / 12;

        if (iconName === 'cross') {
          icon.appendChild(createSvgElement('rect', {
            x: String(4.4 * unit),
            y: String(1.2 * unit),
            width: String(3.2 * unit),
            height: String(9.6 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(4.4 * unit),
            width: String(9.6 * unit),
            height: String(3.2 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
        } else if (iconName === 'book') {
          icon.appendChild(createSvgElement('rect', {
            x: String(1.3 * unit),
            y: String(2.1 * unit),
            width: String(4.2 * unit),
            height: String(7.1 * unit),
            rx: String(0.9 * unit),
            fill: color,
            'fill-opacity': '0.16',
            stroke: color,
            'stroke-width': String(1.05 * unit)
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(6.5 * unit),
            y: String(2.1 * unit),
            width: String(4.2 * unit),
            height: String(7.1 * unit),
            rx: String(0.9 * unit),
            fill: color,
            'fill-opacity': '0.16',
            stroke: color,
            'stroke-width': String(1.05 * unit)
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(6 * unit),
            y1: String(2.3 * unit),
            x2: String(6 * unit),
            y2: String(9.1 * unit),
            stroke: color,
            'stroke-width': String(0.9 * unit),
            'stroke-linecap': 'round'
          }));
        } else if (iconName === 'grid') {
          [[1.4, 1.8], [6.2, 1.8], [1.4, 6.6], [6.2, 6.6]].forEach((point) => {
            icon.appendChild(createSvgElement('rect', {
              x: String(point[0] * unit),
              y: String(point[1] * unit),
              width: String(3.4 * unit),
              height: String(3.4 * unit),
              rx: String(0.8 * unit),
              fill: color
            }));
          });
        } else if (iconName === 'star') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${6 * unit} ${0.8 * unit} L ${7.6 * unit} ${4.3 * unit} L ${11.4 * unit} ${4.8 * unit} L ${8.6 * unit} ${7.4 * unit} L ${9.4 * unit} ${11.1 * unit} L ${6 * unit} ${9.2 * unit} L ${2.6 * unit} ${11.1 * unit} L ${3.4 * unit} ${7.4 * unit} L ${0.6 * unit} ${4.8 * unit} L ${4.4 * unit} ${4.3 * unit} Z`,
            fill: color
          }));
        } else if (iconName === 'tool') {
          const toolGroup = createSvgElement('g', { transform: `rotate(-35 ${6 * unit} ${6 * unit})` });
          toolGroup.appendChild(createSvgElement('rect', {
            x: String(5 * unit),
            y: String(2 * unit),
            width: String(2 * unit),
            height: String(8 * unit),
            rx: String(0.8 * unit),
            fill: color
          }));
          toolGroup.appendChild(createSvgElement('rect', {
            x: String(2.2 * unit),
            y: String(1.2 * unit),
            width: String(7.2 * unit),
            height: String(2.2 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(toolGroup);
        } else if (iconName === 'check') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${2 * unit} ${6.4 * unit} L ${4.7 * unit} ${9 * unit} L ${10.2 * unit} ${2.8 * unit}`,
            fill: 'none',
            stroke: color,
            'stroke-width': String(1.9 * unit),
            'stroke-linecap': 'round',
            'stroke-linejoin': 'round'
          }));
        } else if (iconName === 'pause') {
          icon.appendChild(createSvgElement('rect', {
            x: String(2.6 * unit),
            y: String(2 * unit),
            width: String(2.4 * unit),
            height: String(8 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(7 * unit),
            y: String(2 * unit),
            width: String(2.4 * unit),
            height: String(8 * unit),
            rx: String(0.9 * unit),
            fill: color
          }));
        } else if (iconName === 'pin') {
          icon.appendChild(createSvgElement('path', {
            d: `M ${6 * unit} ${11.2 * unit} C ${4.1 * unit} ${8.9 * unit}, ${2.8 * unit} ${7.4 * unit}, ${2.8 * unit} ${5.5 * unit} A ${3.2 * unit} ${3.2 * unit} 0 1 1 ${9.2 * unit} ${5.5 * unit} C ${9.2 * unit} ${7.4 * unit}, ${7.9 * unit} ${8.9 * unit}, ${6 * unit} ${11.2 * unit} Z`,
            fill: color
          }));
          icon.appendChild(createSvgElement('circle', {
            cx: String(6 * unit),
            cy: String(5.2 * unit),
            r: String(1.3 * unit),
            fill: '#ffffff',
            'fill-opacity': '0.92'
          }));
        } else if (iconName === 'calendar') {
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(2.2 * unit),
            width: String(9.6 * unit),
            height: String(8.3 * unit),
            rx: String(1.4 * unit),
            fill: color,
            'fill-opacity': '0.15',
            stroke: color,
            'stroke-width': String(1 * unit)
          }));
          icon.appendChild(createSvgElement('rect', {
            x: String(1.2 * unit),
            y: String(3.2 * unit),
            width: String(9.6 * unit),
            height: String(2.2 * unit),
            rx: String(1 * unit),
            fill: color
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(3.5 * unit),
            y1: String(1.3 * unit),
            x2: String(3.5 * unit),
            y2: String(3.3 * unit),
            stroke: color,
            'stroke-width': String(1.2 * unit),
            'stroke-linecap': 'round'
          }));
          icon.appendChild(createSvgElement('line', {
            x1: String(8.5 * unit),
            y1: String(1.3 * unit),
            x2: String(8.5 * unit),
            y2: String(3.3 * unit),
            stroke: color,
            'stroke-width': String(1.2 * unit),
            'stroke-linecap': 'round'
          }));
        } else {
          icon.appendChild(createSvgElement('circle', {
            cx: String(6 * unit),
            cy: String(6 * unit),
            r: String(3.4 * unit),
            fill: color
          }));
        }

        parent.appendChild(icon);
        return icon;
      }

      function appendPreviewArtwork(parent, item, x, y, size, compact) {
        const palette = cardPalette(item.category);
        const preview = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const radius = compact ? 22 : 24;
        const inset = compact ? 7 : 9;
        const innerSize = size - (inset * 2);
        preview.appendChild(createSvgElement('rect', {
          x: '0',
          y: '0',
          width: String(size),
          height: String(size),
          rx: String(radius),
          fill: '#ffffff',
          stroke: palette.soft,
          'stroke-width': '1.2'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(inset),
          y: String(inset),
          width: String(innerSize),
          height: String(innerSize),
          rx: String(Math.max(14, radius - 6)),
          fill: palette.bg
        }));
        preview.appendChild(createSvgElement('circle', {
          cx: String(Math.round(inset + (innerSize * 0.2))),
          cy: String(Math.round(inset + (innerSize * 0.18))),
          r: String(Math.round(size * 0.12)),
          fill: palette.accent
        }));
        appendMiniIcon(
          preview,
          palette.icon,
          Math.round(inset + (innerSize * 0.14)),
          Math.round(inset + (innerSize * 0.12)),
          '#ffffff',
          Math.round(size * 0.12)
        );
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.42))),
          y: String(Math.round(inset + (innerSize * 0.1))),
          width: String(Math.round(innerSize * 0.42)),
          height: String(Math.round(size * 0.18)),
          rx: String(Math.round(size * 0.08)),
          fill: '#ffffff',
          'fill-opacity': '0.86'
        }));
        const shortLabel = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.63))),
          y: String(Math.round(inset + (innerSize * 0.225))),
          class: 'card-thumb-pill-text',
          fill: palette.accentDeep
        });
        shortLabel.textContent = palette.short;
        preview.appendChild(shortLabel);
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.12))),
          y: String(Math.round(inset + (innerSize * 0.42))),
          width: String(Math.round(innerSize * 0.76)),
          height: String(Math.round(size * 0.11)),
          rx: String(Math.round(size * 0.055)),
          fill: palette.soft,
          'fill-opacity': '0.88'
        }));
        preview.appendChild(createSvgElement('rect', {
          x: String(Math.round(inset + (innerSize * 0.12))),
          y: String(Math.round(inset + (innerSize * 0.68))),
          width: String(Math.round(innerSize * 0.76)),
          height: String(Math.round(size * 0.16)),
          rx: String(Math.round(size * 0.08)),
          fill: '#ffffff',
          'fill-opacity': '0.94'
        }));
        const locality = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.5))),
          y: String(Math.round(inset + (innerSize * 0.78))),
          class: 'card-thumb-locality-text'
        });
        locality.textContent = truncateText(item.locality, compact ? 12 : 18);
        locality.setAttribute('fill', '#243445');
        preview.appendChild(locality);
        const subtitle = createSvgElement('text', {
          x: String(Math.round(inset + (innerSize * 0.5))),
          y: String(Math.round(inset + (innerSize * 0.91))),
          class: 'card-thumb-subtitle'
        });
        subtitle.textContent = truncateText(item.category, compact ? 13 : 16);
        preview.appendChild(subtitle);
        parent.appendChild(preview);
      }

      function appendObjectPreview(parent, item, x, y, size) {
        appendPreviewArtwork(parent, item, x, y, size, false);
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

      function resolveTagStyle(tag, item) {
        const value = String(tag || '');
        const normalized = value.toLowerCase();
        const locality = String(item && item.locality ? item.locality : '').toLowerCase();
        const palette = cardPalette(item && item.category ? item.category : '');

        if (normalized.includes('капремонт')) {
          return { icon: 'tool', bg: '#fff3d4', stroke: '#f59e0b', text: '#8a4b00' };
        }
        if (normalized.includes('образ')) {
          return { icon: 'book', bg: '#e8f1ff', stroke: '#2563eb', text: '#1d4ed8' };
        }
        if (normalized.includes('медиц') || normalized.includes('здрав')) {
          return { icon: 'cross', bg: '#dcfce7', stroke: '#16a34a', text: '#166534' };
        }
        if (normalized.includes('жкх') || normalized.includes('инфраструкт')) {
          return { icon: 'grid', bg: '#fff1cf', stroke: '#d97706', text: '#92400e' };
        }
        if (normalized.includes('культур') || normalized.includes('простран')) {
          return { icon: 'star', bg: '#ffe4ef', stroke: '#db2777', text: '#9d174d' };
        }
        if (
          normalized === locality
          || normalized === 'еао'
          || normalized.includes('район')
          || normalized.includes('округ')
          || normalized.includes('область')
        ) {
          return { icon: 'pin', bg: '#e0f2fe', stroke: '#0284c7', text: '#0c4a6e' };
        }
        return { icon: palette.icon, bg: palette.bg, stroke: palette.accent, text: palette.text };
      }

      function measureTagChipLayout(tags, maxWidth, options) {
        const settings = options || {};
        const item = settings.item || {};
        const compact = Boolean(settings.compact);
        const wrap = settings.wrap !== false;
        const limit = Number(settings.limit || (compact ? 2 : 7));
        const maxRows = Number(settings.maxRows || 0);
        const chipHeight = compact ? 22 : 24;
        const gapX = compact ? 4 : 8;
        const gapY = compact ? 6 : 8;
        const charWidth = compact ? 5.0 : 6.2;
        const minWidth = compact ? 56 : 82;
        const iconOffset = compact ? 14 : 20;
        const baseTextLimit = compact ? 8 : 18;
        const safeWidth = Math.max(minWidth, Number(maxWidth || 0));
        let cursorX = 0;
        let cursorY = 0;
        let rowIndex = 0;
        let bottom = 0;
        const placements = [];

        for (const rawTag of (tags || []).filter(Boolean).slice(0, limit)) {
          let label = truncateText(String(rawTag), baseTextLimit);
          let chipWidth = Math.max(minWidth, Math.round((label.length * charWidth) + 28 + iconOffset));
          chipWidth = Math.min(chipWidth, safeWidth);

          if (wrap && cursorX + chipWidth > safeWidth && cursorX > 0) {
            if (maxRows && rowIndex + 1 >= maxRows) {
              break;
            }
            cursorX = 0;
            cursorY += chipHeight + gapY;
            rowIndex += 1;
          }

          if (!wrap && cursorX + chipWidth > safeWidth && cursorX > 0) {
            break;
          }

          const availableChars = Math.max(6, Math.floor((chipWidth - 32 - iconOffset) / charWidth));
          label = truncateText(String(rawTag), availableChars);

          placements.push({
            x: cursorX,
            y: cursorY,
            width: chipWidth,
            height: chipHeight,
            label,
            theme: resolveTagStyle(rawTag, item)
          });
          bottom = Math.max(bottom, cursorY + chipHeight);
          cursorX += chipWidth + gapX;
        }

        return {
          chipHeight,
          height: placements.length ? bottom : 0,
          placements,
          rows: placements.length ? rowIndex + 1 : 0
        };
      }

      function appendTagChips(parent, tags, x, y, maxWidth, options) {
        const settings = options || {};
        const compact = Boolean(settings.compact);
        const layout = settings.layout || measureTagChipLayout(tags, maxWidth, settings);
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });

        layout.placements.forEach((placement) => {
          const chip = createSvgElement('g', { transform: `translate(${placement.x} ${placement.y})` });
          chip.appendChild(createSvgElement('rect', {
            x: '0',
            y: '0',
            width: String(placement.width),
            height: String(placement.height),
            rx: String(Math.round(placement.height / 2)),
            fill: placement.theme.bg,
            stroke: placement.theme.stroke,
            'stroke-opacity': '0.20',
            'stroke-width': '1'
          }));
          chip.appendChild(createSvgElement('circle', {
            cx: compact ? '11' : '12',
            cy: compact ? '11' : '12',
            r: compact ? '7' : '7.5',
            fill: placement.theme.stroke,
            'fill-opacity': '0.18'
          }));
          appendMiniIcon(chip, placement.theme.icon, compact ? 5 : 6, compact ? 5 : 6, placement.theme.stroke, compact ? 12 : 12);
          const chipText = createSvgElement('text', {
            x: String(compact ? 22 : 24),
            y: String(Math.round(placement.height / 2) + 1),
            class: compact ? 'card-tag-text' : 'modal-chip-text',
            fill: placement.theme.text
          });
          chipText.textContent = placement.label;
          chip.appendChild(chipText);
          group.appendChild(chip);
        });

        parent.appendChild(group);
        return {
          group,
          height: layout.height,
          rendered: layout.placements.length,
          rows: layout.rows
        };
      }

      function appendModalTags(parent, tags, x, y, maxWidth, item) {
        appendTagChips(parent, tags, x, y, maxWidth, { item, limit: 7, compact: false, wrap: true });
      }

      function getModalPhotos(item) {
        const photos = Array.isArray(item && item.photos)
          ? item.photos.filter(function (photo) { return photo && (photo.src || photo.caption || photo.updated_at); })
          : [];
        if (photos.length) {
          return photos;
        }
        return [
          {
            src: '',
            alt: item && item.name ? item.name : 'Фото объекта',
            caption: item && item.locality ? `Объект в ${item.locality}` : 'Фото объекта',
            updated_at: item && item.updated_at ? item.updated_at : '—',
            stage: item && item.stage ? item.stage : ''
          }
        ];
      }

      function setModalPhotoIndex(nextIndex) {
        if (!activeModalObject) {
          return;
        }
        const photos = getModalPhotos(activeModalObject);
        if (!photos.length) {
          activeModalPhotoIndex = 0;
          return;
        }
        const photoCount = photos.length;
        activeModalPhotoIndex = ((nextIndex % photoCount) + photoCount) % photoCount;
        renderObjectModal(activeModalObject);
      }

      function appendSliderButton(parent, direction, x, y, label) {
        const button = createSvgElement('g', {
          transform: `translate(${x} ${y})`,
          class: 'modal-slider-button',
          tabindex: '0',
          role: 'button',
          'aria-label': label
        });
        button.appendChild(createSvgElement('circle', { cx: '0', cy: '0', r: '18', class: 'modal-slider-button-bg' }));
        const arrow = direction < 0
          ? 'M 5 -8 L -3 0 L 5 8'
          : 'M -5 -8 L 3 0 L -5 8';
        button.appendChild(createSvgElement('path', { d: arrow, class: 'modal-slider-button-icon' }));
        button.addEventListener('click', function () {
          setModalPhotoIndex(activeModalPhotoIndex + direction);
        });
        button.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setModalPhotoIndex(activeModalPhotoIndex + direction);
          }
        });
        parent.appendChild(button);
      }

      function appendModalPhotoSlider(parent, item, x, y, width, height) {
        const photos = getModalPhotos(item);
        activeModalPhotoIndex = Math.max(0, Math.min(activeModalPhotoIndex, photos.length - 1));
        const photo = photos[activeModalPhotoIndex];
        const group = createSvgElement('g', { transform: `translate(${x} ${y})` });
        const shellHeight = Math.max(220, height);
        const footerReserve = photos.length > 1 ? 86 : 70;
        const frameMaxWidth = Math.max(220, width - 36);
        const frameMaxHeight = Math.max(160, shellHeight - footerReserve - 18);
        let frameWidth = frameMaxWidth;
        let frameHeight = Math.round((frameWidth * 9) / 16);
        if (frameHeight > frameMaxHeight) {
          frameHeight = frameMaxHeight;
          frameWidth = Math.round((frameHeight * 16) / 9);
        }
        frameWidth = Math.max(220, Math.min(frameWidth, frameMaxWidth));
        frameHeight = Math.max(124, Math.round((frameWidth * 9) / 16));
        const frameX = Math.round((width - frameWidth) / 2);
        const frameY = 18;
        group.appendChild(createSvgElement('rect', {
          x: '0',
          y: '0',
          width: String(width),
          height: String(shellHeight),
          rx: '24',
          class: 'modal-gallery-shell'
        }));
        group.appendChild(createSvgElement('rect', {
          x: String(frameX),
          y: String(frameY),
          width: String(frameWidth),
          height: String(frameHeight),
          rx: '20',
          class: 'modal-gallery-frame'
        }));

        if (photo && photo.src) {
          group.appendChild(createSvgElement('image', {
            href: String(photo.src),
            x: String(frameX),
            y: String(frameY),
            width: String(frameWidth),
            height: String(frameHeight),
            preserveAspectRatio: 'xMidYMid slice',
            clipPath: 'none',
            class: 'modal-gallery-image'
          }));
        } else {
          appendObjectPreview(
            group,
            item,
            Math.round(frameX + ((frameWidth - 188) / 2)),
            Math.round(frameY + ((frameHeight - 188) / 2)),
            188
          );
        }

        const overlayY = frameY + frameHeight - 54;
        group.appendChild(createSvgElement('rect', {
          x: String(frameX + 12),
          y: String(overlayY),
          width: String(Math.max(180, frameWidth - 24)),
          height: '40',
          rx: '14',
          class: 'modal-gallery-overlay'
        }));
        const stageLines = splitText(String(photo && photo.stage ? photo.stage : item.stage || ''), Math.max(20, Math.floor((frameWidth - 110) / 6.4)), 2);
        appendTextLines(group, stageLines, frameX + 26, overlayY + 16, 'modal-gallery-stage', 14);

        const updatedBadge = createSvgElement('text', {
          x: String(frameX + frameWidth - 20),
          y: String(frameY + frameHeight + 24),
          class: 'modal-photo-date'
        });
        updatedBadge.textContent = `Обновлено: ${photo && photo.updated_at ? photo.updated_at : '—'}`;
        group.appendChild(updatedBadge);

        const captionLines = splitText(
          String(photo && photo.caption ? photo.caption : item.locality || 'Фото объекта'),
          Math.max(26, Math.floor((frameWidth - 130) / 7.1)),
          2
        );
        appendTextLines(group, captionLines, frameX + 2, frameY + frameHeight + 22, 'modal-photo-caption', 16);

        if (photos.length > 1) {
          appendSliderButton(group, -1, frameX + 28, frameY + (frameHeight / 2), 'Предыдущее фото');
          appendSliderButton(group, 1, frameX + frameWidth - 28, frameY + (frameHeight / 2), 'Следующее фото');
          const dotsGroup = createSvgElement('g', { transform: `translate(${frameX + frameWidth - (photos.length * 16)} ${frameY + frameHeight + 42})` });
          photos.forEach(function (_entry, index) {
            const dot = createSvgElement('circle', {
              cx: String(index * 14),
              cy: '0',
              r: index === activeModalPhotoIndex ? '4.6' : '3.1',
              class: index === activeModalPhotoIndex ? 'modal-slider-dot is-active' : 'modal-slider-dot'
            });
            dotsGroup.appendChild(dot);
          });
          group.appendChild(dotsGroup);
        }

        parent.appendChild(group);
      }

      function updateDistrictFilter() {
        districtFilterLabel.textContent = activeDistrict || 'Все районы';
        districtFilterHint.textContent = activeDistrict ? 'снять' : '';
        updatePanelSectionSummaries();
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
        const compact = modalWidth < 820;
        const headerSafeRight = compact ? 104 : 116;
        const headerWidth = Math.max(240, contentWidth - headerSafeRight);
        const titleLimit = Math.max(compact ? 30 : 38, Math.floor(headerWidth / (compact ? 7.0 : 7.6)));
        const titleFontSize = compact ? 24 : 28;
        const titleLineHeight = compact ? 26 : 30;
        const subtitleLimit = Math.max(compact ? 34 : 42, Math.floor(headerWidth / 6.8));
        const galleryHeight = compact ? 386 : 374;
        const infoColumns = contentWidth < 640 ? 1 : 2;
        const infoGap = 14;
        const infoWidth = infoColumns === 1 ? contentWidth : Math.floor((contentWidth - infoGap) / 2);
        const statusColor = statusColors[item.status] || '#6b7280';
        const titleLines = splitText(item.name, titleLimit, compact ? 3 : 2);
        const titleBottom = 12 + ((Math.max(titleLines.length, 1) - 1) * titleLineHeight);
        appendTextLines(
          modalContent,
          titleLines,
          0,
          12,
          'modal-title',
          titleLineHeight,
          compact ? { style: `font-size:${titleFontSize}px` } : null
        );
        const subtitleLines = splitText(`${item.category} · ${item.locality} · ${item.district}`, subtitleLimit, 2);
        const subtitleStartY = titleBottom + 24;
        appendTextLines(modalContent, subtitleLines, 0, subtitleStartY, 'modal-subtitle', 16);

        const badgeWidth = Math.max(96, (String(item.status || '').length * 8) + 28);
        const badgeLeft = Math.max(0, headerWidth - badgeWidth);
        modalContent.appendChild(createSvgElement('rect', {
          x: String(badgeLeft),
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
          x: String(badgeLeft + (badgeWidth / 2)),
          y: '18',
          class: 'modal-status-badge-text',
          fill: statusColor
        });
        badgeText.textContent = item.status;
        modalContent.appendChild(badgeText);

        const galleryY = subtitleStartY + ((Math.max(subtitleLines.length, 1) - 1) * 16) + 22;
        appendModalPhotoSlider(modalContent, item, 0, galleryY, contentWidth, galleryHeight);

        const progressY = galleryY + galleryHeight + 18;
        modalContent.appendChild(createSvgElement('rect', {
          x: '0',
          y: String(progressY),
          width: String(contentWidth),
          height: '88',
          rx: '20',
          class: 'modal-stat-shell'
        }));
        const progressTitle = createSvgElement('text', { x: '18', y: String(progressY + 24), class: 'modal-section-title' });
        progressTitle.textContent = 'Прогресс и сроки';
        modalContent.appendChild(progressTitle);
        const progressTrackWidth = Math.max(220, contentWidth - 168);
        modalContent.appendChild(createSvgElement('rect', {
          x: '18',
          y: String(progressY + 42),
          width: String(progressTrackWidth),
          height: '14',
          rx: '7',
          class: 'modal-progress-track'
        }));
        modalContent.appendChild(createSvgElement('rect', {
          x: '18',
          y: String(progressY + 42),
          width: String(Math.max(16, (progressTrackWidth * (Number(item.progress || 0) / 100)))),
          height: '14',
          rx: '7',
          class: 'modal-progress-bar'
        }));
        const progressValue = createSvgElement('text', {
          x: String(contentWidth - 18),
          y: String(progressY + 28),
          class: 'modal-progress-value'
        });
        progressValue.textContent = `${item.progress || 0}%`;
        modalContent.appendChild(progressValue);
        const progressNote = createSvgElement('text', { x: '18', y: String(progressY + 72), class: 'modal-progress-note' });
        progressNote.textContent = `${item.start_date} → ${item.deadline}`;
        modalContent.appendChild(progressNote);

        const summaryY = progressY + 118;
        const summaryTitle = createSvgElement('text', { x: '0', y: String(summaryY), class: 'modal-section-title' });
        summaryTitle.textContent = 'Описание объекта';
        modalContent.appendChild(summaryTitle);
        const summaryLines = splitText(item.description || '', compact ? 82 : 112, 3);
        appendTextLines(modalContent, summaryLines, 0, summaryY + 22, 'modal-body', 18);

        const infoStartY = summaryY + 22 + (Math.max(summaryLines.length, 1) * 18) + 24;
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

        const riskLines = splitText(`Куратор: ${item.supervisor || '—'}. ${item.risk || ''}`, compact ? 82 : 108, 2);
        appendTextLines(modalContent, riskLines, 0, afterInfoY + 28, 'modal-caption', 16);
        appendModalTags(modalContent, item.tags || [], 0, afterInfoY + 48, contentWidth, item);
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
        activeModalPhotoIndex = 0;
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
        if (
          !legendPanel
          || !legendSurface
          || !legendChartKey
          || !legendPresets
          || !legendTitle
          || !legendNote
          || !legendPresetsTitle
        ) {
          return;
        }

        const ultraWide = viewportWidth >= 1860;
        const wide = viewportWidth >= 1600;
        const compact = viewportWidth < 1500;
        const singleColumn = !ultraWide;
        const ultraCompact = viewportWidth < 1100;
        const edgeMargin = 0;
        const topMargin = compact ? 16 : 10;
        const panelWidth = ultraWide ? 368 : wide ? 320 : 286;
        const columns = singleColumn ? 1 : 2;
        const gap = singleColumn ? 0 : 12;
        const paddingX = 16;
        const presetColumns = ultraCompact ? 1 : 2;
        const presetGap = presetColumns === 1 ? 0 : 10;
        const presetStepY = presetColumns === 1 ? 30 : 32;
        const presetWidth = Math.floor((panelWidth - (paddingX * 2) - (presetGap * (presetColumns - 1))) / presetColumns);
        const keyColumns = ultraCompact ? 1 : 2;
        const keyStepX = keyColumns === 1 ? 0 : Math.floor((panelWidth - (paddingX * 2)) / keyColumns);
        const keyStepY = keyColumns === 1 ? 22 : 20;
        const rowGap = 8;
        const itemWidth = Math.floor((panelWidth - (paddingX * 2) - (gap * (columns - 1))) / columns);
        const chartKeyEnabled = chartsLegendToggle ? !chartsLegendToggle.classList.contains('is-off') : true;
        const chartKeyVisible = chartKeyEnabled && viewportWidth >= 1680;
        const labelLimit = Math.max(
          singleColumn ? 18 : compact ? 13 : 16,
          Math.floor((itemWidth - 62) / (ultraCompact ? 5.6 : compact ? 5.8 : 6.1))
        );
        const maxLines = singleColumn ? 2 : 2;

        legendPanel.classList.toggle('is-compact', compact);
        legendTitle.setAttribute('x', String(paddingX));
        legendNote.setAttribute('x', String(paddingX));
        legendPresetsTitle.setAttribute('x', String(paddingX));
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
        const presetsTop = 70;
        const presetsHeight = (presetRows * presetStepY) - 6;
        legendPresets.setAttribute('transform', `translate(${paddingX} ${presetsTop})`);

        const keyRows = chartKeyVisible ? Math.ceil(Math.max(legendCategoryChips.length, 1) / keyColumns) : 0;
        const keyHeight = chartKeyVisible ? ((keyRows * keyStepY) - 2) : 0;
        const keyTop = presetsTop + presetsHeight + 12;
        const itemsTop = chartKeyVisible ? keyTop + keyHeight + 14 : keyTop + 2;
        const toggleLayouts = toggles.map((toggle) => {
          const label = toggle.getAttribute('data-label') || '';
          const lines = splitText(label, labelLimit, maxLines);
          const lineCount = Math.max(lines.length, 1);
          const toggleHeight = Math.max(singleColumn ? 36 : 38, 16 + (lineCount * 11));
          return { toggle, lines, toggleHeight };
        });
        const rowHeights = [];
        toggleLayouts.forEach((layout, index) => {
          const rowIndex = Math.floor(index / columns);
          rowHeights[rowIndex] = Math.max(rowHeights[rowIndex] || 0, layout.toggleHeight);
        });
        const rowOffsets = [];
        let cursorY = itemsTop;
        rowHeights.forEach((heightValue, index) => {
          rowOffsets[index] = cursorY;
          cursorY += heightValue + rowGap;
        });
        const panelHeight = cursorY - rowGap + 16;

        legendChartKey.setAttribute('transform', `translate(${paddingX} ${keyTop})`);
        legendChartKey.classList.toggle('is-hidden', !chartKeyVisible);
        legendSurface.setAttribute('width', String(panelWidth));
        legendSurface.setAttribute('height', String(panelHeight));
        activeLegendWidth = panelWidth;
        activeLegendHeight = panelHeight;

        toggleLayouts.forEach((layout, index) => {
          const { toggle, lines, toggleHeight } = layout;
          const x = paddingX + ((index % columns) * (itemWidth + gap));
          const y = rowOffsets[Math.floor(index / columns)] || itemsTop;
          toggle.setAttribute('transform', `translate(${x} ${y})`);
          const rowBg = toggle.querySelector('.legend-row-bg');
          const check = toggle.querySelector('.legend-check');
          const checkMark = toggle.querySelector('.legend-check-mark');
          const swatch = toggle.querySelector('.legend-swatch');
          const labelGroup = toggle.querySelector('.legend-label-group');
          if (rowBg) {
            rowBg.setAttribute('width', String(itemWidth));
            rowBg.setAttribute('height', String(toggleHeight));
          }
          if (check) {
            check.setAttribute('y', String(Math.round((toggleHeight - 12) / 2)));
          }
          if (checkMark) {
            const markTop = Math.round((toggleHeight - 8) / 2);
            checkMark.setAttribute('d', `M 12 ${markTop + 4} L 14.8 ${markTop + 6.8} L 19.5 ${markTop + 1}`);
          }
          if (swatch) {
            swatch.setAttribute('transform', `translate(31 ${Math.round(toggleHeight / 2)})`);
          }
          if (labelGroup) {
            clearNode(labelGroup);
            const startY = lines.length === 1
              ? Math.round(toggleHeight / 2) + 4
              : Math.max(14, Math.round((toggleHeight - ((lines.length - 1) * 11)) / 2));
            appendTextLines(labelGroup, lines, 48, startY, 'legend-item', 11);
          }
        });

        const panelY = topMargin;
        legendPanel.setAttribute('transform', `translate(${activeCanvasWidth - panelWidth - edgeMargin} ${panelY})`);
      }

      function layoutModal(viewportWidth) {
        if (!modalWindow || !modalSurface || !modalContent || !modalClose || !modalCloseBg || !modalCloseIcon) {
          return;
        }
        const compact = viewportWidth < 1100;
        modalWidth = compact ? 736 : 930;
        modalHeight = compact ? 980 : 960;
        const closeSize = compact ? 36 : 40;
        const closeInset = compact ? 18 : 22;
        const closeRadius = compact ? 13 : 14;
        const closePad = compact ? 11 : 13;
        const modalX = Math.round((activeCanvasWidth - modalWidth) / 2);
        const modalY = Math.round((activeCanvasHeight - modalHeight) / 2);
        modalWindow.setAttribute('transform', `translate(${modalX} ${modalY})`);
        modalSurface.setAttribute('width', String(modalWidth));
        modalSurface.setAttribute('height', String(modalHeight));
        modalContent.setAttribute('transform', 'translate(32 34)');
        modalCloseBg.setAttribute('width', String(closeSize));
        modalCloseBg.setAttribute('height', String(closeSize));
        modalCloseBg.setAttribute('rx', String(closeRadius));
        modalCloseIcon.setAttribute('d', `M ${closePad} ${closePad} L ${closeSize - closePad} ${closeSize - closePad} M ${closeSize - closePad} ${closePad} L ${closePad} ${closeSize - closePad}`);
        modalClose.setAttribute('transform', `translate(${modalWidth - closeSize - closeInset} ${closeInset})`);
        if (activeModalObject) {
          renderObjectModal(activeModalObject);
        }
      }

      function layoutCookieBanner(viewportWidth) {
        if (
          !cookieBannerWindow
          || !cookieBannerSurface
          || !cookieBannerCopy
          || !cookieBannerNote
          || !cookieAcceptBg
          || !cookieEssentialBg
          || !cookieAcceptText
          || !cookieEssentialText
          || !cookieAcceptButton
          || !cookieEssentialButton
        ) {
          return;
        }

        const narrow = viewportWidth < 920;
        const bannerWidth = narrow ? 354 : viewportWidth < 1340 ? 436 : 520;
        const bannerHeight = narrow ? 148 : 112;
        const actionGap = narrow ? 0 : 12;
        const actionWidth = narrow ? bannerWidth - 36 : Math.floor((bannerWidth - 48 - actionGap) / 2);
        const buttonY = narrow ? 104 : 76;
        const bannerX = Math.round((activeCanvasWidth - bannerWidth) / 2);
        const bannerY = activeCanvasHeight - bannerHeight - 18;

        cookieBannerSurface.setAttribute('width', String(bannerWidth));
        cookieBannerSurface.setAttribute('height', String(bannerHeight));
        cookieBannerCopy.setAttribute('y', narrow ? '46' : '48');
        cookieBannerNote.setAttribute('y', narrow ? '64' : '64');

        cookieAcceptBg.setAttribute('width', String(actionWidth));
        cookieEssentialBg.setAttribute('width', String(actionWidth));
        cookieAcceptText.setAttribute('x', String(Math.round(actionWidth / 2)));
        cookieEssentialText.setAttribute('x', String(Math.round(actionWidth / 2)));
        cookieAcceptButton.setAttribute('transform', `translate(18 ${buttonY})`);
        cookieEssentialButton.setAttribute('transform', `translate(${narrow ? 18 : 18 + actionWidth + actionGap} ${narrow ? buttonY + 34 : buttonY})`);
        cookieBannerWindow.setAttribute('transform', `translate(${bannerX} ${bannerY})`);
      }

      function layoutPanelSections(viewportWidth) {
        const sectionLeft = 22;
        const sectionGap = viewportWidth < 860 ? 18 : 22;
        const accordionHeaderHeight = 34;
        const accordionBodyOffset = 44;
        const cardsViewportTop = 30;
        const bottomPadding = 24;
        const districtSectionHeight = 46;
        let y = 98;

        setTranslate(sectionCategory, sectionLeft, y);
        if (sectionCategoryBody) {
          setTranslate(sectionCategoryBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.category ? estimateFilterGroupHeight(currentCategoryOptionsCount) + 10 : 0) + sectionGap;

        setTranslate(sectionStatus, sectionLeft, y);
        if (sectionStatusBody) {
          setTranslate(sectionStatusBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.status ? estimateFilterGroupHeight(currentStatusOptionsCount) + 10 : 0) + sectionGap;

        setTranslate(sectionDistrict, sectionLeft, y);
        if (sectionDistrictBody) {
          setTranslate(sectionDistrictBody, 0, accordionBodyOffset);
        }
        y += accordionHeaderHeight + (sectionExpandedState.district ? districtSectionHeight + 10 : 0) + sectionGap;

        setTranslate(sectionCards, sectionLeft, y);
        cardsPanelHeight = Math.max(210, activePanelHeight - y - cardsViewportTop - bottomPadding);
        cardsViewportHeight = Math.max(154, cardsPanelHeight - 24);
        if (cardsViewportBg) {
          cardsViewportBg.setAttribute('height', String(cardsPanelHeight));
        }
        if (cardsViewportClipRect) {
          cardsViewportClipRect.setAttribute('width', String(activeCardsViewportWidth));
          cardsViewportClipRect.setAttribute('height', String(cardsViewportHeight));
        }
        if (cardsScrollTrack) {
          cardsScrollTrack.setAttribute('height', String(cardsViewportHeight));
        }
      }

      function applyResponsiveLayout() {
        const viewport = getViewportRect();
        const viewportWidth = viewport.width;
        syncCanvas(viewport);
        layoutLeftPanel(viewportWidth);
        renderFilters();
        layoutPanelSections(viewportWidth);
        layoutLegend(viewportWidth);
        renderCards();
        layoutMapStage(viewportWidth);
        layoutModal(viewportWidth);
        layoutCookieBanner(viewportWidth);
        updateCookieBannerVisibility();
      }

      function filterOptionMeta(kind, option) {
        if (option === 'Все') {
          return { icon: 'grid', color: '#5f6f7f' };
        }
        if (kind === 'category') {
          const palette = cardPalette(option);
          return { icon: palette.icon, color: palette.accent };
        }
        if (kind === 'status') {
          if (option === 'В работе') {
            return { icon: 'tool', color: '#d97706' };
          }
          if (option === 'План') {
            return { icon: 'calendar', color: '#2563eb' };
          }
          if (option === 'Завершен') {
            return { icon: 'check', color: '#15803d' };
          }
          if (option === 'Пауза') {
            return { icon: 'pause', color: '#b42318' };
          }
        }
        return { icon: 'grid', color: '#64748b' };
      }

      function renderFilterGroup(group, options, activeValue, setter, kind) {
        clearNode(group);
        const columns = activePanelInnerWidth < 332 ? 1 : 2;
        const columnGap = columns === 1 ? 0 : 12;
        const chipWidth = Math.floor((activePanelInnerWidth - columnGap) / columns);
        const columnWidth = chipWidth + columnGap;
        const rowHeight = 42;
        options.forEach((option, index) => {
          const meta = filterOptionMeta(kind, option);
          const x = (index % columns) * columnWidth;
          const y = Math.floor(index / columns) * rowHeight;
          const chip = createSvgElement('g', {
            transform: `translate(${x} ${y})`,
            class: `filter-chip ${activeValue === option ? 'is-active' : ''}`,
            tabindex: '0',
            role: 'button',
            'aria-pressed': activeValue === option ? 'true' : 'false'
          });
          chip.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(chipWidth), height: '30', rx: '13', class: 'filter-chip-bg' }));
          chip.appendChild(createSvgElement('circle', {
            cx: '16',
            cy: '15',
            r: '9',
            class: 'filter-chip-icon-bg',
            fill: meta.color,
            'fill-opacity': activeValue === option ? '0.22' : '0.14'
          }));
          appendMiniIcon(chip, meta.icon, 10, 9, activeValue === option ? '#ffffff' : meta.color, 12);
          const label = createSvgElement('text', { x: '30', y: '19', class: 'filter-chip-text' });
          label.textContent = truncateText(option, columns === 1 ? 24 : 16);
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

      function estimateFilterGroupHeight(optionsCount) {
        if (!optionsCount) {
          return 0;
        }
        const columns = activePanelInnerWidth < 332 ? 1 : 2;
        const rowHeight = 42;
        const chipHeight = 30;
        const rows = Math.max(1, Math.ceil(optionsCount / columns));
        return chipHeight + ((rows - 1) * rowHeight);
      }

      function panelSectionRegistry() {
        return {
          category: {
            header: sectionCategoryHeader,
            headerBg: sectionCategoryHeaderBg,
            summary: sectionCategorySummary,
            chevron: sectionCategoryChevron,
            body: sectionCategoryBody
          },
          status: {
            header: sectionStatusHeader,
            headerBg: sectionStatusHeaderBg,
            summary: sectionStatusSummary,
            chevron: sectionStatusChevron,
            body: sectionStatusBody
          },
          district: {
            header: sectionDistrictHeader,
            headerBg: sectionDistrictHeaderBg,
            summary: sectionDistrictSummary,
            chevron: sectionDistrictChevron,
            body: sectionDistrictBody
          }
        };
      }

      function sectionSummaryLabel(sectionKey) {
        if (sectionKey === 'category') {
          return truncateText(activeCategory || 'Все', 18);
        }
        if (sectionKey === 'status') {
          return truncateText(activeStatus || 'Все', 18);
        }
        return truncateText(activeDistrict || 'Все районы', 20);
      }

      function syncPanelSectionState(sectionKey) {
        const section = panelSectionRegistry()[sectionKey];
        if (!section) {
          return;
        }
        const expanded = Boolean(sectionExpandedState[sectionKey]);
        if (section.body) {
          section.body.classList.toggle('is-hidden', !expanded);
        }
        if (section.header) {
          section.header.classList.toggle('is-open', expanded);
          section.header.setAttribute('aria-expanded', expanded ? 'true' : 'false');
        }
        if (section.summary) {
          section.summary.textContent = sectionSummaryLabel(sectionKey);
        }
        if (section.chevron) {
          const chevronX = Math.max(0, activePanelInnerWidth - 20);
          const chevronY = 14;
          const rotation = expanded ? 180 : 0;
          section.chevron.setAttribute('transform', `translate(${chevronX} ${chevronY}) rotate(${rotation} 6 3)`);
        }
      }

      function updatePanelSectionSummaries() {
        ['category', 'status', 'district'].forEach(function (sectionKey) {
          syncPanelSectionState(sectionKey);
        });
      }

      function togglePanelSection(sectionKey) {
        sectionExpandedState[sectionKey] = !sectionExpandedState[sectionKey];
        syncPanelSectionState(sectionKey);
        applyResponsiveLayout();
        persistInterfacePrefs();
      }

      function cardPalette(category) {
        if (category === 'Образование') {
          return {
            bg: '#e8f1ff',
            accent: '#2563eb',
            accentDeep: '#1d4ed8',
            glow: '#93c5fd',
            soft: '#dbeafe',
            text: '#1d4ed8',
            short: 'ОБР',
            icon: 'book'
          };
        }
        if (category === 'Здравоохранение') {
          return {
            bg: '#dcfce7',
            accent: '#16a34a',
            accentDeep: '#15803d',
            glow: '#86efac',
            soft: '#bbf7d0',
            text: '#166534',
            short: 'МЕД',
            icon: 'cross'
          };
        }
        if (category === 'ЖКХ') {
          return {
            bg: '#fff1cf',
            accent: '#f59e0b',
            accentDeep: '#d97706',
            glow: '#fdba74',
            soft: '#fde68a',
            text: '#92400e',
            short: 'ЖКХ',
            icon: 'grid'
          };
        }
        return {
          bg: '#ffe4ef',
          accent: '#ec4899',
          accentDeep: '#db2777',
          glow: '#f9a8d4',
          soft: '#fbcfe8',
          text: '#9d174d',
          short: 'КУЛЬТ',
          icon: 'star'
        };
      }

      function cardVisibleTags(item) {
        const locality = String(item && item.locality ? item.locality : '').toLowerCase();
        const district = String(item && item.district ? item.district : '').toLowerCase();
        const excluded = new Set(['еао', 'соцобъект', 'объект', 'регион']);
        const selected = [];
        (item && Array.isArray(item.tags) ? item.tags : []).forEach(function (tag) {
          const value = String(tag || '').trim();
          const normalized = value.toLowerCase();
          if (
            !value
            || excluded.has(normalized)
            || normalized === locality
            || normalized === district
            || selected.includes(value)
          ) {
            return;
          }
          selected.push(value);
        });
        if (!selected.length && item && item.category) {
          selected.push(String(item.category));
        }
        return selected.slice(0, 2);
      }

      function appendCardThumbnail(card, item, x, y, size) {
        appendPreviewArtwork(card, item, x, y, size, true);
      }

      function filteredObjects() {
        return repairObjects.filter((item) => {
          const categoryMatches = activeCategory === 'Все' || item.category === activeCategory;
          const statusMatches = activeStatus === 'Все' || item.status === activeStatus;
          const districtMatches = !activeDistrict || item.district === activeDistrict;
          return categoryMatches && statusMatches && districtMatches;
        });
      }

      function getCardLayout(cardWidth) {
        const narrow = cardWidth < 320;
        const outerPadding = narrow ? 14 : 16;
        const thumbSize = narrow ? 94 : 106;
        const thumbX = outerPadding;
        const thumbY = outerPadding + 2;
        const textX = thumbX + thumbSize + (narrow ? 14 : 16);
        const contentWidth = Math.max(126, cardWidth - textX - outerPadding);
        return {
          narrow,
          outerPadding,
          thumbSize,
          thumbX,
          thumbY,
          textX,
          contentWidth,
          titleStartY: narrow ? 30 : 32,
          titleLineHeight: narrow ? 17 : 18,
          metaGap: 18,
          metaLineHeight: 14,
          footerHeight: 24,
          cardGap: 14,
          minHeight: narrow ? 188 : 196
        };
      }

      function buildCardMetric(item, cardWidth, cardLayout) {
        const palette = cardPalette(item.category);
        const statusColor = statusColors[item.status] || '#6b7280';
        const badgeWidth = Math.max(84, (item.status.length * (cardLayout.narrow ? 6.9 : 7.3)) + 28);
        const badgeLeft = cardWidth - badgeWidth - cardLayout.outerPadding;
        const titleLimit = Math.max(14, Math.floor((badgeLeft - cardLayout.textX - 12) / (cardLayout.narrow ? 6.15 : 6.55)));
        const titleLines = splitText(item.name, titleLimit, cardLayout.narrow ? 3 : 2);
        const titleFontSize = cardLayout.narrow ? 15 : 16;
        const titleLineHeight = cardLayout.narrow ? 16 : cardLayout.titleLineHeight;
        const titleBlockBottom = cardLayout.titleStartY + ((Math.max(titleLines.length, 1) - 1) * titleLineHeight);
        const meta1Y = titleBlockBottom + 6;
        const locationLimit = Math.max(18, Math.floor((cardLayout.contentWidth - 18) / (cardLayout.narrow ? 5.6 : 6.0)));
        const locationLines = splitText(`${item.locality} · ${item.district}`, locationLimit, cardLayout.narrow ? 2 : 1);
        const locationBlockBottom = meta1Y + ((Math.max(locationLines.length, 1) - 1) * cardLayout.metaLineHeight);
        const stageLimit = Math.max(18, Math.floor((cardLayout.contentWidth - 18) / (cardLayout.narrow ? 5.5 : 5.9)));
        const stageStartY = locationBlockBottom + cardLayout.metaGap;
        const stageLines = splitText(item.stage, stageLimit, cardLayout.narrow ? 3 : 2);
        const stageBlockBottom = stageStartY + ((Math.max(stageLines.length, 1) - 1) * cardLayout.metaLineHeight);
        const cardTags = cardVisibleTags(item);
        const tagsY = stageBlockBottom + 18;
        const tagLayout = measureTagChipLayout(cardTags, cardLayout.contentWidth, {
          item,
          compact: true,
          limit: 2,
          wrap: true,
          maxRows: 1
        });
        const footerY = tagsY + Math.max(tagLayout.height, 0) + 18;
        const cardHeight = Math.max(
          cardLayout.minHeight,
          footerY + cardLayout.footerHeight + cardLayout.outerPadding,
          cardLayout.thumbY + cardLayout.thumbSize + cardLayout.outerPadding
        );
        return {
          item,
          palette,
          statusColor,
          badgeWidth,
          badgeLeft,
          titleLines,
          titleFontSize,
          titleLineHeight,
          meta1Y,
          locationLines,
          stageStartY,
          stageLines,
          cardTags,
          tagsY,
          tagLayout,
          footerY,
          cardHeight,
          offsetY: 0
        };
      }

      function renderCards() {
        const visibleObjects = filteredObjects();
        const cardWidth = activeCardsViewportWidth;
        const cardLayout = getCardLayout(cardWidth);
        clearNode(cardsContainer);
        cardsCounter.textContent = `${visibleObjects.length} шт.`;
        renderDistrictCharts(visibleObjects);

        if (!visibleObjects.length) {
          cardsContentHeight = 0;
          cardsScrollMax = 0;
          cardsScrollTop = 0;
          const emptyState = createSvgElement('g', { transform: 'translate(0 0)' });
          emptyState.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: '96', rx: '18', class: 'card-bg' }));
          const emptyTitle = createSvgElement('text', { x: '18', y: '34', class: 'card-title' });
          emptyTitle.textContent = 'Нет объектов по текущим фильтрам';
          emptyState.appendChild(emptyTitle);
          const emptyMeta = createSvgElement('text', { x: '18', y: '58', class: 'card-meta' });
          emptyMeta.textContent = 'Смените статус, категорию или снимите районный фильтр.';
          emptyState.appendChild(emptyMeta);
          cardsContainer.appendChild(emptyState);
          syncCardsScrollThumb();
          return;
        }

        const cardMetrics = visibleObjects.map((item) => buildCardMetric(item, cardWidth, cardLayout));
        let totalHeight = 0;
        cardMetrics.forEach((metric, index) => {
          metric.offsetY = totalHeight;
          totalHeight += metric.cardHeight + (index === cardMetrics.length - 1 ? 0 : cardLayout.cardGap);
        });
        cardsContentHeight = totalHeight;
        cardsScrollMax = Math.max(0, cardsContentHeight - cardsViewportHeight);
        cardsScrollTop = clampCardsScroll(cardsScrollTop);

        cardMetrics.forEach((metric) => {
          const top = metric.offsetY - cardsScrollTop;
          const bottom = top + metric.cardHeight;
          if (bottom < -12 || top > cardsViewportHeight + 12) {
            return;
          }

          const {
            item,
            palette,
            statusColor,
            badgeWidth,
            badgeLeft,
            titleLines,
            titleFontSize,
            titleLineHeight,
            meta1Y,
            locationLines,
            stageStartY,
            stageLines,
            cardTags,
            tagsY,
            tagLayout,
            footerY,
            cardHeight
          } = metric;

          const card = createSvgElement('g', {
            transform: `translate(0 ${top})`,
            class: 'object-card',
            tabindex: '0',
            role: 'button',
            'aria-label': `Открыть карточку объекта ${item.name}`
          });
          card.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(cardWidth), height: String(cardHeight), rx: '20', class: 'card-bg' }));
          card.appendChild(createSvgElement('rect', {
            x: '0',
            y: '0',
            width: '8',
            height: String(cardHeight),
            rx: '20',
            fill: palette.accent
          }));
          card.appendChild(createSvgElement('rect', {
            x: '10',
            y: '10',
            width: String(cardWidth - 20),
            height: String(cardHeight - 20),
            rx: '18',
            class: 'card-inner-shell'
          }));
          appendCardThumbnail(card, item, cardLayout.thumbX, cardLayout.thumbY, cardLayout.thumbSize);

          appendTextLines(
            card,
            titleLines,
            cardLayout.textX,
            cardLayout.titleStartY,
            'card-title',
            titleLineHeight,
            titleFontSize !== 16 ? { style: `font-size:${titleFontSize}px` } : null
          );

          appendMiniIcon(card, 'pin', cardLayout.textX, meta1Y - 10, '#7f8b99', 10);
          appendTextLines(card, locationLines, cardLayout.textX + 16, meta1Y, 'card-meta', cardLayout.metaLineHeight);

          appendMiniIcon(card, palette.icon, cardLayout.textX, stageStartY - 10, palette.accent, 10);
          appendTextLines(card, stageLines, cardLayout.textX + 16, stageStartY, 'card-meta subtle', cardLayout.metaLineHeight);

          card.appendChild(createSvgElement('rect', {
            x: String(badgeLeft),
            y: '18',
            width: String(badgeWidth),
            height: '24',
            rx: '12',
            fill: statusColor,
            'fill-opacity': '0.14',
            stroke: statusColor,
            'stroke-opacity': '0.42'
          }));
          const badgeText = createSvgElement('text', {
            x: String(badgeLeft + (badgeWidth / 2)),
            y: '34',
            class: 'status-badge-text',
            fill: statusColor
          });
          badgeText.textContent = item.status;
          card.appendChild(badgeText);

          appendTagChips(card, cardTags, cardLayout.textX, tagsY, cardLayout.contentWidth, {
            item,
            compact: true,
            limit: 2,
            wrap: true,
            maxRows: 1,
            layout: tagLayout
          });

          card.appendChild(createSvgElement('line', {
            x1: String(cardLayout.textX),
            y1: String(footerY - 10),
            x2: String(cardWidth - cardLayout.outerPadding),
            y2: String(footerY - 10),
            stroke: '#dde5ee',
            'stroke-width': '1'
          }));

          appendMiniIcon(card, 'calendar', cardLayout.textX, footerY, '#6f7f90', 10);
          const yearText = createSvgElement('text', { x: String(cardLayout.textX + 16), y: String(footerY + 9), class: 'card-footer-text' });
          yearText.textContent = `Период ${item.year}`;
          card.appendChild(yearText);

          const progressWidth = 62;
          card.appendChild(createSvgElement('rect', {
            x: String(cardWidth - progressWidth - cardLayout.outerPadding),
            y: String(footerY - 5),
            width: String(progressWidth),
            height: '24',
            rx: '12',
            fill: palette.accentDeep
          }));
          const progressText = createSvgElement('text', {
            x: String(cardWidth - (progressWidth / 2) - cardLayout.outerPadding),
            y: String(footerY + 11),
            class: 'card-footer-pill-text'
          });
          progressText.textContent = `${item.progress || 0}%`;
          card.appendChild(progressText);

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

        visibleCardLimit = Math.max(1, visibleObjects.length);
        syncCardsScrollThumb();
      }

      function renderFilters() {
        const categories = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.category))));
        const statuses = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.status))));
        currentCategoryOptionsCount = categories.length;
        currentStatusOptionsCount = statuses.length;
        renderFilterGroup(categoryGroup, categories, activeCategory, function (option) {
          activeCategory = option;
          cardsScrollTop = 0;
          applyResponsiveLayout();
          persistInterfacePrefs();
        }, 'category');
        renderFilterGroup(statusGroup, statuses, activeStatus, function (option) {
          activeStatus = option;
          cardsScrollTop = 0;
          applyResponsiveLayout();
          persistInterfacePrefs();
        }, 'status');
        updatePanelSectionSummaries();
      }

      [
        ['category', sectionCategoryHeader],
        ['status', sectionStatusHeader],
        ['district', sectionDistrictHeader]
      ].forEach(function (entry) {
        const sectionKey = entry[0];
        const header = entry[1];
        if (!header) {
          return;
        }
        header.addEventListener('click', function () {
          togglePanelSection(sectionKey);
        });
        header.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            togglePanelSection(sectionKey);
          }
        });
      });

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

      [cardsViewportBg, cardsScrollViewport].forEach((node) => {
        if (!node) {
          return;
        }
        node.addEventListener('wheel', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          event.preventDefault();
          scrollCardsBy(event.deltaY);
        }, { passive: false });
      });

      if (cardsScrollTrack) {
        cardsScrollTrack.addEventListener('click', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          const rect = cardsScrollTrack.getBoundingClientRect();
          const ratio = Math.max(0, Math.min(1, (event.clientY - rect.top) / Math.max(1, rect.height)));
          setCardsScroll(ratio * cardsScrollMax, true);
        });
      }

      if (cardsScrollThumb) {
        cardsScrollThumb.addEventListener('mousedown', function (event) {
          if (cardsScrollMax <= 0) {
            return;
          }
          event.preventDefault();
          isDraggingCardsScroll = true;
          const thumbRect = cardsScrollThumb.getBoundingClientRect();
          cardsDragOffset = event.clientY - thumbRect.top;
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
          persistInterfacePrefs();
        });
        button.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            applyLegendPreset(presetName);
            applyResponsiveLayout();
            persistInterfacePrefs();
          }
        });
      });

      toggles.forEach((toggle) => {
        toggle.addEventListener('click', function () {
          setToggleState(toggle, toggle.classList.contains('is-off'));
          activeLegendPreset = null;
          syncPresetButtons();
          applyResponsiveLayout();
          persistInterfacePrefs();
        });
        toggle.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setToggleState(toggle, toggle.classList.contains('is-off'));
            activeLegendPreset = null;
            syncPresetButtons();
            applyResponsiveLayout();
            persistInterfacePrefs();
          }
        });
      });

      if (cookieAcceptButton) {
        cookieAcceptButton.addEventListener('click', function () {
          cookieConsentMode = 'accepted';
          setCookie(consentCookieName, cookieConsentMode, 180);
          persistInterfacePrefs();
          updateCookieBannerVisibility();
        });
        cookieAcceptButton.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            cookieConsentMode = 'accepted';
            setCookie(consentCookieName, cookieConsentMode, 180);
            persistInterfacePrefs();
            updateCookieBannerVisibility();
          }
        });
      }

      if (cookieEssentialButton) {
        cookieEssentialButton.addEventListener('click', function () {
          cookieConsentMode = 'essential';
          setCookie(consentCookieName, cookieConsentMode, 180);
          deleteCookie(prefsCookieName);
          updateCookieBannerVisibility();
        });
        cookieEssentialButton.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            cookieConsentMode = 'essential';
            setCookie(consentCookieName, cookieConsentMode, 180);
            deleteCookie(prefsCookieName);
            updateCookieBannerVisibility();
          }
        });
      }

      restoreInterfacePrefs();
      applyInitialLegendState();
      syncActiveDistrictOutline();
      updateDistrictFilter();
      syncPresetButtons();
      applyResponsiveLayout();
      window.addEventListener('keydown', function (event) {
        if (event.key === 'Escape' && activeModalObject) {
          closeObjectModal();
          return;
        }
        if (!activeModalObject) {
          return;
        }
        if (event.key === 'ArrowLeft') {
          event.preventDefault();
          setModalPhotoIndex(activeModalPhotoIndex - 1);
        }
        if (event.key === 'ArrowRight') {
          event.preventDefault();
          setModalPhotoIndex(activeModalPhotoIndex + 1);
        }
      });
      window.addEventListener('mousemove', function (event) {
        if (!isDraggingCardsScroll || !cardsScrollTrack || !cardsScrollThumb) {
          return;
        }
        const rect = cardsScrollTrack.getBoundingClientRect();
        const thumbHeight = Number(cardsScrollThumb.getAttribute('height') || '0') || 0;
        const travel = Math.max(1, rect.height - thumbHeight);
        const thumbY = Math.max(0, Math.min(travel, event.clientY - rect.top - cardsDragOffset));
        const ratio = thumbY / travel;
        setCardsScroll(ratio * cardsScrollMax, true);
      });
      window.addEventListener('mouseup', function () {
        isDraggingCardsScroll = false;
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
    <clipPath id="cards-viewport-clip" clipPathUnits="userSpaceOnUse">
      <rect id="cards-viewport-clip-rect" x="0" y="0" width="{panel_inner_width - 28}" height="396" rx="16" />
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
      font-size: 20px;
      font-weight: 700;
      fill: #3f3118;
    }}
    .legend-item {{
      font-size: 11px;
      fill: #4a4032;
    }}
    .legend-note {{
      font-size: 10px;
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
    .panel-section-header {{
      cursor: pointer;
    }}
    .panel-section-header-bg {{
      fill: #f6f9fb;
      stroke: #d7e0e8;
      stroke-width: 1;
    }}
    .panel-section-header:hover .panel-section-header-bg,
    .panel-section-header:focus-visible .panel-section-header-bg,
    .panel-section-header.is-open .panel-section-header-bg {{
      fill: #edf3f8;
      stroke: #b8c9d8;
    }}
    .panel-section-summary {{
      font-size: 11px;
      font-weight: 700;
      fill: #6a7c8f;
      text-anchor: end;
    }}
    .panel-section-chevron {{
      fill: none;
      stroke: #5e7184;
      stroke-width: 1.8;
      stroke-linecap: round;
      stroke-linejoin: round;
      pointer-events: none;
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
      fill: #f7fafc;
      stroke: #d5dee8;
      stroke-width: 1;
    }}
    .filter-chip-icon-bg {{
      transition: fill-opacity 0.16s ease;
    }}
    .cards-viewport-bg {{
      fill: rgba(245, 248, 251, 0.92);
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
    .cards-scroll-track {{
      fill: rgba(203, 213, 225, 0.68);
    }}
    .cards-scroll-thumb {{
      fill: #7b93ab;
      cursor: grab;
    }}
    .cards-scroll-thumb:active {{
      cursor: grabbing;
    }}
    .rail-line {{
      stroke-dasharray: 5 4;
      vector-effect: non-scaling-stroke;
      pointer-events: none;
    }}
    .card-bg {{
      fill: #ffffff;
      stroke: #d9e3ed;
      stroke-width: 1.1;
    }}
    .card-inner-shell {{
      fill: rgba(247, 250, 252, 0.72);
      stroke: rgba(231, 238, 244, 0.94);
      stroke-width: 1;
    }}
    .object-card {{
      cursor: pointer;
    }}
    .object-card:hover .card-bg,
    .object-card:focus-visible .card-bg {{
      fill: #ffffff;
      stroke: #9ebee4;
    }}
    .card-title {{
      font-size: 16px;
      font-weight: 800;
      fill: #1f2d3b;
    }}
    .card-meta {{
      font-size: 11.5px;
      font-weight: 700;
      fill: #516174;
    }}
    .card-meta.subtle {{
      font-weight: 600;
      fill: #718093;
    }}
    .status-badge-text {{
      font-size: 10.5px;
      font-weight: 800;
      text-anchor: middle;
    }}
    .card-year {{
      font-size: 10px;
      font-weight: 700;
      fill: #5c6a77;
    }}
    .card-footer-text {{
      font-size: 10.5px;
      font-weight: 700;
      fill: #607085;
    }}
    .card-footer-pill-text {{
      font-size: 10.5px;
      font-weight: 800;
      fill: #ffffff;
      text-anchor: middle;
    }}
    .card-tag-text {{
      font-size: 9.5px;
      font-weight: 700;
      text-anchor: start;
      dominant-baseline: middle;
    }}
    .card-thumb-emblem {{
      font-size: 11px;
      font-weight: 700;
      text-anchor: middle;
      letter-spacing: 0.4px;
    }}
    .card-thumb-pill-text {{
      font-size: 10.5px;
      font-weight: 800;
      text-anchor: middle;
    }}
    .card-thumb-locality-text {{
      font-size: 11px;
      font-weight: 700;
      text-anchor: middle;
    }}
    .card-thumb-title {{
      font-size: 12px;
      font-weight: 700;
      fill: #ffffff;
      text-anchor: middle;
    }}
    .card-thumb-subtitle {{
      font-size: 10px;
      fill: #697a8b;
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
      fill: #ffffff;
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
    #object-modal-close:hover .modal-close-bg,
    #object-modal-close:focus-visible .modal-close-bg {{
      fill: #eef4f8;
      stroke: rgba(80, 108, 136, 0.44);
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
      text-anchor: start;
      dominant-baseline: middle;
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
    .modal-gallery-shell {{
      fill: #f7fafc;
      stroke: #dbe5ef;
      stroke-width: 1;
    }}
    .modal-gallery-frame {{
      fill: #eef3f8;
      stroke: rgba(74, 92, 111, 0.14);
      stroke-width: 1;
    }}
    .modal-gallery-image {{
      pointer-events: none;
    }}
    .modal-gallery-overlay {{
      fill: rgba(15, 23, 42, 0.58);
      stroke: rgba(255, 255, 255, 0.12);
      stroke-width: 1;
    }}
    .modal-gallery-stage {{
      font-size: 11px;
      font-weight: 700;
      fill: rgba(255, 255, 255, 0.92);
    }}
    .modal-photo-caption {{
      font-size: 13px;
      font-weight: 700;
      fill: #243445;
    }}
    .modal-photo-date {{
      font-size: 11px;
      font-weight: 700;
      fill: #6b7a8b;
      text-anchor: end;
    }}
    .modal-slider-button {{
      cursor: pointer;
    }}
    .modal-slider-button-bg {{
      fill: rgba(255, 255, 255, 0.9);
      stroke: rgba(47, 65, 83, 0.18);
      stroke-width: 1;
    }}
    .modal-slider-button-icon {{
      fill: none;
      stroke: #223244;
      stroke-width: 2.1;
      stroke-linecap: round;
      stroke-linejoin: round;
    }}
    .modal-slider-button:hover .modal-slider-button-bg,
    .modal-slider-button:focus-visible .modal-slider-button-bg {{
      fill: rgba(255, 255, 255, 0.98);
      stroke: rgba(28, 62, 97, 0.34);
    }}
    .modal-slider-dot {{
      fill: rgba(110, 127, 145, 0.34);
    }}
    .modal-slider-dot.is-active {{
      fill: #1c7ed6;
    }}
    .modal-status-badge-text {{
      font-size: 11px;
      font-weight: 800;
      text-anchor: middle;
    }}
    .cookie-banner-bg {{
      fill: rgba(255, 255, 255, 0.98);
      stroke: #d7e0e8;
      stroke-width: 1.2;
      filter: url(#shadow);
    }}
    .cookie-banner-title {{
      font-size: 15px;
      font-weight: 800;
      fill: #203244;
    }}
    .cookie-banner-copy {{
      font-size: 11px;
      fill: #495a6b;
    }}
    .cookie-banner-note {{
      font-size: 10px;
      fill: #778699;
    }}
    .cookie-button-primary-bg {{
      fill: #183b56;
      stroke: #183b56;
      stroke-width: 1;
    }}
    .cookie-button-primary-text {{
      font-size: 11px;
      font-weight: 700;
      fill: #ffffff;
      text-anchor: middle;
    }}
    .cookie-button-secondary-bg {{
      fill: #eef3f8;
      stroke: rgba(132, 150, 171, 0.38);
      stroke-width: 1;
    }}
    .cookie-button-secondary-text {{
      font-size: 11px;
      font-weight: 700;
      fill: #324657;
      text-anchor: middle;
    }}
    #cookie-accept:hover .cookie-button-primary-bg,
    #cookie-accept:focus-visible .cookie-button-primary-bg {{
      fill: #214c6d;
      stroke: #214c6d;
    }}
    #cookie-essential:hover .cookie-button-secondary-bg,
    #cookie-essential:focus-visible .cookie-button-secondary-bg {{
      fill: #e3edf7;
      stroke: rgba(88, 116, 145, 0.42);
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
      font-size: 10px;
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
      font-size: 10px;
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
      font-size: 18px;
    }}
    #legend-panel.is-compact .legend-note {{
      font-size: 9px;
    }}
    #legend-panel.is-compact .legend-item {{
      font-size: 10.5px;
    }}
    #legend-panel.is-compact .legend-preset-text {{
      font-size: 9.5px;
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
      <g id="layer-roads">
        {"".join(road_casing_paths)}
        {"".join(road_fill_paths)}
      </g>
      <g id="layer-railways">
        {"".join(rail_paths)}
      </g>
      <g id="layer-waters">
        {"".join(water_paths)}
      </g>
      <g id="layer-waterways">
        {"".join(waterway_paths)}
      </g>
      <g id="layer-district-borders">
        {"".join(district_border_paths)}
      </g>
    </g>
    {region_outline_path}
    {active_district_outline}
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
    <g id="layer-district-charts">
      {"".join(district_chart_slots)}
    </g>
  </g>
  {legend}
  {object_modal}
  {cookie_banner}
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
    region, districts, settlements, waterways, transportways, waters = build_shapes(nodes, ways, relations)
    render_svg(region, districts, settlements, waterways, transportways, waters, args.width, args.height, args.output)

    print(f"SVG generated: {args.output.resolve()}")
    print(f"Cache: {args.cache.resolve()}")
    print(
        "Districts: "
        f"{len(districts)}, settlements: {len(settlements)}, waterways: {len(waterways)}, "
        f"transportways: {len(transportways)}, water bodies: {len(waters)}"
    )


if __name__ == "__main__":
    main()
