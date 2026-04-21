from __future__ import annotations

import os

from app.settings import service_port
from app.web import main as backend_main


def main() -> None:
    os.environ.setdefault("PORT", str(service_port("backend")))
    backend_main()


if __name__ == "__main__":
    main()
