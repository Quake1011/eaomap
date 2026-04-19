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

from app.svg_assets import load_static_text, render_template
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
OVERPASS_QUERY_VERSION = 4

OVERPASS_QUERY = f"""
[out:json][timeout:300];
rel({REGION_RELATION_ID})->.region;
.region map_to_area->.regionArea;
node(area.regionArea)["place"~"city|town|village|hamlet"]["name"]->.settlements;
(
  .region;
  rel(area.regionArea)["boundary"="administrative"]["admin_level"="6"];
  .settlements;
  way(area.regionArea)["highway"~"motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street"];
  way(area.regionArea)["railway"~"rail|narrow_gauge|light_rail"];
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


NOTABLE_BUILDING_TYPES = {
    "apartments",
    "cathedral",
    "chapel",
    "church",
    "civic",
    "college",
    "commercial",
    "construction",
    "dormitory",
    "government",
    "grandstand",
    "hospital",
    "hotel",
    "industrial",
    "kindergarten",
    "mosque",
    "museum",
    "office",
    "public",
    "retail",
    "school",
    "sports_centre",
    "stadium",
    "supermarket",
    "synagogue",
    "train_station",
    "transportation",
    "university",
    "warehouse",
}

MINOR_BUILDING_TYPES = {
    "barn",
    "bunker",
    "cabin",
    "farm_auxiliary",
    "garage",
    "garages",
    "greenhouse",
    "hangar",
    "hut",
    "kiosk",
    "roof",
    "service",
    "shed",
    "sty",
    "toilets",
    "transformer_tower",
}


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


def normalize_lookup_key(value: str) -> str:
    normalized = fix_mojibake(str(value)).strip().lower().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", "", normalized)


def stable_text_seed(value: str) -> int:
    normalized = normalize_lookup_key(value) or str(value)
    total = 0
    for index, char in enumerate(normalized):
        total += (index + 1) * ord(char)
    return total or 17


def spread_object_point(origin: tuple[float, float], anchor_key: str, object_index: int) -> tuple[float, float]:
    if object_index <= 0:
        return round(origin[0], 2), round(origin[1], 2)

    seed = stable_text_seed(anchor_key)
    micro_group_size = 4
    micro_cluster_index = object_index // micro_group_size
    slot_index = object_index % micro_group_size
    cluster_ring = micro_cluster_index // 6

    cluster_angle = math.radians((seed * 7 + (micro_cluster_index * 53)) % 360)
    cluster_radius = 10.0 + ((seed % 5) * 1.4) + (cluster_ring * 11.0)
    cluster_center_x = origin[0] + (math.cos(cluster_angle) * cluster_radius)
    cluster_center_y = origin[1] + (math.sin(cluster_angle) * cluster_radius)

    slot_angle = math.radians(((seed // 3) + (slot_index * 90) + (micro_cluster_index * 17)) % 360)
    slot_radius = 2.4 + ((slot_index % 2) * 1.2)

    return (
        round(cluster_center_x + (math.cos(slot_angle) * slot_radius), 2),
        round(cluster_center_y + (math.sin(slot_angle) * slot_radius), 2),
    )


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
                "likes": max(0, int(item.get("likes", 0) or 0)),
                "dislikes": max(0, int(item.get("dislikes", 0) or 0)),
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


def default_base_repair_objects() -> list[dict[str, object]]:
    return [
        {
            "name": "Областная поликлиника",
            "category": "Здравоохранение",
            "district": "городской округ Биробиджан",
            "locality": "Биробиджан",
            "status": "В работе",
            "year": "2026",
            "stage": "Фасад и инженерные сети",
        },
        {
            "name": "Школа № 5",
            "category": "Образование",
            "district": "городской округ Биробиджан",
            "locality": "Биробиджан",
            "status": "План",
            "year": "2026",
            "stage": "Подготовка сметы",
        },
        {
            "name": "Дом культуры",
            "category": "Культура",
            "district": "Октябрьский район",
            "locality": "Амурзет",
            "status": "План",
            "year": "2026",
            "stage": "Окна и кровля",
        },
        {
            "name": "Центральная котельная",
            "category": "ЖКХ",
            "district": "Смидовичский район",
            "locality": "Смидович",
            "status": "В работе",
            "year": "2026",
            "stage": "Замена оборудования",
        },
        {
            "name": "Школа с. Валдгейм",
            "category": "Образование",
            "district": "Биробиджанский район",
            "locality": "Валдгейм",
            "status": "Завершен",
            "year": "2025",
            "stage": "Капремонт завершён",
        },
        {
            "name": "Районная больница",
            "category": "Здравоохранение",
            "district": "Ленинский район",
            "locality": "Ленинское",
            "status": "Пауза",
            "year": "2026",
            "stage": "Ожидание корректировки проекта",
        },
        {
            "name": "Дом культуры",
            "category": "Культура",
            "district": "Облученский район",
            "locality": "Облучье",
            "status": "В работе",
            "year": "2026",
            "stage": "Внутренние помещения",
        },
        {
            "name": "Детский сад",
            "category": "Образование",
            "district": "Смидовичский район",
            "locality": "Николаевка",
            "status": "План",
            "year": "2026",
            "stage": "Подрядчик на отборе",
        },
        {
            "name": "Теплотрасса квартала Южный",
            "category": "ЖКХ",
            "district": "городской округ Биробиджан",
            "locality": "Биробиджан",
            "status": "В работе",
            "year": "2026",
            "stage": "Замена участка магистрали",
        },
        {
            "name": "Сельский клуб",
            "category": "Культура",
            "district": "Ленинский район",
            "locality": "Бабстово",
            "status": "Завершен",
            "year": "2025",
            "stage": "Сдан в эксплуатацию",
        },
        {
            "name": "Школьный корпус",
            "category": "Образование",
            "district": "Облученский район",
            "locality": "Теплоозёрск",
            "status": "Пауза",
            "year": "2026",
            "stage": "Требуется пересчёт сметы",
        },
        {
            "name": "Водозаборный узел",
            "category": "ЖКХ",
            "district": "Октябрьский район",
            "locality": "Амурзет",
            "status": "В работе",
            "year": "2026",
            "stage": "Модернизация насосной",
        },
    ]


def default_repair_objects(target_count: int = 144) -> list[dict[str, object]]:
    expanded = expand_demo_repair_objects(default_base_repair_objects(), target_count=target_count)
    return normalize_strings(enrich_repair_objects(expanded))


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


def polyline_length(points: list[tuple[float, float]]) -> float:
    if len(points) < 2:
        return 0.0
    return sum(math.dist(points[index - 1], points[index]) for index in range(1, len(points)))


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
    return None


def is_notable_building(tags: dict[str, str]) -> bool:
    building_type = tags.get("building", "")
    if building_type in NOTABLE_BUILDING_TYPES:
        return True
    return any(
        tags.get(key)
        for key in ("name", "amenity", "tourism", "shop", "office", "craft", "leisure", "historic", "man_made")
    ) or tags.get("railway") in {"station", "halt"}


def should_render_building(tags: dict[str, str]) -> bool:
    building_type = tags.get("building", "")
    if is_notable_building(tags):
        return True
    if building_type in MINOR_BUILDING_TYPES:
        return False
    return building_type not in {"yes", "house", "detached", "semidetached_house", "terrace"}


def building_min_render_span(tags: dict[str, str]) -> float:
    return 0.0 if is_notable_building(tags) else 0.04


def transport_simplify_tolerance(transport_type: str) -> float:
    return {
        "motorway": 1.25,
        "primary": 1.45,
        "secondary": 1.8,
        "local": 2.35,
        "rail": 1.7,
    }.get(transport_type, 1.4)


def transport_min_render_length(transport_type: str) -> float:
    return {
        "motorway": 5.0,
        "primary": 5.0,
        "secondary": 7.0,
        "local": 10.0,
        "rail": 9.0,
    }.get(transport_type, 6.0)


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

    buildings: list[PolygonShape] = []
    for relation in relations.values():
        if not relation.tags.get("building"):
            continue
        outers, inners = relation_rings(relation, ways, nodes)
        if outers:
            buildings.append(
                PolygonShape(
                    name=relation.tags.get("name:ru") or relation.tags.get("name") or f"building-{relation.relation_id}",
                    outers=outers,
                    inners=inners,
                    tags=relation.tags,
                )
            )

    for way in ways.values():
        if not way.tags.get("building"):
            continue
        if len(way.node_ids) < 4 or way.node_ids[0] != way.node_ids[-1]:
            continue
        ring = close_ring(nodes_to_coords(way.node_ids, nodes))
        if len(ring) < 4:
            continue
        buildings.append(
            PolygonShape(
                name=way.tags.get("name:ru") or way.tags.get("name") or f"building-{way.way_id}",
                outers=[ring],
                inners=[],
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
            {"motorway": 0, "primary": 1, "secondary": 2, "local": 3, "rail": 4}.get(
                classify_transportway(item.tags) or "",
                5,
            ),
            -(polyline_length(item.points)),
            item.name,
        )
    )
    buildings.sort(
        key=lambda item: (
            0 if is_notable_building(item.tags) else 1,
            -(abs(polygon_area(max(item.outers, key=lambda ring: abs(polygon_area(ring))))) if item.outers else 0.0),
            item.name,
        )
    )
    waters.sort(key=lambda item: item.name)
    return region, districts, settlements, waterways, transportways, buildings, waters


def render_svg(
    region: PolygonShape,
    districts: list[PolygonShape],
    settlements: list[Settlement],
    waterways: list[PolylineShape],
    transportways: list[PolylineShape],
    buildings: list[PolygonShape],
    waters: list[PolygonShape],
    width: int,
    height: int,
    output_path: Path,
    repair_objects: list[dict[str, object]] | None = None,
) -> list[dict[str, object]]:
    outer_margin = 18
    map_left_padding = outer_margin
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
    projected_width = max(1e-9, max_x - min_x)
    projected_height = max(1e-9, max_y - min_y)
    uniform_scale = min(drawable_width / projected_width, drawable_height / projected_height)
    projected_drawn_width = projected_width * uniform_scale
    projected_drawn_height = projected_height * uniform_scale
    centered_left = map_left_padding + ((drawable_width - projected_drawn_width) / 2)
    centered_top = map_top_padding + ((drawable_height - projected_drawn_height) / 2)

    def project_svg_point(lon: float, lat: float) -> tuple[float, float]:
        projected_x, projected_y = project_mercator(lon, lat)
        x = centered_left + ((projected_x - min_x) * uniform_scale)
        y = centered_top + ((max_y - projected_y) * uniform_scale)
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
    transportway_projected: list[PolylineShape] = []
    for transportway in transportways:
        transport_type = classify_transportway(transportway.tags)
        if not transport_type:
            continue
        projected_points = project_points(transportway.points)
        simplified_points = simplify_points(projected_points, transport_simplify_tolerance(transport_type))
        if len(simplified_points) < 2:
            continue
        if polyline_length(simplified_points) < transport_min_render_length(transport_type):
            continue
        transportway_projected.append(
            PolylineShape(
                name=transportway.name,
                points=simplified_points,
                tags=transportway.tags,
            )
        )

    building_projected: list[PolygonShape] = []
    for building in buildings:
        if not should_render_building(building.tags):
            continue
        projected_outers = [simplify_ring(project_points(ring), 0.3) for ring in building.outers]
        projected_inners = [simplify_ring(project_points(ring), 0.3) for ring in building.inners]
        if not projected_outers:
            continue
        main_outer = max(projected_outers, key=lambda ring: abs(polygon_area(ring)))
        min_box_x, min_box_y, max_box_x, max_box_y = ring_bbox(main_outer)
        footprint_span = max(max_box_x - min_box_x, max_box_y - min_box_y)
        if footprint_span < building_min_render_span(building.tags):
            continue
        building_projected.append(
            PolygonShape(
                name=building.name,
                outers=projected_outers,
                inners=projected_inners,
                tags=building.tags,
            )
        )

    settlement_projected: list[Settlement] = []
    for settlement in settlements:
        x, y = project_svg_point(settlement.lon, settlement.lat)
        settlement_projected.append(Settlement(name=settlement.name, lon=x, lat=y, tags=settlement.tags))

    region_path = " ".join(svg_path_from_ring(ring) for ring in region_projected.outers + region_projected.inners)
    chart_category_colors = normalize_strings(
        {
            "РћР±СЂР°Р·РѕРІР°РЅРёРµ": "#2d63c8",
            "Р—РґСЂР°РІРѕРѕС…СЂР°РЅРµРЅРёРµ": "#13937b",
            "Р–РљРҐ": "#d97a2b",
            "РљСѓР»СЊС‚СѓСЂР°": "#b44f7f",
        }
    )

    district_layouts: list[dict[str, object]] = []
    for district, _color in district_projected:
        label_ring = max(district.outers, key=lambda ring: abs(polygon_area(ring)))
        x, y = polygon_centroid(label_ring)
        min_box_x, min_box_y, max_box_x, max_box_y = ring_bbox(label_ring)
        shortest_side = min(max_box_x - min_box_x, max_box_y - min_box_y)
        chart_radius = 23.0 if shortest_side < 80 else 28.0 if shortest_side < 130 else 34.0
        chart_y = y
        label_y = chart_y + chart_radius + 22.0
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
            f'<text x="{label_x:.2f}" y="{label_y:.2f}" class="district-label" data-district="{escape_xml(district.name)}" style="font-size:{font_size}px" tabindex="0" role="button" aria-label="Выбрать район {escape_xml(district.name)}">{escape_xml(district.name)}</text>'
        )
        district_chart_slots.append(
            f'<g class="district-chart-slot" data-district="{escape_xml(district.name)}" data-radius="{float(layout["chart_radius"]):.2f}" transform="translate({float(layout["chart_x"]):.2f} {float(layout["chart_y"]):.2f})" tabindex="0" role="button" aria-label="Выбрать район {escape_xml(district.name)}"></g>'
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
    river_labels: list[str] = []

    district_paths = []
    district_border_paths = []
    district_overlays = []
    inactive_district_overlays = []
    for index, (district, color) in enumerate(district_projected):
        path = " ".join(svg_path_from_ring(ring) for ring in district.outers + district.inners)
        district_paths.append(
            f'<path class="district-fill" data-district="{escape_xml(district.name)}" data-fill="{color}" data-fill-opacity="0.40" d="{path}" fill="{color}" fill-opacity="0.40" stroke="none" fill-rule="evenodd" />'
        )
        district_border_paths.append(
            f'<path class="district-border" data-district="{escape_xml(district.name)}" data-stroke="#ffffff" data-stroke-opacity="1" d="{path}" fill="none" stroke="#ffffff" stroke-opacity="1" stroke-width="2.2" stroke-linejoin="round" fill-rule="evenodd" />'
        )
        district_overlays.append(
            f'<path id="district-zone-{index}" class="district-zone" data-name="{escape_xml(district.name)}" d="{path}" fill="#ffffff" fill-opacity="0.001" stroke="transparent" stroke-width="6" stroke-linecap="round" stroke-linejoin="round" fill-rule="evenodd" focusable="false"><title>{escape_xml(district.name)}</title></path>'
        )
        inactive_district_overlays.append(
            f'<path class="inactive-district-overlay" data-district="{escape_xml(district.name)}" d="{path}" fill="#d6dae1" fill-opacity="0.76" stroke="none" fill-rule="evenodd" />'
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

    road_segments: dict[str, dict[str, list[str]]] = {
        "motorway": {"casing": [], "fill": []},
        "primary": {"casing": [], "fill": []},
        "secondary": {"casing": [], "fill": []},
        "local": {"casing": [], "fill": []},
    }
    rail_segments: list[str] = []
    for transportway in transportway_projected:
        if len(transportway.points) < 2:
            continue
        transport_type = classify_transportway(transportway.tags)
        if not transport_type:
            continue
        path_data = svg_path_from_polyline(transportway.points)
        if transport_type == "rail":
            rail_segments.append(path_data)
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
        }.get(transport_type)
        if not style:
            continue
        road_segments[transport_type]["casing"].append(path_data)
        road_segments[transport_type]["fill"].append(path_data)

    road_casing_paths: list[str] = []
    road_fill_paths: list[str] = []
    road_style_map = {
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
    }
    for transport_type in ["motorway", "primary", "secondary", "local"]:
        type_segments = road_segments[transport_type]
        if not type_segments["casing"]:
            continue
        casing_color, casing_width, casing_opacity = road_style_map[transport_type]["casing"]
        fill_color, fill_width, fill_opacity = road_style_map[transport_type]["fill"]
        merged_path_data = " ".join(type_segments["casing"])
        road_casing_paths.append(
            f'<path d="{merged_path_data}" class="road-casing-line road-{transport_type}" fill="none" stroke="{casing_color}" stroke-opacity="{casing_opacity:.2f}" stroke-width="{casing_width:.2f}" stroke-linecap="round" stroke-linejoin="round" />'
        )
        road_fill_paths.append(
            f'<path d="{merged_path_data}" class="road-fill-line road-{transport_type}" fill="none" stroke="{fill_color}" stroke-opacity="{fill_opacity:.2f}" stroke-width="{fill_width:.2f}" stroke-linecap="round" stroke-linejoin="round" />'
        )

    rail_paths: list[str] = []
    if rail_segments:
        rail_paths.append(
            f'<path d="{" ".join(rail_segments)}" class="rail-line" fill="none" stroke="#6a5d4d" stroke-opacity="0.7" stroke-width="1.55" stroke-linecap="round" stroke-linejoin="round" />'
        )

    water_paths: list[str] = []
    waterway_paths: list[str] = []
    building_paths: list[str] = []
    relief_paths: list[str] = []

    repair_objects = normalize_strings(
        repair_objects if repair_objects is not None else default_repair_objects(target_count=144)
    )
    settlement_lookup: dict[str, tuple[float, float]] = {}
    for settlement in settlement_projected:
        lookup_key = normalize_lookup_key(settlement.name)
        if lookup_key and lookup_key not in settlement_lookup:
            settlement_lookup[lookup_key] = (settlement.lon, settlement.lat)

    district_lookup = {
        normalize_lookup_key(str(layout["district"].name)): (float(layout["chart_x"]), float(layout["chart_y"]))
        for layout in district_layouts
    }
    positioned_repair_objects: list[dict[str, object]] = []
    locality_usage: dict[str, int] = {}
    for item in repair_objects:
        locality_key = normalize_lookup_key(str(item.get("locality", "")))
        district_key = normalize_lookup_key(str(item.get("district", "")))
        point = settlement_lookup.get(locality_key) or district_lookup.get(district_key)
        enriched_item = dict(item)
        if point:
            anchor_key = locality_key or district_key or str(item.get("id", "repair-object"))
            object_index = locality_usage.get(anchor_key, 0)
            locality_usage[anchor_key] = object_index + 1
            spread_x, spread_y = spread_object_point(point, anchor_key, object_index)
            enriched_item["map_x"] = spread_x
            enriched_item["map_y"] = spread_y
        positioned_repair_objects.append(enriched_item)
    repair_objects = normalize_strings(positioned_repair_objects)

    styles = load_static_text("styles.css").strip()

    svg = render_template(
        "document.svg.tpl",
        {
            "WIDTH": width,
            "HEIGHT": height,
            "REGION_PATH": region_path,
            "STYLES": styles,
            "DISTRICT_PATHS": "".join(district_paths),
            "ROAD_CASING_PATHS": "".join(road_casing_paths),
            "ROAD_FILL_PATHS": "".join(road_fill_paths),
            "RAIL_PATHS": "".join(rail_paths),
            "DISTRICT_BORDER_PATHS": "".join(district_border_paths),
            "INACTIVE_DISTRICT_OVERLAYS": "".join(inactive_district_overlays),
            "REGION_OUTLINE_PATH": region_outline_path,
            "ACTIVE_DISTRICT_OUTLINE": active_district_outline,
            "DISTRICT_LABELS": "".join(district_labels),
            "SETTLEMENT_POINTS": "".join(settlement_points),
            "SETTLEMENT_LABELS": "".join(settlement_labels),
            "DISTRICT_OVERLAYS": "".join(district_overlays),
            "DISTRICT_CHART_SLOTS": "".join(district_chart_slots),
        },
    )
    output_path.write_text(svg, encoding="utf-8")
    return repair_objects


def escape_xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def generate_snapshot(
    output_path: Path,
    cache_path: Path = Path("cache/eao_osm.json"),
    width: int = 1920,
    height: int = 1080,
    repair_objects: list[dict[str, object]] | None = None,
) -> dict[str, int]:
    data = load_osm_data(cache_path)
    nodes, ways, relations = parse_osm(data)
    region, districts, settlements, waterways, transportways, buildings, waters = build_shapes(nodes, ways, relations)
    positioned_objects = render_svg(
        region,
        districts,
        settlements,
        waterways,
        transportways,
        buildings,
        waters,
        width,
        height,
        output_path,
        repair_objects=repair_objects,
    )
    return {
        "districts": len(districts),
        "settlements": len(settlements),
        "waterways": len(waterways),
        "transportways": len(transportways),
        "buildings": len(buildings),
        "waters": len(waters),
        "positioned_objects": positioned_objects,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate an SVG map of the Jewish Autonomous Oblast from OpenStreetMap data."
    )
    parser.add_argument("--output", type=Path, default=Path("eao_snapshot.svg"), help="Path to the generated SVG file.")
    parser.add_argument("--cache", type=Path, default=Path("cache/eao_osm.json"), help="Path to the cached OSM JSON payload.")
    parser.add_argument("--width", type=int, default=1920, help="SVG width.")
    parser.add_argument("--height", type=int, default=1080, help="SVG height.")
    args = parser.parse_args()

    stats = generate_snapshot(args.output, args.cache, args.width, args.height)

    print(f"SVG generated: {args.output.resolve()}")
    print(f"Cache: {args.cache.resolve()}")
    print(
        "Districts: "
        f"{stats['districts']}, settlements: {stats['settlements']}, waterways: {stats['waterways']}, "
        f"transportways: {stats['transportways']}, buildings: {stats['buildings']}, water bodies: {stats['waters']}"
    )


if __name__ == "__main__":
    main()
