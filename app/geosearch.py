from __future__ import annotations

import hashlib
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from difflib import SequenceMatcher
from pathlib import Path

from flask import request

from app.data_access import DISTRICTS
from app.osm_bundle import get_map_bundle
from app.settings import (
    osm_search_cache_max_age,
    osm_search_country,
    osm_search_limit,
    osm_search_min_interval,
    osm_search_region,
    osm_search_retry_attempts,
    osm_search_retry_delay,
    osm_search_settlement_fuzzy_threshold,
    osm_search_timeout,
    osm_search_url,
)
from generate_eao_svg import normalize_lookup_key


ROOT_DIR = Path(__file__).resolve().parents[1]
OSM_ADDRESS_SEARCH_URL = osm_search_url()
OSM_ADDRESS_SEARCH_CACHE_DIR = ROOT_DIR / "cache" / "osm_address_search"
OSM_ADDRESS_SEARCH_CACHE_MAX_AGE = osm_search_cache_max_age()
OSM_ADDRESS_SEARCH_TIMEOUT = osm_search_timeout()
OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS = osm_search_retry_attempts()
OSM_ADDRESS_SEARCH_RETRY_DELAY = osm_search_retry_delay()
OSM_ADDRESS_SEARCH_LIMIT = osm_search_limit()
OSM_ADDRESS_SEARCH_MIN_INTERVAL = osm_search_min_interval()
OSM_ADDRESS_SEARCH_REGION = osm_search_region()
OSM_ADDRESS_SEARCH_COUNTRY = osm_search_country()
OSM_ADDRESS_SETTLEMENT_FUZZY_THRESHOLD = osm_search_settlement_fuzzy_threshold()
OSM_ADDRESS_PLACE_PRIORITY = {
    "city": 4,
    "town": 3,
    "village": 2,
    "hamlet": 1,
    "locality": 1,
}
OSM_ADDRESS_LOCALITY_PREFIXES = {
    "г",
    "гор",
    "город",
    "пгт",
    "пос",
    "поселок",
    "с",
    "село",
    "д",
    "дер",
    "деревня",
}
_osm_address_search_lock = threading.Lock()
_osm_address_search_last_requested_at = 0.0
_osm_address_settlement_index: list[dict[str, object]] | None = None
def normalize_osm_search_text(value: str) -> str:
    normalized = str(value or "").strip().lower().replace("ё", "е")
    return re.sub(r"[^a-zа-я0-9]+", " ", normalized).strip()

def tokenize_osm_search_text(value: str) -> list[str]:
    normalized = normalize_osm_search_text(value)
    return [token for token in normalized.split(" ") if token]

def build_osm_address_settlement_index() -> list[dict[str, object]]:
    global _osm_address_settlement_index
    if _osm_address_settlement_index is not None:
        return _osm_address_settlement_index

    bundle = get_map_bundle()
    settlements = bundle.get("settlements", []) if isinstance(bundle, dict) else []
    items: list[dict[str, object]] = []
    for settlement in settlements:
        if not isinstance(settlement, dict):
            continue
        name = str(settlement.get("name", "")).strip()
        normalized_key = normalize_lookup_key(str(settlement.get("normalized") or name))
        tokens = tokenize_osm_search_text(name)
        if not name or not normalized_key or not tokens:
            continue
        place = str(settlement.get("place", "")).strip().lower()
        items.append(
            {
                "name": name,
                "normalized_key": normalized_key,
                "tokens": tokens,
                "place": place,
                "priority": OSM_ADDRESS_PLACE_PRIORITY.get(place, 0),
            }
        )

    items.sort(
        key=lambda item: (
            -int(item["priority"]),
            -len(item["tokens"]),
            -len(str(item["normalized_key"])),
            str(item["name"]),
        )
    )
    _osm_address_settlement_index = items
    return items

def find_best_osm_settlement_match(value: str) -> dict[str, object] | None:
    query_tokens = tokenize_osm_search_text(value)
    if not query_tokens:
        return None

    best_match: dict[str, object] | None = None
    settlement_index = build_osm_address_settlement_index()
    for settlement in settlement_index:
        settlement_tokens = list(settlement["tokens"])
        if not settlement_tokens:
            continue
        min_window = max(1, len(settlement_tokens) - 1)
        max_window = min(len(query_tokens), len(settlement_tokens) + 2)
        for start in range(len(query_tokens)):
            for window_length in range(min_window, max_window + 1):
                end = start + window_length
                if end > len(query_tokens):
                    continue
                raw_window_tokens = query_tokens[start:end]
                cleaned_window_tokens = [
                    token for token in raw_window_tokens if token not in OSM_ADDRESS_LOCALITY_PREFIXES
                ]
                if not cleaned_window_tokens:
                    continue

                candidate_key = "".join(cleaned_window_tokens)
                exact_match = cleaned_window_tokens == settlement_tokens
                ratio = 1.0 if exact_match else SequenceMatcher(None, candidate_key, settlement["normalized_key"]).ratio()
                if not exact_match and ratio < OSM_ADDRESS_SETTLEMENT_FUZZY_THRESHOLD:
                    continue

                score = (
                    (2.0 if exact_match else ratio)
                    + float(settlement["priority"]) * 0.04
                    - abs(len(cleaned_window_tokens) - len(settlement_tokens)) * 0.02
                    - start * 0.003
                )
                candidate = {
                    "name": settlement["name"],
                    "normalized_key": settlement["normalized_key"],
                    "start": start,
                    "end": end,
                    "score": score,
                    "ratio": ratio,
                    "exact": exact_match,
                }
                if best_match is None or float(candidate["score"]) > float(best_match["score"]):
                    best_match = candidate
    return best_match

def strip_osm_locality_from_query(value: str, match: dict[str, object] | None) -> str:
    query_tokens = tokenize_osm_search_text(value)
    if not query_tokens or not match:
        return " ".join(query_tokens)

    start = int(match.get("start", -1))
    end = int(match.get("end", -1))
    if start < 0 or end <= start or end > len(query_tokens):
        return " ".join(query_tokens)

    remaining_tokens = query_tokens[:start] + query_tokens[end:]
    return " ".join(remaining_tokens).strip()

def resolve_osm_address_search_terms(
    approximate_address: str,
    locality: str = "",
) -> dict[str, str]:
    normalized_address = " ".join(str(approximate_address or "").strip().split())
    normalized_locality = " ".join(str(locality or "").strip().split())

    locality_match = find_best_osm_settlement_match(normalized_locality) if normalized_locality else None
    address_match = find_best_osm_settlement_match(normalized_address) if normalized_address else None

    resolved_locality = locality_match["name"] if locality_match else normalized_locality
    resolved_address = normalized_address

    if address_match:
        should_strip_locality = (
            not normalized_locality
            or not resolved_locality
            or normalize_lookup_key(resolved_locality) == str(address_match["normalized_key"])
            or (
                locality_match is not None
                and str(locality_match["normalized_key"]) == str(address_match["normalized_key"])
            )
        )
        if should_strip_locality:
            resolved_locality = resolved_locality or str(address_match["name"])
            resolved_address = strip_osm_locality_from_query(normalized_address, address_match)

    if normalized_locality and not resolved_locality:
        resolved_locality = normalized_locality

    resolved_address = " ".join(str(resolved_address or "").strip().split())
    resolved_locality = " ".join(str(resolved_locality or "").strip().split())
    return {
        "address": resolved_address,
        "locality": resolved_locality,
    }

def compose_osm_address_queries(
    address: str,
    locality: str = "",
    district: str = "",
) -> list[str]:
    normalized_address = " ".join(str(address or "").strip().split())
    normalized_locality = " ".join(str(locality or "").strip().split())
    normalized_district = " ".join(str(district or "").strip().split())
    queries: list[str] = []
    seen_queries: set[str] = set()

    def add_query(*parts: str) -> None:
        query_parts: list[str] = []
        seen_parts: set[str] = set()
        for raw_part in parts:
            part = " ".join(str(raw_part or "").strip().split())
            if not part:
                continue
            normalized_part = part.casefold()
            if normalized_part in seen_parts:
                continue
            seen_parts.add(normalized_part)
            query_parts.append(part)
        if not query_parts:
            return
        query = ", ".join(query_parts)
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            return
        seen_queries.add(normalized_query)
        queries.append(query)

    if normalized_address and normalized_locality:
        add_query(
            normalized_locality,
            normalized_address,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(
            normalized_address,
            normalized_locality,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_locality, normalized_address, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
        add_query(normalized_address, normalized_locality, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
    elif normalized_address:
        add_query(
            normalized_address,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_address, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)
    elif normalized_locality:
        add_query(
            normalized_locality,
            normalized_district,
            OSM_ADDRESS_SEARCH_REGION,
            OSM_ADDRESS_SEARCH_COUNTRY,
        )
        add_query(normalized_locality, OSM_ADDRESS_SEARCH_REGION, OSM_ADDRESS_SEARCH_COUNTRY)

    return queries

def build_osm_address_queries(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> list[str]:
    queries: list[str] = []
    seen_queries: set[str] = set()
    resolved_terms = resolve_osm_address_search_terms(approximate_address, locality=locality)
    normalized_address = resolved_terms["address"]
    normalized_locality = resolved_terms["locality"]
    normalized_district = " ".join(str(district or "").strip().split())

    for query in compose_osm_address_queries(
        normalized_address,
        locality=normalized_locality,
        district=normalized_district,
    ):
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            continue
        seen_queries.add(normalized_query)
        queries.append(query)

    for query in compose_osm_address_queries(
        approximate_address,
        locality=locality,
        district=normalized_district,
    ):
        normalized_query = query.casefold()
        if normalized_query in seen_queries:
            continue
        seen_queries.add(normalized_query)
        queries.append(query)

    return queries

def build_osm_address_query(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> str:
    queries = build_osm_address_queries(approximate_address, locality=locality, district=district)
    return queries[0] if queries else ""

def build_osm_address_search_requests(
    approximate_address: str,
    locality: str = "",
    district: str = "",
) -> list[dict[str, str]]:
    resolved_terms = resolve_osm_address_search_terms(approximate_address, locality=locality)
    normalized_address = resolved_terms["address"]
    normalized_locality = resolved_terms["locality"]
    normalized_district = " ".join(str(district or "").strip().split())
    requests: list[dict[str, str]] = []
    seen: set[str] = set()

    def add_request(params: dict[str, str]) -> None:
        filtered = {key: value for key, value in params.items() if value}
        if not filtered:
            return
        key = json.dumps(filtered, ensure_ascii=False, sort_keys=True)
        if key in seen:
            return
        seen.add(key)
        requests.append(filtered)

    if normalized_address and normalized_locality:
        add_request(
            {
                "street": normalized_address,
                "city": normalized_locality,
                "county": normalized_district,
                "state": OSM_ADDRESS_SEARCH_REGION,
                "country": OSM_ADDRESS_SEARCH_COUNTRY,
            }
        )
        if normalized_district:
            add_request(
                {
                    "street": normalized_address,
                    "city": normalized_locality,
                    "state_district": normalized_district,
                    "state": OSM_ADDRESS_SEARCH_REGION,
                    "country": OSM_ADDRESS_SEARCH_COUNTRY,
                }
            )
    elif normalized_locality:
        add_request(
            {
                "city": normalized_locality,
                "county": normalized_district,
                "state": OSM_ADDRESS_SEARCH_REGION,
                "country": OSM_ADDRESS_SEARCH_COUNTRY,
            }
        )
        if normalized_district:
            add_request(
                {
                    "city": normalized_locality,
                    "state_district": normalized_district,
                    "state": OSM_ADDRESS_SEARCH_REGION,
                    "country": OSM_ADDRESS_SEARCH_COUNTRY,
                }
            )

    for query in build_osm_address_queries(
        approximate_address,
        locality=locality,
        district=district,
    ):
        add_request({"q": query})

    return requests

def describe_osm_address_search_request(search_params: dict[str, str]) -> str:
    if search_params.get("q"):
        return str(search_params["q"])
    parts = [
        str(search_params.get("street", "")).strip(),
        str(search_params.get("city", "")).strip(),
        str(search_params.get("county", "")).strip() or str(search_params.get("state_district", "")).strip(),
        str(search_params.get("state", "")).strip(),
        str(search_params.get("country", "")).strip(),
    ]
    return ", ".join(part for part in parts if part)

def osm_address_search_cache_path(search_params: dict[str, str]) -> Path:
    cache_key = json.dumps(search_params, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()
    return OSM_ADDRESS_SEARCH_CACHE_DIR / digest[:2] / f"{digest}.json"

def detect_osm_result_locality(address: dict[str, object]) -> str:
    for key in ("city", "town", "village", "hamlet", "municipality", "suburb", "quarter"):
        value = str(address.get(key, "")).strip()
        if value:
            return value
    return ""

def detect_osm_result_district(address: dict[str, object], display_name: str, fallback: str = "") -> str:
    haystacks = [
        str(address.get("county", "")).strip(),
        str(address.get("city_district", "")).strip(),
        str(address.get("municipality", "")).strip(),
        str(display_name or "").strip(),
    ]
    for district_name in DISTRICTS:
        normalized_district = district_name.casefold()
        for haystack in haystacks:
            normalized_haystack = haystack.casefold()
            if normalized_haystack and (
                normalized_district in normalized_haystack or normalized_haystack in normalized_district
            ):
                return district_name
    return fallback

def build_osm_result_address_line(address: dict[str, object], display_name: str) -> str:
    road = str(address.get("road", "")).strip()
    house_number = str(address.get("house_number", "")).strip()
    pedestrian = str(address.get("pedestrian", "")).strip()
    square = str(address.get("square", "")).strip()
    place = road or pedestrian or square
    if place and house_number:
        return f"{place}, {house_number}"
    if place:
        return place
    display_parts = [part.strip() for part in str(display_name or "").split(",") if part.strip()]
    return ", ".join(display_parts[:2]) if display_parts else ""

def score_osm_text_match(expected: str, candidate: str) -> float:
    expected_key = normalize_lookup_key(expected)
    candidate_key = normalize_lookup_key(candidate)
    if not expected_key or not candidate_key:
        return 0.0
    if expected_key == candidate_key:
        return 1.0
    if expected_key in candidate_key or candidate_key in expected_key:
        return 0.92
    return SequenceMatcher(None, expected_key, candidate_key).ratio()

def rank_osm_address_results(
    results: list[dict[str, object]],
    *,
    expected_address: str = "",
    expected_locality: str = "",
    expected_district: str = "",
) -> list[dict[str, object]]:
    if not results:
        return []

    scored_results: list[tuple[float, dict[str, object]]] = []
    for item in results:
        address = item.get("address") if isinstance(item.get("address"), dict) else {}
        display_name = str(item.get("display_name", "")).strip()
        locality = detect_osm_result_locality(address)
        district = detect_osm_result_district(address, display_name, fallback="")
        address_line = build_osm_result_address_line(address, display_name)
        score = 0.0
        if expected_address:
            score += score_osm_text_match(expected_address, address_line or display_name) * 4.0
        if expected_locality:
            score += score_osm_text_match(expected_locality, locality or display_name) * 3.0
        if expected_district:
            score += score_osm_text_match(expected_district, district or display_name) * 1.5
        scored_results.append((score, item))

    scored_results.sort(
        key=lambda pair: (
            -pair[0],
            str(pair[1].get("display_name", "")),
        )
    )
    return [item for _, item in scored_results]

def load_cached_osm_address_results(search_params: dict[str, str]) -> list[dict[str, object]] | None:
    cache_path = osm_address_search_cache_path(search_params)
    if not cache_path.exists():
        return None
    age = time.time() - cache_path.stat().st_mtime
    if age > OSM_ADDRESS_SEARCH_CACHE_MAX_AGE:
        return None
    try:
        payload = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, list) else None

def save_cached_osm_address_results(search_params: dict[str, str], results: list[dict[str, object]]) -> None:
    cache_path = osm_address_search_cache_path(search_params)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(results, ensure_ascii=False), encoding="utf-8")

def fetch_osm_address_results(search_params: dict[str, str]) -> list[dict[str, object]]:
    cached_results = load_cached_osm_address_results(search_params)
    if cached_results is not None:
        return cached_results

    bounds = list(get_map_bundle().get("bounds", []))
    if len(bounds) != 4:
        raise RuntimeError("map_bounds_unavailable")
    min_lon, min_lat, max_lon, max_lat = bounds
    params = {
        "format": "jsonv2",
        "limit": str(OSM_ADDRESS_SEARCH_LIMIT),
        "addressdetails": "1",
        "countrycodes": "ru",
        "viewbox": f"{min_lon},{max_lat},{max_lon},{min_lat}",
        "bounded": "1",
        "accept-language": "ru",
    }
    params.update(search_params)
    upstream_url = f"{OSM_ADDRESS_SEARCH_URL}?{urllib.parse.urlencode(params)}"
    upstream_request = urllib.request.Request(
        upstream_url,
        headers={
            "User-Agent": f"EAOMapAddressSearch/1.0 (+{request.host_url.rstrip('/')})",
            "Accept": "application/json",
            "Accept-Language": "ru",
            "Connection": "close",
        },
    )

    for attempt in range(1, OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS + 1):
        try:
            global _osm_address_search_last_requested_at
            with _osm_address_search_lock:
                wait_seconds = OSM_ADDRESS_SEARCH_MIN_INTERVAL - (
                    time.monotonic() - _osm_address_search_last_requested_at
                )
                if wait_seconds > 0:
                    time.sleep(wait_seconds)
                _osm_address_search_last_requested_at = time.monotonic()

            with urllib.request.urlopen(upstream_request, timeout=OSM_ADDRESS_SEARCH_TIMEOUT) as upstream_response:
                payload = json.loads(upstream_response.read().decode("utf-8"))
                results = payload if isinstance(payload, list) else []
                save_cached_osm_address_results(search_params, results)
                return results
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError, ConnectionResetError, http.client.HTTPException) as exc:
            if attempt < OSM_ADDRESS_SEARCH_RETRY_ATTEMPTS:
                time.sleep(OSM_ADDRESS_SEARCH_RETRY_DELAY * attempt)
                continue
            raise RuntimeError("osm_address_search_failed") from exc

def format_osm_address_result(
    item: dict[str, object],
    *,
    fallback_district: str = "",
) -> dict[str, object] | None:
    try:
        latitude = float(item.get("lat") or 0.0)
        longitude = float(item.get("lon") or 0.0)
    except (TypeError, ValueError):
        return None

    if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        return None

    address = item.get("address") if isinstance(item.get("address"), dict) else {}
    display_name = str(item.get("display_name", "")).strip()
    locality = detect_osm_result_locality(address)
    district = detect_osm_result_district(address, display_name, fallback=fallback_district)
    address_line = build_osm_result_address_line(address, display_name)
    if address_line and locality and locality.casefold() not in address_line.casefold():
        display_value = f"{address_line}, {locality}"
    else:
        display_value = address_line or locality or display_name
    title = display_value or display_name or "Адрес из OSM"

    return {
        "source": "osm",
        "title": title,
        "displayValue": display_value or title,
        "approximateAddress": address_line or display_value or title,
        "meta": display_name or title,
        "badge": "OSM",
        "latitude": latitude,
        "longitude": longitude,
        "locality": locality,
        "district": district,
        "hint": f"Точная точка взята из OSM: «{title}».",
    }
