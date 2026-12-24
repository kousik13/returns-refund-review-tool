"""CLI script to initialize the SQLite database schema."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config.settings import get_settings
from app.database.connection import init_database


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    db_path = init_database(db_path=settings.database_path, reset=False)
    print(f"Database initialized at: {db_path}")


if __name__ == "__main__":
    main()
