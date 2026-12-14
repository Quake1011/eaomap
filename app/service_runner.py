from __future__ import annotations

from ipaddress import ip_address
import os

from flask import Flask

from app.settings import runtime_dev, service_host, service_port, service_threads


def run_service(app: Flask, name: str, *, port: int | None = None) -> None:
    host = service_host(name)
    listen_port = int(port or service_port(name))
    options = {}
    if name in {"frontend", "backend"}:
        # Trust one known hop only. The frontend replaces X-Forwarded-For.
        default = "127.0.0.1" if name == "backend" else ""
        peer = os.getenv(f"EAO_{name.upper()}_TRUSTED_PROXY", default).strip()
        if peer:
            options.update(trusted_proxy=str(ip_address(peer)), trusted_proxy_headers={"x-forwarded-for"})
    if runtime_dev():
        if options:
            from waitress.proxy_headers import proxy_headers_middleware
            app.wsgi_app = proxy_headers_middleware(app.wsgi_app, **options)
        app.run(
            host=host,
            port=listen_port,
            debug=False,
            use_debugger=False,
            use_reloader=False,
        )
        return

    from waitress import serve

    serve(
        app,
        host=host,
        port=listen_port,
        threads=service_threads(name),
        ident="EAO Map",
        max_request_body_size=app.config.get("MAX_CONTENT_LENGTH") or 1073741824,
        **options,
    )
