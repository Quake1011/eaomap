from __future__ import annotations

from pathlib import Path

from jinja2 import Environment

from app import template_loader


APP_DIR = Path(__file__).resolve().parent
TEMPLATE_DIR = APP_DIR / "templates" / "svg"
STATIC_DIR = APP_DIR / "static" / "svg"


def _replace_tokens(template: str, tokens: dict[str, object] | None = None) -> str:
    rendered = template
    for key, value in (tokens or {}).items():
        rendered = rendered.replace(f"__{key}__", str(value))
    return rendered


def load_static_text(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


def render_template(name: str, tokens: dict[str, object] | None = None) -> str:
    if loader := template_loader():
        template = Environment(loader=loader).get_template("svg/" + name).render()
    else:
        template = (TEMPLATE_DIR / name).read_text(encoding="utf-8")
    return _replace_tokens(template, tokens).strip()

