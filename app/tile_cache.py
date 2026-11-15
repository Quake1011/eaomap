from __future__ import annotations

import json
import re
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterator


MINIMUM_FALLBACK_TTL = 7 * 24 * 60 * 60


@dataclass(frozen=True)
class CachedTile:
    body: bytes
    content_type: str
    cache_control: str
    etag: str | None
    last_modified: str | None
    expires: str | None
    fresh_until: float

    @property
    def is_fresh(self) -> bool:
        return self.fresh_until > time.time()

    def response_headers(self) -> dict[str, str]:
        headers = {"Cache-Control": self.cache_control}
        if self.etag:
            headers["ETag"] = self.etag
        if self.last_modified:
            headers["Last-Modified"] = self.last_modified
        if self.expires:
            headers["Expires"] = self.expires
        return headers

    def conditional_headers(self) -> dict[str, str]:
        headers: dict[str, str] = {}
        if self.etag:
            headers["If-None-Match"] = self.etag
        if self.last_modified:
            headers["If-Modified-Since"] = self.last_modified
        return headers


class OSMTileCache:
    def __init__(self, root: Path, *, fallback_ttl: int) -> None:
        self.root = root
        self.fallback_ttl = max(MINIMUM_FALLBACK_TTL, int(fallback_ttl))
        self._locks: dict[tuple[int, int, int], threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _paths(self, z: int, x: int, y: int) -> tuple[Path, Path]:
        tile_path = self.root / str(z) / str(x) / f"{y}.png"
        return tile_path, tile_path.with_suffix(".json")

    @contextmanager
    def lock(self, z: int, x: int, y: int) -> Iterator[None]:
        key = (z, x, y)
        with self._locks_guard:
            tile_lock = self._locks.setdefault(key, threading.Lock())
        with tile_lock:
            yield

    def read(self, z: int, x: int, y: int) -> CachedTile | None:
        tile_path, metadata_path = self._paths(z, x, y)
        if not tile_path.is_file() or not metadata_path.is_file():
            return None
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            return CachedTile(
                body=tile_path.read_bytes(),
                content_type=str(metadata.get("content_type") or "image/png"),
                cache_control=str(metadata.get("cache_control") or f"public, max-age={self.fallback_ttl}"),
                etag=str(metadata["etag"]) if metadata.get("etag") else None,
                last_modified=str(metadata["last_modified"]) if metadata.get("last_modified") else None,
                expires=str(metadata["expires"]) if metadata.get("expires") else None,
                fresh_until=float(metadata.get("fresh_until") or 0),
            )
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            return None

    def store(
        self,
        z: int,
        x: int,
        y: int,
        body: bytes,
        *,
        content_type: str,
        cache_control: str | None,
        etag: str | None,
        last_modified: str | None,
        expires: str | None,
    ) -> CachedTile:
        ttl = self._ttl(cache_control, expires)
        normalized_cache_control = str(cache_control or f"public, max-age={ttl}")
        tile = CachedTile(
            body=body,
            content_type=content_type or "image/png",
            cache_control=normalized_cache_control,
            etag=etag,
            last_modified=last_modified,
            expires=expires,
            fresh_until=time.time() + ttl,
        )
        directives = normalized_cache_control.lower()
        if "no-store" in directives or "private" in directives:
            self.delete(z, x, y)
            return tile
        self._write(z, x, y, tile)
        return tile

    def refresh(self, z: int, x: int, y: int, tile: CachedTile, headers) -> CachedTile:
        cache_control = headers.get("Cache-Control") or tile.cache_control
        etag = headers.get("ETag") or tile.etag
        last_modified = headers.get("Last-Modified") or tile.last_modified
        expires = headers.get("Expires") or tile.expires
        return self.store(
            z,
            x,
            y,
            tile.body,
            content_type=headers.get("Content-Type") or tile.content_type,
            cache_control=cache_control,
            etag=etag,
            last_modified=last_modified,
            expires=expires,
        )

    def delete(self, z: int, x: int, y: int) -> None:
        tile_path, metadata_path = self._paths(z, x, y)
        for path in (tile_path, metadata_path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass

    def _write(self, z: int, x: int, y: int, tile: CachedTile) -> None:
        tile_path, metadata_path = self._paths(z, x, y)
        tile_path.parent.mkdir(parents=True, exist_ok=True)
        metadata = {
            "content_type": tile.content_type,
            "cache_control": tile.cache_control,
            "etag": tile.etag,
            "last_modified": tile.last_modified,
            "expires": tile.expires,
            "fresh_until": tile.fresh_until,
        }
        suffix = ".tmp-" + str(threading.get_ident())
        tile_temp = tile_path.with_name(tile_path.name + suffix)
        metadata_temp = metadata_path.with_name(metadata_path.name + suffix)
        try:
            tile_temp.write_bytes(tile.body)
            metadata_temp.write_text(json.dumps(metadata), encoding="utf-8")
            tile_temp.replace(tile_path)
            metadata_temp.replace(metadata_path)
        finally:
            tile_temp.unlink(missing_ok=True)
            metadata_temp.unlink(missing_ok=True)

    def _ttl(self, cache_control: str | None, expires: str | None) -> int:
        value = str(cache_control or "")
        value_lower = value.lower()
        if "no-store" in value_lower or "no-cache" in value_lower:
            return 0
        max_age = re.search(r"(?:^|,)\s*max-age\s*=\s*\"?(\d+)", value, re.IGNORECASE)
        if max_age:
            return int(max_age.group(1))
        if expires:
            try:
                return max(0, int(parsedate_to_datetime(expires).timestamp() - time.time()))
            except (TypeError, ValueError, OverflowError):
                pass
        return self.fallback_ttl
