"""SQLite connection management and schema initialization."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config.settings import get_settings


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    email TEXT,
    region TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    is_returnable INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    purchase_date TEXT NOT NULL,
    delivery_date TEXT NULL,
    purchase_channel TEXT NOT NULL,
    region TEXT NOT NULL,
    order_status TEXT,
    created_at TEXT,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE IF NOT EXISTS order_items (
    item_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES orders(order_id),
    FOREIGN KEY (product_id) REFERENCES products(product_id)
);

CREATE TABLE IF NOT EXISTS return_requests (
    request_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    customer_message TEXT NOT NULL,
    request_date TEXT NOT NULL,
    product_condition TEXT,
    purchase_proof_available INTEGER,
    packaging_available INTEGER,
    request_status TEXT,
    created_at TEXT,
    FOREIGN KEY (order_id) REFERENCES orders(order_id)
);

CREATE TABLE IF NOT EXISTS policy_versions (
    policy_id TEXT PRIMARY KEY,
    version TEXT NOT NULL,
    effective_from TEXT NOT NULL,
    effective_until TEXT NULL,
    region TEXT NOT NULL,
    purchase_channel TEXT NOT NULL,
    is_active INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS review_records (
    review_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    ai_recommendation TEXT NOT NULL,
    rule_reason TEXT,
    final_reviewer_decision TEXT,
    reviewer_name TEXT,
    override_reason TEXT,
    generated_response TEXT,
    edited_response TEXT,
    review_status TEXT,
    reviewed_at TEXT,
    FOREIGN KEY (request_id) REFERENCES return_requests(request_id)
);

CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items(product_id);
CREATE INDEX IF NOT EXISTS idx_return_requests_order_id ON return_requests(order_id);
CREATE INDEX IF NOT EXISTS idx_policy_lookup ON policy_versions(region, purchase_channel, is_active);
CREATE INDEX IF NOT EXISTS idx_review_records_request_id ON review_records(request_id);
"""


def get_db_path(db_path: Path | str | None = None) -> Path:
    """Resolve database path from explicit argument or current settings."""
    if db_path is not None:
        return Path(db_path)
    return get_settings().database_path


def get_connection(db_path: Path | str | None = None) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and Row factory."""
    resolved = get_db_path(db_path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(resolved))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


@contextmanager
def db_session(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Context manager yielding a committed/rolled-back SQLite connection."""
    conn = get_connection(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_database(db_path: Path | str | None = None, reset: bool = False) -> Path:
    """Initialize SQLite tables and indexes. Optionally wipe existing tables first."""
    resolved = get_db_path(db_path)
    if reset and resolved.exists():
        resolved.unlink()
    with db_session(resolved) as conn:
        conn.executescript(SCHEMA_SQL)
    return resolved
