from __future__ import annotations

from flask import Flask

from app.settings import runtime_dev, service_host, service_port, service_threads


def run_service(app: Flask, name: str, *, port: int | None = None) -> None:
    host = service_host(name)
    listen_port = int(port or service_port(name))
    if runtime_dev():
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
    )
