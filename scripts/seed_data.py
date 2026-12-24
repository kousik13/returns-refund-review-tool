"""CLI script to seed synthetic orders, products, policies, and return requests."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config.settings import get_settings
from app.database.seed_data import seed_database


def main() -> None:
    settings = get_settings()
    settings.ensure_directories()
    counts = seed_database(db_path=settings.database_path, reset=True)
    print(f"Seeded SQLite database at {settings.database_path}: {counts}")


if __name__ == "__main__":
    main()
