from __future__ import annotations

import hashlib
import http.client
import mimetypes
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path, PurePosixPath

from flask import Blueprint, Response, current_app, request

from app.settings import (
    feature_enabled,
    npm_proxy_allowed_packages,
    npm_proxy_base_url,
    npm_proxy_cache_max_age,
    npm_proxy_retry_attempts,
    npm_proxy_retry_delay,
    npm_proxy_timeout,
    osm_tile_cache_max_age,
    osm_tile_max_z,
    osm_tile_retry_attempts,
    osm_tile_retry_delay,
    osm_tile_template,
    osm_tile_timeout,
)
from app.tile_cache import OSMTileCache


proxy_api = Blueprint("proxy_api", __name__)
ROOT_DIR = Path(__file__).resolve().parents[1]
OSM_TILE_PROXY_TEMPLATE = osm_tile_template()
OSM_TILE_PROXY_MAX_Z = osm_tile_max_z()
OSM_TILE_CACHE_MAX_AGE = osm_tile_cache_max_age()
OSM_TILE_PROXY_TIMEOUT = osm_tile_timeout()
OSM_TILE_PROXY_RETRY_ATTEMPTS = osm_tile_retry_attempts()
OSM_TILE_PROXY_RETRY_DELAY = osm_tile_retry_delay()
OSM_TILE_CACHE = OSMTileCache(
    ROOT_DIR / "cache" / "osm_tiles" / hashlib.sha1(OSM_TILE_PROXY_TEMPLATE.encode("utf-8")).hexdigest()[:12],
    fallback_ttl=OSM_TILE_CACHE_MAX_AGE,
)
NPM_PROXY_BASE_URL = npm_proxy_base_url()
NPM_PROXY_CACHE_DIR = ROOT_DIR / "cache" / "npm_proxy"
NPM_PROXY_CACHE_MAX_AGE = npm_proxy_cache_max_age()
NPM_PROXY_TIMEOUT = npm_proxy_timeout()
NPM_PROXY_RETRY_ATTEMPTS = npm_proxy_retry_attempts()
NPM_PROXY_RETRY_DELAY = npm_proxy_retry_delay()
NPM_PROXY_ALLOWED_PACKAGES = npm_proxy_allowed_packages()


def is_allowed_npm_proxy_resource(resource: str) -> bool:
    normalized = str(resource or "").strip().lstrip("/")
    if not normalized:
        return False
    return any(
        normalized == package_name or normalized.startswith(f"{package_name}/")
        for package_name in NPM_PROXY_ALLOWED_PACKAGES
    )

def npm_proxy_cache_path(resource: str) -> Path | None:
    normalized = str(resource or "").strip().lstrip("/")
    if not normalized:
        return None
    pure_path = PurePosixPath(normalized)
    if pure_path.is_absolute() or any(part in {"", ".", ".."} for part in pure_path.parts):
        return None
    digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()
    return NPM_PROXY_CACHE_DIR / digest[:2] / f"{digest}.cache"

def npm_proxy_content_type(resource: str, upstream_content_type: str | None = None) -> str:
    if upstream_content_type:
        return upstream_content_type
    normalized = str(resource or "").lower()
    if normalized.endswith("/+esm") or normalized.endswith(".js"):
        return "application/javascript; charset=utf-8"
    if normalized.endswith(".css"):
        return "text/css; charset=utf-8"
    if normalized.endswith(".json") or normalized.endswith(".map"):
        return "application/json; charset=utf-8"
    guessed_type, _ = mimetypes.guess_type(normalized)
    return guessed_type or "application/octet-stream"

def tile_response(tile, cache_status: str) -> Response:
    response = Response(tile.body, content_type=tile.content_type)
    for header_name, header_value in tile.response_headers().items():
        response.headers[header_name] = header_value
    response.headers["X-Map-Tile-Cache"] = cache_status
    return response

@proxy_api.get("/npm/<path:resource>")
def npm_asset_proxy(resource: str) -> object:
    if not feature_enabled("npm_proxy", True):
        return Response(status=404)
    if not is_allowed_npm_proxy_resource(resource):
        return Response(status=404)

    cache_path = npm_proxy_cache_path(resource)
    if cache_path is None:
        return Response(status=404)

    if cache_path.exists():
        response = Response(cache_path.read_bytes())
        response.headers["Content-Type"] = npm_proxy_content_type(resource)
        response.headers["Cache-Control"] = f"public, max-age={NPM_PROXY_CACHE_MAX_AGE}, immutable"
        return response

    upstream_url = f"{NPM_PROXY_BASE_URL}{resource.lstrip('/')}"
    upstream_request = urllib.request.Request(
        upstream_url,
        headers={
            "User-Agent": f"EAOMapAssetProxy/1.0 (+{request.host_url.rstrip('/')})",
            "Accept": "text/css,application/javascript,text/javascript,*/*;q=0.8",
            "Connection": "close",
        },
    )

    for attempt in range(1, NPM_PROXY_RETRY_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(upstream_request, timeout=NPM_PROXY_TIMEOUT) as upstream_response:
                payload = upstream_response.read()
                cache_path.parent.mkdir(parents=True, exist_ok=True)
                cache_path.write_bytes(payload)
                response = Response(payload)
                response.headers["Content-Type"] = npm_proxy_content_type(
                    resource,
                    upstream_response.headers.get("Content-Type"),
                )
                response.headers["Cache-Control"] = upstream_response.headers.get(
                    "Cache-Control",
                    f"public, max-age={NPM_PROXY_CACHE_MAX_AGE}, immutable",
                )
                return response
        except urllib.error.HTTPError as exc:
            return Response(status=exc.code if exc.code == 404 else 502)
        except (
            urllib.error.URLError,
            TimeoutError,
            ConnectionResetError,
            http.client.HTTPException,
        ) as exc:
            if attempt < NPM_PROXY_RETRY_ATTEMPTS:
                time.sleep(NPM_PROXY_RETRY_DELAY * attempt)
                continue
            current_app.logger.warning(
                "NPM asset proxy failed for %s after %s attempts: %s",
                upstream_url,
                attempt,
                exc,
            )
            return Response(status=502)

@proxy_api.get("/api/map-tiles/osm/<int:z>/<int:x>/<int:y>.png")
def osm_tile_proxy(z: int, x: int, y: int) -> object:
    if not feature_enabled("tile_proxy", True):
        return Response(status=404)
    if z < 0 or z > OSM_TILE_PROXY_MAX_Z:
        return Response(status=404)

    tile_count = 1 << z
    if y < 0 or y >= tile_count:
        return Response(status=404)

    x = x % tile_count
    upstream_url = OSM_TILE_PROXY_TEMPLATE.format(z=z, x=x, y=y)
    transient_errors = (
        urllib.error.URLError,
        TimeoutError,
        ConnectionResetError,
        http.client.HTTPException,
    )
    cached_tile = OSM_TILE_CACHE.read(z, x, y)
    if cached_tile and cached_tile.is_fresh:
        return tile_response(cached_tile, "HIT")

    with OSM_TILE_CACHE.lock(z, x, y):
        cached_tile = OSM_TILE_CACHE.read(z, x, y)
        if cached_tile and cached_tile.is_fresh:
            return tile_response(cached_tile, "HIT")

        headers = {
            "User-Agent": f"EAO-Map/1.1 (+{request.host_url.rstrip('/')})",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Connection": "close",
        }
        if request.referrer:
            headers["Referer"] = request.referrer
        if cached_tile:
            headers.update(cached_tile.conditional_headers())
        upstream_request = urllib.request.Request(upstream_url, headers=headers)
        last_error: Exception | None = None

        for attempt in range(1, OSM_TILE_PROXY_RETRY_ATTEMPTS + 1):
            try:
                with urllib.request.urlopen(upstream_request, timeout=OSM_TILE_PROXY_TIMEOUT) as upstream_response:
                    tile = OSM_TILE_CACHE.store(
                        z,
                        x,
                        y,
                        upstream_response.read(),
                        content_type=upstream_response.headers.get_content_type() or "image/png",
                        cache_control=upstream_response.headers.get("Cache-Control"),
                        etag=upstream_response.headers.get("ETag"),
                        last_modified=upstream_response.headers.get("Last-Modified"),
                        expires=upstream_response.headers.get("Expires"),
                    )
                    return tile_response(tile, "MISS")
            except urllib.error.HTTPError as exc:
                if exc.code == 304 and cached_tile:
                    tile = OSM_TILE_CACHE.refresh(z, x, y, cached_tile, exc.headers)
                    return tile_response(tile, "REVALIDATED")
                if exc.code == 404:
                    return Response(status=404)
                if exc.code != 429 and not 500 <= exc.code < 600:
                    last_error = exc
                    break
                last_error = exc
            except transient_errors as exc:
                last_error = exc

            if attempt < OSM_TILE_PROXY_RETRY_ATTEMPTS:
                time.sleep(OSM_TILE_PROXY_RETRY_DELAY * attempt)

        if cached_tile and last_error:
            current_app.logger.info(
                "Serving a stale OSM tile after upstream failure for z=%s x=%s y=%s: %s",
                z,
                x,
                y,
                last_error,
            )
            response = tile_response(cached_tile, "STALE")
            response.headers["Cache-Control"] = "public, max-age=0, stale-if-error=3600"
            response.headers["Warning"] = '110 - "Response is stale"'
            return response

        current_app.logger.warning(
            "OSM tile proxy failed for %s after %s attempts: %s",
            upstream_url,
            OSM_TILE_PROXY_RETRY_ATTEMPTS,
            last_error or "upstream request failed",
        )
        return Response(status=502)

@proxy_api.get("/api/demo-photo/<path:photo_key>.svg")
def demo_photo_asset(photo_key: str) -> object:
    if not feature_enabled("demo_photo_proxy", True):
        return Response(status=404)
    normalized_key = str(photo_key or "").strip().replace("\\", "/").strip("/")
    if not normalized_key:
        return Response(status=404)

    position = normalized_key.rsplit("-", 1)[-1]
    label = f"Материал {position}" if position in {"1", "2", "3", "4"} else "Карта проектов ЕАО"
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 860" role="img" aria-label="Демонстрационный материал">
  <rect width="1280" height="860" fill="#eaf1ff"/>
  <g font-family="Segoe UI, sans-serif" fill="#18376d">
    <text x="88" y="130" font-size="36" font-weight="600">{label}</text>
    <text x="84" y="238" font-size="74" font-weight="700">Демонстрационный объект</text>
    <text x="88" y="316" font-size="40">Фотография пока не добавлена</text>
  </g>
  <path fill="#cfdef7" d="M0 640 220 490 440 610 760 432 960 555 1160 432 1280 514V860H0Z"/>
  <path fill="#acc6ee" d="M0 718 360 550 630 710 950 570 1280 710V860H0Z"/>
  <g stroke="#315ca8" stroke-width="8" fill="#fff" stroke-linejoin="round">
    <path d="M-5 789h1290M263 788V590h752v198M477 788V559h326v229M443 559l197-99 197 99Z"/>
    <path d="M312 638h120v77H312zM851 638h120v77H851zM587 789V635h106v154M519 590v164M759 590v164"/>
    <path d="M640 460v-93"/>
  </g>
  <path fill="#cd2946" d="M644 367h84l-15 19 15 19h-84Z"/>
</svg>"""
    response = Response(svg, mimetype="image/svg+xml")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response
