"""EAO map application package."""

from pathlib import Path

from jinja2 import ModuleLoader


def template_loader() -> ModuleLoader | None:
    directory = Path(__file__).parent / "compiled_templates"
    return ModuleLoader(str(directory)) if directory.is_dir() else None

