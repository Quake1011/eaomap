from __future__ import annotations

import argparse
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


REGION_RELATION_ID = 147167
REGION_NAME = "Еврейская автономная область"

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
    raise OverpassError(f"Не удалось получить данные Overpass: {last_error}")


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

    raise OverpassError(f"Не удалось получить данные высот: {last_error}")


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
        raise OverpassError("Ответ сервиса высот не совпал с размером сетки.")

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
    panel_width = 396
    panel_inner_width = panel_width - 44
    legend_width = 308
    map_left_padding = panel_width + 42
    map_right_padding = 24
    map_top_padding = 24
    map_bottom_padding = 24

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

    placed_boxes: list[tuple[float, float, float, float]] = []
    district_labels: list[str] = []
    for district, _color in district_projected:
        label_ring = max(district.outers, key=lambda ring: abs(polygon_area(ring)))
        x, y = polygon_centroid(label_ring)
        box = estimate_text_box(x, y, district.name, 22, anchor="middle")
        if any(boxes_overlap(box, existing, padding=8.0) for existing in placed_boxes):
            min_box_x, min_box_y, max_box_x, max_box_y = ring_bbox(label_ring)
            x = (min_box_x + max_box_x) / 2
            y = (min_box_y + max_box_y) / 2
            box = estimate_text_box(x, y, district.name, 22, anchor="middle")
        placed_boxes.append(box)
        district_labels.append(
            f'<text x="{x:.2f}" y="{y:.2f}" class="district-label">{escape_xml(district.name)}</text>'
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
        {"name": "Областная поликлиника", "category": "Здравоохранение", "district": "городской округ Биробиджан", "locality": "Биробиджан", "status": "В работе", "year": "2026", "stage": "Фасад и инженерные сети"},
        {"name": "Школа № 5", "category": "Образование", "district": "городской округ Биробиджан", "locality": "Биробиджан", "status": "План", "year": "2026", "stage": "Подготовка сметы"},
        {"name": "Дом культуры", "category": "Культура", "district": "Октябрьский район", "locality": "Амурзет", "status": "План", "year": "2026", "stage": "Окна и кровля"},
        {"name": "Центральная котельная", "category": "ЖКХ", "district": "Смидовичский район", "locality": "Смидович", "status": "В работе", "year": "2026", "stage": "Замена оборудования"},
        {"name": "Школа с. Валдгейм", "category": "Образование", "district": "Биробиджанский район", "locality": "Валдгейм", "status": "Завершен", "year": "2025", "stage": "Капремонт завершён"},
        {"name": "Районная больница", "category": "Здравоохранение", "district": "Ленинский район", "locality": "Ленинское", "status": "Пауза", "year": "2026", "stage": "Ожидание корректировки проекта"},
        {"name": "Дом культуры", "category": "Культура", "district": "Облученский район", "locality": "Облучье", "status": "В работе", "year": "2026", "stage": "Внутренние помещения"},
        {"name": "Детский сад", "category": "Образование", "district": "Смидовичский район", "locality": "Николаевка", "status": "План", "year": "2026", "stage": "Подрядчик на отборе"},
        {"name": "Теплотрасса квартала Южный", "category": "ЖКХ", "district": "городской округ Биробиджан", "locality": "Биробиджан", "status": "В работе", "year": "2026", "stage": "Замена участка магистрали"},
        {"name": "Сельский клуб", "category": "Культура", "district": "Ленинский район", "locality": "Бабстово", "status": "Завершен", "year": "2025", "stage": "Сдан в эксплуатацию"},
        {"name": "Школьный корпус", "category": "Образование", "district": "Облученский район", "locality": "Теплоозёрск", "status": "Пауза", "year": "2026", "stage": "Требуется пересчёт сметы"},
        {"name": "Водозаборный узел", "category": "ЖКХ", "district": "Октябрьский район", "locality": "Амурзет", "status": "В работе", "year": "2026", "stage": "Модернизация насосной"},
    ]
    repair_registry_json = escape_xml(json.dumps(repair_objects, ensure_ascii=False))

    legend_items = [
        (
            "layer-region",
            "Контур и фон области",
            '<rect x="0" y="-8" width="24" height="16" fill="#f7e8c3" stroke="#ffffff" stroke-width="1.8" />',
        ),
        (
            "layer-relief",
            "Рельеф",
            '<path d="M 0 5 C 6 -2, 12 -2, 18 5 S 30 12, 24 2" fill="none" stroke="#9f8f72" stroke-width="1.4" />',
        ),
        (
            "layer-districts,layer-hit-zones,layer-active-district",
            "Районы и городской округ",
            '<rect x="0" y="-8" width="24" height="16" fill="#f4d35e" fill-opacity="0.45" stroke="#ffffff" stroke-width="1.4" />',
        ),
        (
            "layer-district-labels",
            "Подписи районов",
            '<text x="1" y="5" class="legend-sample-text strong">Район</text>',
        ),
        (
            "layer-waterways",
            "Реки и каналы",
            '<line x1="0" y1="0" x2="24" y2="0" stroke="#2b7bbb" stroke-width="3" stroke-linecap="round" />',
        ),
        (
            "layer-river-labels",
            "Подписи рек",
            '<text x="1" y="5" class="legend-sample-text water">р. Амур</text>',
        ),
        (
            "layer-waters",
            "Озёра и водоёмы",
            '<rect x="0" y="-8" width="24" height="16" fill="#9cd4f5" stroke="#4f9bd1" stroke-width="1.3" />',
        ),
        (
            "layer-water-labels",
            "Подписи водоёмов",
            '<text x="1" y="5" class="legend-sample-text water">озеро</text>',
        ),
        (
            "layer-settlement-points",
            "Населённые пункты",
            '<circle cx="12" cy="0" r="4.4" fill="#2f3437" stroke="rgba(255, 249, 240, 0.9)" stroke-width="1.2" />',
        ),
        (
            "layer-settlement-labels",
            "Подписи населённых пунктов",
            '<text x="1" y="5" class="legend-sample-text">посёлок</text>',
        ),
    ]

    legend_rows: list[str] = []
    row_height = 30
    legend_x = width - legend_width - 20
    legend_y = 24
    legend_height = 104 + (len(legend_items) * row_height)
    for index, (targets, label, sample) in enumerate(legend_items):
        y = 74 + (index * row_height)
        legend_rows.append(
            f'''
      <g class="legend-toggle" data-targets="{targets}" transform="translate(18 {y})" tabindex="0" role="switch" aria-checked="true">
        <rect x="0" y="-13" width="{legend_width - 36}" height="24" rx="10" class="legend-row-bg" />
        <rect x="8" y="-7" width="14" height="14" rx="3" class="legend-check" />
        <path d="M 11 -0.5 L 14 3 L 20 -4" class="legend-check-mark" />
        <g transform="translate(34 0)" class="legend-swatch">{sample}</g>
        <text x="68" y="5" class="legend-item">{escape_xml(label)}</text>
      </g>
            '''.strip()
        )

    legend = f"""
    <g id="legend-panel" transform="translate({legend_x} {legend_y})">
      <rect x="0" y="0" width="{legend_width}" height="{legend_height}" rx="18" class="legend-bg" />
      <text x="22" y="34" class="legend-title">Легенда</text>
      <text x="22" y="52" class="legend-note">Клик по строке включает</text>
      <text x="22" y="66" class="legend-note">или скрывает слой.</text>
      {"".join(legend_rows)}
    </g>
    """.strip()

    left_panel = f"""
    <g id="left-panel" transform="translate(22 22)">
      <rect x="0" y="0" width="{panel_width}" height="{height - 44}" rx="22" class="panel-bg" />
      <text x="22" y="34" class="panel-title">Фильтры объектов</text>
      <text x="22" y="56" class="panel-subtitle">Карточки капремонта связаны</text>
      <text x="22" y="72" class="panel-subtitle">с районом и фильтрами.</text>
      <g transform="translate(22 88)">
        <text x="0" y="0" class="panel-section-title">Категория</text>
        <g id="filter-category-group" transform="translate(0 18)"></g>
      </g>
      <g transform="translate(22 188)">
        <text x="0" y="0" class="panel-section-title">Статус</text>
        <g id="filter-status-group" transform="translate(0 18)"></g>
      </g>
      <g transform="translate(22 288)">
        <text x="0" y="0" class="panel-section-title">Район</text>
        <rect x="0" y="14" width="{panel_width - 44}" height="46" rx="12" class="filter-info-bg" />
        <text id="district-filter-label" x="14" y="42" class="filter-info-text">Все районы</text>
        <text id="district-filter-hint" x="{panel_width - 66}" y="42" class="filter-clear" tabindex="0" role="button">снять</text>
      </g>
      <g transform="translate(22 384)">
        <text x="0" y="0" class="panel-section-title">Реестр объектов</text>
        <text id="cards-counter" x="{panel_width - 44}" y="0" class="cards-counter">0</text>
        <g id="cards-container" transform="translate(0 20)"></g>
      </g>
      <text x="22" y="{height - 88}" class="panel-footnote">Статусы карточек задаются</text>
      <text x="22" y="{height - 74}" class="panel-footnote">локально в генераторе SVG.</text>
      <metadata id="repair-registry-data">{repair_registry_json}</metadata>
    </g>
    """.strip()

    interaction_script = """
  <script><![CDATA[
    (function () {
      const svgNs = 'http://www.w3.org/2000/svg';
      const svgRoot = document.documentElement;
      const zones = Array.from(document.querySelectorAll('.district-zone'));
      const toggles = Array.from(document.querySelectorAll('.legend-toggle'));
      const pageBackground = document.getElementById('page-background');
      const districtFilterLabel = document.getElementById('district-filter-label');
      const districtFilterHint = document.getElementById('district-filter-hint');
      const categoryGroup = document.getElementById('filter-category-group');
      const statusGroup = document.getElementById('filter-status-group');
      const cardsContainer = document.getElementById('cards-container');
      const cardsCounter = document.getElementById('cards-counter');
      const registryNode = document.getElementById('repair-registry-data');
      const repairObjects = JSON.parse((registryNode ? registryNode.textContent : '[]') || '[]');
      const statusColors = {
        'В работе': '#d97706',
        'План': '#2563eb',
        'Завершен': '#15803d',
        'Пауза': '#b42318'
      };
      let activeCategory = 'Все';
      let activeStatus = 'Все';
      let activeDistrict = null;
      let visibleCardLimit = 4;

      function activate(zone) {
        zones.forEach((item) => {
          item.classList.toggle('is-active', item === zone);
        });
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

      function updateDistrictFilter() {
        districtFilterLabel.textContent = activeDistrict || 'Все районы';
        districtFilterHint.textContent = activeDistrict ? 'снять' : '';
      }

      function applyResponsiveLayout() {
        const rect = svgRoot.getBoundingClientRect();
        const viewportWidth = rect.width || window.innerWidth || 1920;
        if (viewportWidth < 780) {
          visibleCardLimit = 2;
        } else if (viewportWidth < 1180) {
          visibleCardLimit = 3;
        } else {
          visibleCardLimit = 4;
        }
        renderCards();
      }

      function renderFilterGroup(group, options, activeValue, setter) {
        clearNode(group);
        const columnWidth = 158;
        const rowHeight = 36;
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
          const chipWidth = 146;
          chip.appendChild(createSvgElement('rect', { x: '0', y: '0', width: String(chipWidth), height: '26', rx: '10', class: 'filter-chip-bg' }));
          const label = createSvgElement('text', { x: '12', y: '17', class: 'filter-chip-text' });
          label.textContent = option;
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
        const thumb = createSvgElement('g', { transform: 'translate(14 14)' });
        thumb.appendChild(createSvgElement('rect', { x: '0', y: '0', width: '96', height: '96', rx: '16', fill: palette.bg, stroke: palette.glow, 'stroke-opacity': '0.8' }));
        thumb.appendChild(createSvgElement('circle', { cx: '74', cy: '22', r: '12', fill: palette.glow, 'fill-opacity': '0.42' }));
        thumb.appendChild(createSvgElement('path', { d: 'M 0 78 C 18 68, 34 74, 48 66 S 78 54, 96 64 L 96 96 L 0 96 Z', fill: palette.accent, 'fill-opacity': '0.16' }));
        thumb.appendChild(createSvgElement('rect', { x: '14', y: '28', width: '44', height: '26', rx: '8', fill: palette.accent, 'fill-opacity': '0.18' }));
        const emblem = createSvgElement('text', { x: '36', y: '45', class: 'card-thumb-emblem', fill: palette.accent });
        emblem.textContent = palette.symbol;
        thumb.appendChild(emblem);
        const locality = createSvgElement('text', { x: '12', y: '72', class: 'card-thumb-title' });
        locality.textContent = truncateText(item.locality, 11);
        thumb.appendChild(locality);
        const subtitle = createSvgElement('text', { x: '12', y: '86', class: 'card-thumb-subtitle' });
        subtitle.textContent = item.year;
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
        clearNode(cardsContainer);
        cardsCounter.textContent = `${visibleObjects.length} шт.`;

        if (!visibleObjects.length) {
          const emptyState = createSvgElement('g', { transform: 'translate(0 0)' });
          emptyState.appendChild(createSvgElement('rect', { x: '0', y: '0', width: '316', height: '86', rx: '18', class: 'card-bg' }));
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
          const y = index * 138;
          const card = createSvgElement('g', { transform: `translate(0 ${y})`, class: 'object-card' });
          card.appendChild(createSvgElement('rect', { x: '0', y: '0', width: '316', height: '126', rx: '18', class: 'card-bg' }));
          appendCardThumbnail(card, item);

          const title = createSvgElement('text', { x: '124', y: '28', class: 'card-title' });
          title.textContent = truncateText(item.name, 24);
          card.appendChild(title);

          const meta1 = createSvgElement('text', { x: '124', y: '50', class: 'card-meta' });
          meta1.textContent = `${item.category} · ${item.locality}`;
          card.appendChild(meta1);

          const meta2 = createSvgElement('text', { x: '124', y: '70', class: 'card-meta subtle' });
          meta2.textContent = truncateText(`${item.district} · ${item.stage}`, 30);
          card.appendChild(meta2);

          const badgeWidth = Math.max(78, (item.status.length * 7) + 22);
          card.appendChild(createSvgElement('rect', {
            x: String(316 - badgeWidth - 16),
            y: '86',
            width: String(badgeWidth),
            height: '22',
            rx: '11',
            fill: statusColors[item.status] || '#6b7280',
            'fill-opacity': '0.14',
            stroke: statusColors[item.status] || '#6b7280',
            'stroke-opacity': '0.42'
          }));
          const badgeText = createSvgElement('text', {
            x: String(316 - (badgeWidth / 2) - 16),
            y: '101',
            class: 'status-badge-text',
            fill: statusColors[item.status] || '#6b7280'
          });
          badgeText.textContent = item.status;
          card.appendChild(badgeText);

          const yearText = createSvgElement('text', { x: '124', y: '102', class: 'card-year' });
          yearText.textContent = `Период: ${item.year}`;
          card.appendChild(yearText);

          cardsContainer.appendChild(card);
        });
      }

      function renderFilters() {
        const categories = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.category))));
        const statuses = ['Все'].concat(Array.from(new Set(repairObjects.map((item) => item.status))));
        renderFilterGroup(categoryGroup, categories, activeCategory, function (option) {
          activeCategory = option;
          renderFilters();
          renderCards();
        });
        renderFilterGroup(statusGroup, statuses, activeStatus, function (option) {
          activeStatus = option;
          renderFilters();
          renderCards();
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

      toggles.forEach((toggle) => {
        setToggleState(toggle, true);
        toggle.addEventListener('click', function () {
          setToggleState(toggle, toggle.classList.contains('is-off'));
        });
        toggle.addEventListener('keydown', function (event) {
          if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            setToggleState(toggle, toggle.classList.contains('is-off'));
          }
        });
      });

      updateDistrictFilter();
      renderFilters();
      applyResponsiveLayout();
      window.addEventListener('resize', applyResponsiveLayout);
    })();
  ]]></script>
    """.strip()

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
      font-size: 14px;
      fill: #4a4032;
    }}
    .legend-note {{
      font-size: 11px;
      fill: #746b5f;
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
    .filter-chip.is-active .filter-chip-bg {{
      fill: #183b56;
      stroke: #183b56;
    }}
    .filter-chip-text {{
      font-size: 12px;
      fill: #31404e;
    }}
    .filter-chip.is-active .filter-chip-text {{
      fill: #ffffff;
      font-weight: 700;
    }}
    .card-bg {{
      fill: #fbfcfd;
      stroke: #d9e0e7;
      stroke-width: 1;
    }}
    .card-title {{
      font-size: 14px;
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
      font-size: 10px;
      font-weight: 700;
      text-anchor: middle;
      letter-spacing: 0.4px;
    }}
    .card-thumb-title {{
      font-size: 12px;
      font-weight: 700;
      fill: #ffffff;
    }}
    .card-thumb-subtitle {{
      font-size: 10px;
      fill: rgba(255, 255, 255, 0.92);
    }}
    .legend-toggle {{
      cursor: pointer;
    }}
    .legend-row-bg {{
      fill: transparent;
      transition: fill 0.18s ease, opacity 0.18s ease;
    }}
    .legend-toggle:hover .legend-row-bg,
    .legend-toggle:focus-visible .legend-row-bg {{
      fill: rgba(209, 191, 155, 0.26);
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
    .district-zone.is-active {{
      stroke: #8b1e1e;
      stroke-opacity: 1;
      stroke-width: 5.2;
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
    <g id="layer-hit-zones" aria-label="Кликабельные районы и городской округ">
      {"".join(district_overlays)}
    </g>
  </g>
  {legend}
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
