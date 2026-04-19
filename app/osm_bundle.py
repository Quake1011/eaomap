from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from generate_eao_svg import (
    build_shapes,
    load_osm_data,
    normalize_lookup_key,
    parse_osm,
    polygon_centroid,
    settlement_priority,
    stable_text_seed,
)


ROOT_DIR = Path(__file__).resolve().parents[1]
RAW_OSM_CACHE_PATH = ROOT_DIR / "cache" / "eao_osm.json"
MAP_BUNDLE_CACHE_PATH = ROOT_DIR / "cache" / "eao_map_bundle.json"
MAP_BUNDLE_VERSION = 3

_MAP_BUNDLE_MEMORY_CACHE: dict[str, Any] | None = None
_DISTRIBUTED_POINT_CACHE: dict[tuple[str, str, int], list[tuple[float, float]]] = {}


def _close_ring(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    if not points:
        return []
    if points[0] == points[-1]:
        return points
    return [*points, points[0]]


def _round_coord(value: float) -> float:
    return round(float(value), 6)


def _polygon_area(points: list[tuple[float, float]]) -> float:
    if len(points) < 3:
        return 0.0
    total = 0.0
    for index, point in enumerate(points):
        next_point = points[(index + 1) % len(points)]
        total += (point[0] * next_point[1]) - (next_point[0] * point[1])
    return total / 2.0


def _build_polygon_geometry(shape) -> dict[str, object]:
    polygons: list[list[list[list[float]]]] = []
    available_inners = [inner for inner in getattr(shape, "inners", []) if len(inner) >= 3]
    assigned_inners: set[int] = set()
    for outer_index, outer in enumerate(shape.outers):
        if len(outer) < 3:
            continue
        polygon = [[[_round_coord(lon), _round_coord(lat)] for lon, lat in _close_ring(outer)]]
        for inner_index, inner in enumerate(available_inners):
            if inner_index in assigned_inners:
                continue
            sample_longitude, sample_latitude = inner[0]
            if not _point_in_ring(sample_longitude, sample_latitude, outer):
                continue
            polygon.append([[_round_coord(lon), _round_coord(lat)] for lon, lat in _close_ring(inner)])
            assigned_inners.add(inner_index)
        polygons.append(polygon)
    if not polygons:
        return {"type": "Polygon", "coordinates": []}
    if len(polygons) == 1:
        return {"type": "Polygon", "coordinates": polygons[0]}
    return {"type": "MultiPolygon", "coordinates": polygons}


def _extent_from_rings(rings: list[list[tuple[float, float]]]) -> list[float]:
    points = [point for ring in rings for point in ring]
    if not points:
        return [130.0, 47.0, 135.5, 49.5]
    min_lon = min(point[0] for point in points)
    min_lat = min(point[1] for point in points)
    max_lon = max(point[0] for point in points)
    max_lat = max(point[1] for point in points)
    return [_round_coord(min_lon), _round_coord(min_lat), _round_coord(max_lon), _round_coord(max_lat)]


def _district_center(shape) -> tuple[float, float]:
    if not getattr(shape, "outers", None):
        return 132.5, 48.7
    largest_outer = max(shape.outers, key=lambda ring: abs(_polygon_area(ring)))
    center_lon, center_lat = polygon_centroid(largest_outer)
    return _round_coord(center_lon), _round_coord(center_lat)


def _load_or_build_bundle() -> dict[str, Any]:
    raw_data = load_osm_data(RAW_OSM_CACHE_PATH)
    raw_version = int(raw_data.get("_query_version") or 0)

    if MAP_BUNDLE_CACHE_PATH.exists():
        cached = json.loads(MAP_BUNDLE_CACHE_PATH.read_text(encoding="utf-8"))
        if cached.get("bundle_version") == MAP_BUNDLE_VERSION and cached.get("raw_query_version") == raw_version:
            return cached

    nodes, ways, relations = parse_osm(raw_data)
    region, districts, settlements, *_ = build_shapes(nodes, ways, relations)

    district_features: list[dict[str, object]] = []
    district_centers: dict[str, dict[str, float]] = {}
    for district in districts:
      center_lon, center_lat = _district_center(district)
      district_centers[district.name] = {"longitude": center_lon, "latitude": center_lat}
      district_features.append(
          {
              "type": "Feature",
              "properties": {
                  "name": district.name,
                  "center_longitude": center_lon,
                  "center_latitude": center_lat,
              },
              "geometry": _build_polygon_geometry(district),
          }
      )

    settlement_items: list[dict[str, object]] = []
    seen_settlements: set[str] = set()
    for settlement in sorted(settlements, key=lambda item: settlement_priority(item.tags), reverse=True):
        normalized = normalize_lookup_key(settlement.name)
        if not normalized or normalized in seen_settlements:
            continue
        seen_settlements.add(normalized)
        settlement_items.append(
            {
                "name": settlement.name,
                "normalized": normalized,
                "longitude": _round_coord(settlement.lon),
                "latitude": _round_coord(settlement.lat),
                "place": settlement.tags.get("place", ""),
            }
        )

    bundle = {
        "bundle_version": MAP_BUNDLE_VERSION,
        "raw_query_version": raw_version,
        "bounds": _extent_from_rings(region.outers),
        "region": {
            "type": "Feature",
            "properties": {"name": region.name},
            "geometry": _build_polygon_geometry(region),
        },
        "districts": {
            "type": "FeatureCollection",
            "features": district_features,
        },
        "district_centers": district_centers,
        "settlements": settlement_items,
    }
    MAP_BUNDLE_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    MAP_BUNDLE_CACHE_PATH.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return bundle


def get_map_bundle(force: bool = False) -> dict[str, Any]:
    global _MAP_BUNDLE_MEMORY_CACHE
    if _MAP_BUNDLE_MEMORY_CACHE is not None and not force:
        return _MAP_BUNDLE_MEMORY_CACHE
    _MAP_BUNDLE_MEMORY_CACHE = _load_or_build_bundle()
    _DISTRIBUTED_POINT_CACHE.clear()
    return _MAP_BUNDLE_MEMORY_CACHE


def spread_geo_point(longitude: float, latitude: float, anchor_key: str, object_index: int) -> tuple[float, float]:
    if object_index <= 0:
        return _round_coord(longitude), _round_coord(latitude)

    seed = stable_text_seed(anchor_key)
    micro_group_size = 4
    micro_cluster_index = object_index // micro_group_size
    slot_index = object_index % micro_group_size
    cluster_ring = micro_cluster_index // 6

    cluster_angle = math.radians((seed * 7 + (micro_cluster_index * 53)) % 360)
    cluster_radius = 80.0 + ((seed % 5) * 18.0) + (cluster_ring * 90.0)
    slot_angle = math.radians(((seed // 3) + (slot_index * 90) + (micro_cluster_index * 17)) % 360)
    slot_radius = 22.0 + ((slot_index % 2) * 10.0)

    dx = (math.cos(cluster_angle) * cluster_radius) + (math.cos(slot_angle) * slot_radius)
    dy = (math.sin(cluster_angle) * cluster_radius) + (math.sin(slot_angle) * slot_radius)

    latitude_offset = dy / 111320.0
    longitude_offset = dx / max(1e-9, 111320.0 * math.cos(math.radians(latitude)))
    return _round_coord(longitude + longitude_offset), _round_coord(latitude + latitude_offset)


def _normalize_coordinates(item: dict[str, object]) -> tuple[float | None, float | None]:
    longitude = item.get("longitude")
    latitude = item.get("latitude")
    try:
        resolved_longitude = float(longitude) if longitude is not None else None
        resolved_latitude = float(latitude) if latitude is not None else None
    except (TypeError, ValueError):
        return None, None
    if not math.isfinite(resolved_longitude or math.nan) or not math.isfinite(resolved_latitude or math.nan):
        return None, None
    return resolved_longitude, resolved_latitude


def _geometry_polygons(geometry: dict[str, object]) -> list[list[list[list[float]]]]:
    geometry_type = str(geometry.get("type", ""))
    coordinates = geometry.get("coordinates", [])
    if geometry_type == "Polygon":
        if coordinates:
            return [coordinates]
        return []
    if geometry_type == "MultiPolygon":
        return [polygon for polygon in coordinates if polygon]
    return []


def _geometry_bounds(geometry: dict[str, object]) -> tuple[float, float, float, float] | None:
    polygons = _geometry_polygons(geometry)
    points = [point for polygon in polygons for ring in polygon for point in ring]
    if not points:
        return None
    min_lon = min(float(point[0]) for point in points)
    min_lat = min(float(point[1]) for point in points)
    max_lon = max(float(point[0]) for point in points)
    max_lat = max(float(point[1]) for point in points)
    return min_lon, min_lat, max_lon, max_lat


def _point_in_ring(longitude: float, latitude: float, ring: list[list[float]]) -> bool:
    inside = False
    if len(ring) < 3:
        return False
    for index, point in enumerate(ring):
        next_point = ring[(index + 1) % len(ring)]
        lon1 = float(point[0])
        lat1 = float(point[1])
        lon2 = float(next_point[0])
        lat2 = float(next_point[1])
        crosses_latitude = (lat1 > latitude) != (lat2 > latitude)
        if not crosses_latitude:
            continue
        intersection_lon = ((lon2 - lon1) * (latitude - lat1) / max(1e-12, (lat2 - lat1))) + lon1
        if longitude < intersection_lon:
            inside = not inside
    return inside


def _point_in_geometry(longitude: float, latitude: float, geometry: dict[str, object]) -> bool:
    for polygon in _geometry_polygons(geometry):
        if not polygon:
            continue
        outer_ring = polygon[0]
        if not _point_in_ring(longitude, latitude, outer_ring):
            continue
        if any(_point_in_ring(longitude, latitude, inner_ring) for inner_ring in polygon[1:]):
            continue
        return True
    return False


def _geometry_reference_point(geometry: dict[str, object]) -> tuple[float, float] | None:
    polygons = _geometry_polygons(geometry)
    if not polygons:
        return None
    outer_rings = [polygon[0] for polygon in polygons if polygon and polygon[0]]
    if not outer_rings:
        return None
    largest_ring = max(
        outer_rings,
        key=lambda ring: abs(_polygon_area([(float(point[0]), float(point[1])) for point in ring])),
    )
    center_longitude, center_latitude = polygon_centroid([(float(point[0]), float(point[1])) for point in largest_ring])
    return center_longitude, center_latitude


def _geometry_area(geometry: dict[str, object]) -> float:
    area = 0.0
    for polygon in _geometry_polygons(geometry):
        if not polygon:
            continue
        outer_ring = polygon[0]
        if len(outer_ring) >= 3:
            area += abs(_polygon_area([(float(point[0]), float(point[1])) for point in outer_ring]))
        for inner_ring in polygon[1:]:
            if len(inner_ring) >= 3:
                area -= abs(_polygon_area([(float(point[0]), float(point[1])) for point in inner_ring]))
    return max(area, 0.0)


def _seeded_ratio(seed: int) -> float:
    value = int(seed) & 0xFFFFFFFF
    value ^= value >> 16
    value = (value * 0x7FEB352D) & 0xFFFFFFFF
    value ^= value >> 15
    value = (value * 0x846CA68B) & 0xFFFFFFFF
    value ^= value >> 16
    return value / 4294967295.0


def _bundle_signature(bundle: dict[str, object]) -> str:
    return f"{bundle.get('bundle_version', 0)}:{bundle.get('raw_query_version', 0)}"


def _pick_evenly_spread_points(
    candidates: list[tuple[float, float]],
    count: int,
    seed: int,
) -> list[tuple[float, float]]:
    if count <= 0:
        return []
    if len(candidates) <= count:
        return candidates[:count]

    step = len(candidates) / float(count)
    offset = _seeded_ratio(seed + (len(candidates) * 97) + (count * 13)) * step
    selected: list[tuple[float, float]] = []
    used_indices: set[int] = set()
    cursor = offset
    for _ in range(count):
        index = min(len(candidates) - 1, int(cursor))
        while index in used_indices and index + 1 < len(candidates):
            index += 1
        if index in used_indices:
            index = next(candidate_index for candidate_index in range(len(candidates)) if candidate_index not in used_indices)
        used_indices.add(index)
        selected.append(candidates[index])
        cursor += step
    return selected


def _build_grid_candidates(
    geometry: dict[str, object],
    bounds: tuple[float, float, float, float],
    spacing: float,
    seed: int,
    limit: int,
) -> list[tuple[float, float]]:
    min_lon, min_lat, max_lon, max_lat = bounds
    col_step = max(spacing, 1e-6)
    row_step = max(spacing * 0.8660254037844386, 1e-6)
    candidates: list[tuple[float, float]] = []

    row_index = 0
    latitude = min_lat + (row_step * 0.5)
    while latitude <= max_lat + (row_step * 0.5):
        row_offset = (col_step * 0.5) if (row_index % 2) else 0.0
        row_candidates: list[tuple[float, float]] = []
        col_index = 0
        longitude = min_lon + (col_step * 0.5) + row_offset
        while longitude <= max_lon + (col_step * 0.5):
            jitter_lon = (_seeded_ratio(seed + (row_index * 92821) + (col_index * 68917) + 11) - 0.5) * col_step * 0.22
            jitter_lat = (_seeded_ratio(seed + (row_index * 31337) + (col_index * 911) + 23) - 0.5) * row_step * 0.22
            candidate_longitude = min(max(longitude + jitter_lon, min_lon), max_lon)
            candidate_latitude = min(max(latitude + jitter_lat, min_lat), max_lat)
            if _point_in_geometry(candidate_longitude, candidate_latitude, geometry):
                row_candidates.append((candidate_longitude, candidate_latitude))
            if len(candidates) + len(row_candidates) >= limit:
                break
            longitude += col_step
            col_index += 1
        if row_index % 2:
            row_candidates.reverse()
        candidates.extend(row_candidates)
        if len(candidates) >= limit:
            break
        latitude += row_step
        row_index += 1
    return candidates


def _district_geometry_lookup(bundle: dict[str, object]) -> dict[str, dict[str, object]]:
    lookup: dict[str, dict[str, object]] = {}
    districts = bundle.get("districts", {}).get("features", [])
    for feature in districts:
        properties = feature.get("properties", {})
        district_name = normalize_lookup_key(properties.get("name", ""))
        geometry = feature.get("geometry", {})
        if district_name and geometry:
            lookup[district_name] = geometry
    return lookup


def _spread_points_in_geometry(
    geometry: dict[str, object],
    anchor_key: str,
    count: int,
    bundle_signature: str = "",
) -> list[tuple[float, float]]:
    if count <= 0:
        return []
    cache_key = (bundle_signature, anchor_key, count)
    cached_points = _DISTRIBUTED_POINT_CACHE.get(cache_key)
    if cached_points is not None:
        return cached_points
    bounds = _geometry_bounds(geometry)
    if not bounds:
        return []
    min_lon, min_lat, max_lon, max_lat = bounds
    lon_span = max_lon - min_lon
    lat_span = max_lat - min_lat
    if lon_span <= 0 or lat_span <= 0:
        return []

    geometry_area = max(_geometry_area(geometry), 1e-9)
    target_spacing = math.sqrt(geometry_area / max(1, count)) * 0.94
    seed = stable_text_seed(anchor_key) or 17
    reference_point = _geometry_reference_point(geometry)
    candidate_limit = max(count * 3, 96)
    candidates: list[tuple[float, float]] = []

    for iteration in range(7):
        spacing = target_spacing * (0.88 ** iteration)
        candidates = _build_grid_candidates(geometry, bounds, spacing, seed + (iteration * 101), candidate_limit)
        if len(candidates) >= count:
            break

    if len(candidates) < count:
        fallback_candidates = list(candidates)
        for attempt in range(max(256, count * 24)):
            longitude = min_lon + (_seeded_ratio(seed + (attempt * 7919) + 17) * lon_span)
            latitude = min_lat + (_seeded_ratio(seed + (attempt * 104729) + 53) * lat_span)
            if _point_in_geometry(longitude, latitude, geometry):
                fallback_candidates.append((longitude, latitude))
            if len(fallback_candidates) >= count:
                break
        candidates = fallback_candidates

    if not candidates:
        if reference_point and _point_in_geometry(reference_point[0], reference_point[1], geometry):
            rounded_reference = (_round_coord(reference_point[0]), _round_coord(reference_point[1]))
            _DISTRIBUTED_POINT_CACHE[cache_key] = [rounded_reference for _ in range(count)]
            return _DISTRIBUTED_POINT_CACHE[cache_key]
        fallback_point = (_round_coord((min_lon + max_lon) / 2.0), _round_coord((min_lat + max_lat) / 2.0))
        _DISTRIBUTED_POINT_CACHE[cache_key] = [fallback_point for _ in range(count)]
        return _DISTRIBUTED_POINT_CACHE[cache_key]

    if reference_point:
        candidates.sort(
            key=lambda point: (
                round(point[1], 6),
                round(point[0], 6),
                ((point[0] - reference_point[0]) ** 2) + ((point[1] - reference_point[1]) ** 2),
            ),
        )

    selected = _pick_evenly_spread_points(candidates, count, seed)
    rounded = [(_round_coord(longitude), _round_coord(latitude)) for longitude, latitude in selected]
    _DISTRIBUTED_POINT_CACHE[cache_key] = rounded
    return rounded


def resolve_object_coordinates(items: list[dict[str, object]]) -> list[dict[str, object]]:
    bundle = get_map_bundle()
    bundle_signature = _bundle_signature(bundle)
    district_geometry_lookup = _district_geometry_lookup(bundle)
    district_lookup = {
        normalize_lookup_key(name): (float(values["longitude"]), float(values["latitude"]))
        for name, values in bundle.get("district_centers", {}).items()
    }

    pending_by_district: dict[str, list[tuple[int, dict[str, object]]]] = {}
    enriched: list[dict[str, object] | None] = [None] * len(items)
    for item_index, item in enumerate(items):
        resolved = dict(item)
        district_key = normalize_lookup_key(str(item.get("district", "")))
        district_geometry = district_geometry_lookup.get(district_key)
        stored_longitude, stored_latitude = _normalize_coordinates(resolved)
        if (
            stored_longitude is not None
            and stored_latitude is not None
            and (district_geometry is None or _point_in_geometry(stored_longitude, stored_latitude, district_geometry))
        ):
            resolved["longitude"] = _round_coord(stored_longitude)
            resolved["latitude"] = _round_coord(stored_latitude)
            enriched[item_index] = resolved
            continue

        pending_by_district.setdefault(district_key, []).append((item_index, resolved))

    for district_key, group in pending_by_district.items():
        geometry = district_geometry_lookup.get(district_key)
        distributed_points = _spread_points_in_geometry(geometry, district_key, len(group), bundle_signature) if geometry else []
        district_center = district_lookup.get(district_key)
        for object_index, (item_index, resolved) in enumerate(group):
            if object_index < len(distributed_points):
                longitude, latitude = distributed_points[object_index]
                resolved["longitude"] = longitude
                resolved["latitude"] = latitude
            elif district_center:
                longitude, latitude = spread_geo_point(district_center[0], district_center[1], district_key, object_index)
                resolved["longitude"] = longitude
                resolved["latitude"] = latitude
            else:
                resolved["longitude"] = None
                resolved["latitude"] = None
            enriched[item_index] = resolved
    return [item for item in enriched if item is not None]


def resolve_single_object_coordinates(item: dict[str, object] | None) -> dict[str, object] | None:
    if not item:
        return None
    return resolve_object_coordinates([item])[0]
