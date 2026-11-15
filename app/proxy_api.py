from __future__ import annotations

import hashlib
import html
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

    digest = hashlib.sha1(normalized_key.encode("utf-8")).hexdigest()
    accent = f"#{digest[:6]}"
    accent_soft = f"#{digest[6:12]}"
    accent_warm = f"#{digest[12:18]}"
    safe_label = html.escape(normalized_key.replace("-", " ").upper()[:48])
    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 860" role="img" aria-label="Демо-фото объекта">
  <defs>
<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
  <stop offset="0%" stop-color="{accent}"/>
  <stop offset="55%" stop-color="{accent_soft}"/>
  <stop offset="100%" stop-color="{accent_warm}"/>
</linearGradient>
<pattern id="grid" width="72" height="72" patternUnits="userSpaceOnUse">
  <path d="M72 0H0V72" fill="none" stroke="rgba(255,255,255,0.12)" stroke-width="1"/>
</pattern>
  </defs>
  <rect width="1280" height="860" fill="url(#bg)"/>
  <rect width="1280" height="860" fill="url(#grid)"/>
  <circle cx="214" cy="180" r="140" fill="rgba(255,255,255,0.10)"/>
  <circle cx="1080" cy="148" r="168" fill="rgba(255,255,255,0.08)"/>
  <circle cx="1120" cy="700" r="216" fill="rgba(255,255,255,0.10)"/>
  <path d="M0 640C160 560 280 574 420 628C560 682 690 726 850 680C1010 634 1120 560 1280 590V860H0Z" fill="rgba(255,255,255,0.16)"/>
  <rect x="68" y="68" width="1144" height="724" rx="34" fill="rgba(9,18,27,0.18)" stroke="rgba(255,255,255,0.28)"/>
  <text x="104" y="160" fill="white" font-size="42" font-weight="700" font-family="'Segoe UI', Tahoma, sans-serif">EAO MAP</text>
  <text x="104" y="220" fill="rgba(255,255,255,0.92)" font-size="76" font-weight="800" font-family="'Segoe UI', Tahoma, sans-serif">Демо-фото объекта</text>
  <text x="104" y="288" fill="rgba(255,255,255,0.82)" font-size="28" font-weight="500" font-family="'Segoe UI', Tahoma, sans-serif">Локальная заглушка без внешних CDN и фотосервисов</text>
  <text x="104" y="740" fill="rgba(255,255,255,0.74)" font-size="24" font-weight="600" font-family="'Segoe UI', Tahoma, sans-serif">{safe_label}</text>
</svg>"""
    response = Response(svg, mimetype="image/svg+xml")
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response
