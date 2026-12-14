"""Explicit local launcher for the fictional demo."""

import uvicorn
from sqlalchemy.engine import make_url

from app.config import LOCAL_HOSTS, get_settings
from app.main import create_app


def main() -> None:
    if make_url(get_settings().normalized_database_url).host not in LOCAL_HOSTS:
        raise SystemExit("The local launcher requires a database on the same computer.")
    uvicorn.run(
        create_app(local_development=True), host="127.0.0.1", port=8000, proxy_headers=False
    )


if __name__ == "__main__":
    main()
