from __future__ import annotations

from pathlib import Path

from app.data_access import DATABASE_PATH, fetch_objects_for_map, sync_object_map_positions, uses_remote_service
from generate_eao_svg import generate_snapshot


ROOT_DIR = Path(__file__).resolve().parents[1]
SVG_PATH = ROOT_DIR / "eao_snapshot.svg"
SVG_CACHE_PATH = ROOT_DIR / "cache" / "eao_osm.json"
SVG_SOURCE_DIRS = (
    ROOT_DIR / "app" / "templates" / "svg",
    ROOT_DIR / "app" / "static" / "svg",
)
SVG_SOURCE_FILES = (
    ROOT_DIR / "generate_eao_svg.py",
    ROOT_DIR / "app" / "svg_assets.py",
)


def ensure_map_snapshot() -> None:
    if not snapshot_needs_regeneration():
        return
    regenerate_map_snapshot()


def regenerate_map_snapshot() -> None:
    snapshot = generate_snapshot(
        output_path=SVG_PATH,
        cache_path=SVG_CACHE_PATH,
        repair_objects=fetch_objects_for_map(),
    )
    sync_object_map_positions(snapshot.get("positioned_objects", []))


def snapshot_needs_regeneration() -> bool:
    if not SVG_PATH.exists():
        return True
    snapshot_mtime = SVG_PATH.stat().st_mtime
    dependency_paths = [*SVG_SOURCE_FILES]
    if not uses_remote_service():
        dependency_paths.insert(0, DATABASE_PATH)
    dependency_paths.extend(iter_snapshot_dependency_files())
    for dependency_path in dependency_paths:
        if not dependency_path.exists():
            continue
        if dependency_path.stat().st_mtime > snapshot_mtime:
            return True
    return False


def iter_snapshot_dependency_files() -> list[Path]:
    dependency_files: list[Path] = []
    for source_dir in SVG_SOURCE_DIRS:
        if not source_dir.exists():
            continue
        dependency_files.extend(path for path in source_dir.rglob("*") if path.is_file())
    return dependency_files
