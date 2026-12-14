"""Runs only in the local compiler stage. The runtime receives /release only."""
from pathlib import Path
import py_compile

from flask import Flask

out = Path("/release")
templates = Path("app/compiled_templates")
app = Flask("app", root_path="/app/app")
app.jinja_env.compile_templates(
    str(templates), extensions=["html", "tpl"], zip=None, ignore_errors=False
)
for source in [Path("generate_eao_svg.py"), *Path("app").rglob("*.py")]:
    py_compile.compile(
        str(source), cfile=str(out / source.with_suffix(".pyc")), doraise=True,
        dfile=str(Path("/app") / source),
        invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH,
    )
