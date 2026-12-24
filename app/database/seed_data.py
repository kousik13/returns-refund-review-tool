"""Synthetic dataset generator for orders.db covering all mandatory scenarios."""

from __future__ import annotations

from pathlib import Path
from app.database.connection import db_session, init_database

CUSTOMERS = [
    ("CUST-001", "Aarav Mehta", "aarav.mehta@example.com", "US"),
    ("CUST-002", "Sophia Lin", "sophia.lin@example.com", "US"),
    ("CUST-003", "Liam O'Connor", "liam.oconnor@example.com", "US"),
    ("CUST-004", "Emma Johansson", "emma.johansson@example.com", "EU"),
    ("CUST-005", "Lucas Weber", "lucas.weber@example.com", "EU"),
    ("CUST-006", "Chloe Dubois", "chloe.dubois@example.com", "EU"),
    ("CUST-007", "Oliver Bennett", "oliver.bennett@example.com", "UK"),
    ("CUST-008", "Maya Patel", "maya.patel@example.com", "US"),
    ("CUST-009", "Noah Kim", "noah.kim@example.com", "US"),
    ("CUST-010", "Isabella Rossi", "isabella.rossi@example.com", "EU"),
    ("CUST-011", "Ethan Brooks", "ethan.brooks@example.com", "UK"),
    ("CUST-012", "Hannah Vance", "hannah.vance@example.com", "US"),
    ("CUST-013", "Kenji Takahashi", "kenji.takahashi@example.com", "APAC"),
    ("CUST-014", "Priya Nair", "priya.nair@example.com", "APAC"),
    ("CUST-015", "Mateo Silva", "mateo.silva@example.com", "US"),
    ("CUST-016", "Amelia Clarke", "amelia.clarke@example.com", "UK"),
]

# 22 products across all 6 required categories, including non-returnable items (is_returnable=0)
PRODUCTS = [
    ("PROD-001", "AeroSound Noise-Canceling Headphones", "Electronics", 1),
    ("PROD-002", "4K UltraSharp USB-C Monitor 27\"", "Electronics", 1),
    ("PROD-003", "SmartWatch Pulse Pro", "Electronics", 1),
    ("PROD-004", "Final-Sale Wireless Earbuds (Clearance)", "Electronics", 0),
    ("PROD-005", "Merino Wool Crewneck Sweater", "Clothing", 1),
    ("PROD-006", "Tailored Linen Blazer", "Clothing", 1),
    ("PROD-007", "All-Weather Running Jacket", "Clothing", 1),
    ("PROD-008", "Custom Monogrammed Silk Scarf", "Clothing", 0),
    ("PROD-009", "BaristaPro Espresso Machine", "Home Appliances", 1),
    ("PROD-010", "HEPA Air Purifier QuietFlow", "Home Appliances", 1),
    ("PROD-011", "Ceramic Induction Kettle", "Home Appliances", 1),
    ("PROD-012", "Installed Smart Thermostat Unit", "Home Appliances", 0),
    ("PROD-013", "Designing Reliable AI Systems (Hardcover)", "Books", 1),
    ("PROD-014", "Modern Distributed Architectures", "Books", 1),
    ("PROD-015", "Collector's Signed Art Monograph", "Books", 0),
    ("PROD-016", "HydraCalm Barrier Face Cream", "Beauty and Personal Care", 1),
    ("PROD-017", "Botanical Vitamin C Serum (Sealed)", "Beauty and Personal Care", 1),
    ("PROD-018", "Artisanal Fragrance Discovery Vial Set", "Beauty and Personal Care", 0),
    ("PROD-019", "Organic Ceremonial Matcha Tin", "Groceries", 0),
    ("PROD-020", "Single-Origin Espresso Beans 1kg", "Groceries", 0),
    ("PROD-021", "Cold-Pressed Extra Virgin Olive Oil", "Groceries", 0),
    ("PROD-022", "Mechanical Tactile Keyboard", "Electronics", 1),
]

POLICY_VERSIONS = [
    # Version 1.0: 2026-01-01 to 2026-06-30 (7-day return window)
    ("POL-V1-US-WEB", "1.0", "2026-01-01", "2026-06-30", "US", "Web", 1),
    ("POL-V1-EU-APP", "1.0", "2026-01-01", "2026-06-30", "EU", "Mobile App", 1),
    # Version 2.0: 2026-07-01 to 2026-11-30 (10-day return window)
    ("POL-V2-US-WEB", "2.0", "2026-07-01", "2026-11-30", "US", "Web", 1),
    ("POL-V2-US-APP", "2.0", "2026-07-01", "2026-11-30", "US", "Mobile App", 1),
    ("POL-V2-EU-WEB", "2.0", "2026-07-01", "2026-11-30", "EU", "Web", 1),
    # Version 3.0: 2026-12-01 onwards (14-day return window)
    ("POL-V3-US-WEB", "3.0", "2026-12-01", None, "US", "Web", 1),
    ("POL-V3-US-APP", "3.0", "2026-12-01", None, "US", "Mobile App", 1),
    ("POL-V3-EU-WEB", "3.0", "2026-12-01", None, "EU", "Web", 1),
    ("POL-V3-UK-WEB", "3.0", "2026-12-01", None, "UK", "Web", 1),
]

# 32 orders across policy versions, regions, channels, delivery dates, and NULL delivery_dates
ORDERS = [
    # Scenario 1 pair: exact same customer message, different delivery dates (v3.0, 14-day window)
    ("ORD-1001", "CUST-001", "2026-12-02", "2026-12-12", "Web", "US", "delivered", "2026-12-02T10:15:00+00:00"),
    ("ORD-1002", "CUST-002", "2026-12-02", "2026-12-03", "Web", "US", "delivered", "2026-12-02T11:00:00+00:00"),
    # Scenario 3: exactly on v2.0 10-day boundary (delivered 2026-11-10, request 2026-11-20 => day 10)
    ("ORD-1003", "CUST-003", "2026-11-05", "2026-11-10", "Web", "US", "delivered", "2026-11-05T09:30:00+00:00"),
    # Scenario 4: outside v2.0 10-day boundary (delivered 2026-11-09, request 2026-11-20 => day 11)
    ("ORD-1004", "CUST-008", "2026-11-04", "2026-11-09", "Mobile App", "US", "delivered", "2026-11-04T14:20:00+00:00"),
    # Scenario 5: missing delivery date (NULL)
    ("ORD-1005", "CUST-009", "2026-12-08", None, "Web", "US", "in_transit", "2026-12-08T16:40:00+00:00"),
    # Scenario 6: non-returnable product (Groceries)
    ("ORD-1006", "CUST-001", "2026-12-14", "2026-12-17", "Web", "US", "delivered", "2026-12-14T08:00:00+00:00"),
    # Scenario 7: missing required evidence (no purchase proof / packaging)
    ("ORD-1007", "CUST-012", "2026-12-05", "2026-12-11", "Mobile App", "US", "delivered", "2026-12-05T13:10:00+00:00"),
    # Scenario 8: Policy v1.0 (7-day window) - within window (day 5)
    ("ORD-1008", "CUST-002", "2026-03-10", "2026-03-14", "Web", "US", "delivered", "2026-03-10T10:00:00+00:00"),
    # Policy v1.0 (7-day window) - boundary day 7 (EU Mobile App)
    ("ORD-1009", "CUST-004", "2026-05-01", "2026-05-05", "Mobile App", "EU", "delivered", "2026-05-01T11:30:00+00:00"),
    # Policy v1.0 (7-day window) - outside window day 9
    ("ORD-1010", "CUST-005", "2026-04-12", "2026-04-16", "Mobile App", "EU", "delivered", "2026-04-12T12:00:00+00:00"),
    # Scenario 9: No applicable policy (APAC region)
    ("ORD-1011", "CUST-013", "2026-12-10", "2026-12-14", "Web", "APAC", "delivered", "2026-12-10T07:45:00+00:00"),
    # Scenario 9: No applicable policy (In-Store channel in US)
    ("ORD-1012", "CUST-015", "2026-12-10", "2026-12-10", "In-Store", "US", "delivered", "2026-12-10T15:00:00+00:00"),
    # Scenario 9: No applicable policy (Purchase before 2026-01-01)
    ("ORD-1013", "CUST-003", "2025-12-20", "2025-12-24", "Web", "US", "delivered", "2025-12-20T09:00:00+00:00"),
    # Scenario 2 & multi-item / diverse categories
    ("ORD-1014", "CUST-006", "2026-09-10", "2026-09-15", "Web", "EU", "delivered", "2026-09-10T10:30:00+00:00"),
    ("ORD-1015", "CUST-007", "2026-12-06", "2026-12-10", "Web", "UK", "delivered", "2026-12-06T14:00:00+00:00"),
    ("ORD-1016", "CUST-010", "2026-12-07", "2026-12-11", "Web", "EU", "delivered", "2026-12-07T16:00:00+00:00"),
    ("ORD-1017", "CUST-011", "2026-12-03", "2026-12-06", "Web", "UK", "delivered", "2026-12-03T11:20:00+00:00"),
    ("ORD-1018", "CUST-014", "2026-10-01", "2026-10-05", "Mobile App", "APAC", "delivered", "2026-10-01T08:15:00+00:00"),
    ("ORD-1019", "CUST-016", "2026-12-04", "2026-12-08", "Web", "UK", "delivered", "2026-12-04T13:45:00+00:00"),
    ("ORD-1020", "CUST-001", "2026-08-18", "2026-08-22", "Mobile App", "US", "delivered", "2026-08-18T17:00:00+00:00"),
    ("ORD-1021", "CUST-004", "2026-11-28", "2026-12-03", "Web", "EU", "delivered", "2026-11-28T10:10:00+00:00"),
    ("ORD-1022", "CUST-008", "2026-12-12", None, "Mobile App", "US", "shipped", "2026-12-12T18:05:00+00:00"),
    ("ORD-1023", "CUST-005", "2026-07-15", "2026-07-20", "Web", "EU", "delivered", "2026-07-15T12:00:00+00:00"),
    ("ORD-1024", "CUST-009", "2026-06-29", "2026-07-03", "Web", "US", "delivered", "2026-06-29T19:00:00+00:00"),
    ("ORD-1025", "CUST-012", "2026-12-15", "2026-12-18", "Web", "US", "delivered", "2026-12-15T09:10:00+00:00"),
    ("ORD-1026", "CUST-002", "2026-12-01", "2026-12-05", "Web", "US", "delivered", "2026-12-01T15:30:00+00:00"),
    ("ORD-1027", "CUST-006", "2026-12-09", "2026-12-14", "Web", "EU", "delivered", "2026-12-09T11:40:00+00:00"),
    ("ORD-1028", "CUST-007", "2026-12-14", "2026-12-19", "Web", "UK", "delivered", "2026-12-14T10:00:00+00:00"),
    ("ORD-1029", "CUST-015", "2026-09-20", "2026-09-24", "Web", "US", "delivered", "2026-09-20T14:50:00+00:00"),
    ("ORD-1030", "CUST-010", "2026-12-11", None, "Web", "EU", "processing", "2026-12-11T12:25:00+00:00"),
    ("ORD-1031", "CUST-011", "2026-12-13", "2026-12-17", "Web", "UK", "delivered", "2026-12-13T09:40:00+00:00"),
    ("ORD-1032", "CUST-003", "2026-12-04", "2026-12-07", "Mobile App", "US", "delivered", "2026-12-04T16:15:00+00:00"),
]

ORDER_ITEMS = [
    ("ORD-1001", "PROD-001", 1, 249.99),
    ("ORD-1001", "PROD-013", 1, 49.50),
    ("ORD-1002", "PROD-001", 1, 249.99),
    ("ORD-1003", "PROD-005", 2, 89.00),
    ("ORD-1004", "PROD-006", 1, 175.00),
    ("ORD-1005", "PROD-009", 1, 399.00),
    ("ORD-1006", "PROD-019", 2, 34.00),
    ("ORD-1007", "PROD-002", 1, 429.00),
    ("ORD-1008", "PROD-013", 1, 49.50),
    ("ORD-1009", "PROD-007", 1, 129.00),
    ("ORD-1010", "PROD-010", 1, 189.00),
    ("ORD-1011", "PROD-003", 1, 199.00),
    ("ORD-1012", "PROD-005", 1, 89.00),
    ("ORD-1013", "PROD-014", 1, 55.00),
    ("ORD-1014", "PROD-016", 1, 42.00),
    ("ORD-1015", "PROD-017", 1, 58.00),
    ("ORD-1016", "PROD-004", 1, 39.99),
    ("ORD-1017", "PROD-011", 1, 68.00),
    ("ORD-1018", "PROD-020", 1, 28.00),
    ("ORD-1019", "PROD-008", 1, 95.00),
    ("ORD-1020", "PROD-022", 1, 149.00),
    ("ORD-1021", "PROD-010", 1, 189.00),
    ("ORD-1022", "PROD-003", 1, 199.00),
    ("ORD-1023", "PROD-018", 1, 45.00),
    ("ORD-1024", "PROD-014", 2, 55.00),
    ("ORD-1025", "PROD-021", 1, 32.00),
    ("ORD-1026", "PROD-022", 1, 149.00),
    ("ORD-1027", "PROD-005", 1, 89.00),
    ("ORD-1028", "PROD-015", 1, 120.00),
    ("ORD-1029", "PROD-012", 1, 229.00),
    ("ORD-1030", "PROD-001", 1, 249.99),
    ("ORD-1031", "PROD-016", 1, 42.00),
    ("ORD-1032", "PROD-007", 1, 129.00),
]

SAME_MESSAGE = "Hi, the headphones did not fit comfortably and I would like to return them for a full refund."

RETURN_REQUESTS = [
    ("REQ-2001", "ORD-1001", SAME_MESSAGE, "2026-12-20", "unopened", 1, 1, "pending_review", "2026-12-20T10:00:00+00:00"),
    ("REQ-2002", "ORD-1002", SAME_MESSAGE, "2026-12-20", "unopened", 1, 1, "pending_review", "2026-12-20T10:05:00+00:00"),
    ("REQ-2003", "ORD-1003", "Sweater size runs small, tags attached and unworn.", "2026-11-20", "good", 1, 1, "pending_review", "2026-11-20T09:00:00+00:00"),
    ("REQ-2004", "ORD-1004", "Blazer color differs from photos, would like a refund.", "2026-11-20", "good", 1, 1, "pending_review", "2026-11-20T09:15:00+00:00"),
    ("REQ-2005", "ORD-1005", "Package still hasn't arrived and I want to cancel and return it.", "2026-12-20", "unopened", 1, 1, "pending_review", "2026-12-20T11:00:00+00:00"),
    ("REQ-2006", "ORD-1006", "Ordered the wrong matcha tin flavor, requesting refund.", "2026-12-20", "unopened", 1, 1, "pending_review", "2026-12-20T11:30:00+00:00"),
    ("REQ-2007", "ORD-1007", "Monitor has dead pixels, I lost the receipt and threw away the box.", "2026-12-20", "defective", 0, 0, "pending_review", "2026-12-20T12:00:00+00:00"),
    ("REQ-2008", "ORD-1008", "Bought duplicate copy of the AI book, still shrink-wrapped.", "2026-03-19", "unopened", 1, 1, "pending_review", "2026-03-19T14:00:00+00:00"),
    ("REQ-2009", "ORD-1009", "Jacket sleeves too long, tags intact.", "2026-05-12", "good", 1, 1, "pending_review", "2026-05-12T15:00:00+00:00"),
    ("REQ-2010", "ORD-1010", "Air purifier is louder than expected, want a return.", "2026-04-25", "good", 1, 1, "pending_review", "2026-04-25T16:00:00+00:00"),
    ("REQ-2011", "ORD-1011", "SmartWatch strap broke on first wear, requesting refund.", "2026-12-20", "defective", 1, 1, "pending_review", "2026-12-20T12:30:00+00:00"),
    ("REQ-2012", "ORD-1012", "Bought in-store and changed my mind on the sweater.", "2026-12-15", "good", 1, 1, "pending_review", "2026-12-15T13:00:00+00:00"),
    ("REQ-2013", "ORD-1013", "Book arrived late last year, asking for return.", "2026-01-02", "good", 1, 1, "pending_review", "2026-01-02T10:00:00+00:00"),
    ("REQ-2014", "ORD-1014", "Face cream seal is opened and caused mild irritation.", "2026-09-18", "opened", 1, 1, "pending_review", "2026-09-18T11:00:00+00:00"),
    ("REQ-2015", "ORD-1015", "Serum bottle is completely sealed and unused, ordered twice by mistake.", "2026-12-18", "unopened", 1, 1, "pending_review", "2026-12-18T14:20:00+00:00"),
    ("REQ-2016", "ORD-1016", "Clearance earbuds did not fit my ears.", "2026-12-15", "good", 1, 1, "pending_review", "2026-12-15T15:10:00+00:00"),
    ("REQ-2017", "ORD-1017", "Kettle works fine but does not match kitchen decor. Box discarded.", "2026-12-12", "good", 1, 0, "pending_review", "2026-12-12T10:00:00+00:00"),
    ("REQ-2019", "ORD-1019", "Monogrammed silk scarf has wrong initials, want a return.", "2026-12-12", "good", 1, 1, "pending_review", "2026-12-12T11:00:00+00:00"),
    ("REQ-2020", "ORD-1020", "Keyboard switches feel too heavy, kept original box and receipt.", "2026-08-30", "good", 1, 1, "pending_review", "2026-08-30T16:40:00+00:00"),
    ("REQ-2021", "ORD-1021", "Purchased Nov 28, delivered Dec 3, requesting return on Dec 13 (v2.0 boundary).", "2026-12-13", "good", 1, 1, "pending_review", "2026-12-13T17:00:00+00:00"),
    ("REQ-2024", "ORD-1024", "Purchased Jun 29 under v1.0, delivered Jul 3, requesting return Jul 12 (day 9 > 7).", "2026-07-12", "unopened", 1, 1, "pending_review", "2026-07-12T12:00:00+00:00"),
    ("REQ-2026", "ORD-1026", "Keyboard arrived with damaged packaging and missing keycap.", "2026-12-19", "damaged", 1, 1, "pending_review", "2026-12-19T09:30:00+00:00"),
]


def seed_database(db_path: Path | str | None = None, reset: bool = True) -> dict[str, int]:
    """Initialize database and populate synthetic records cleanly."""
    resolved = init_database(db_path=db_path, reset=reset)
    with db_session(resolved) as conn:
        conn.executemany(
            "INSERT OR IGNORE INTO customers (customer_id, customer_name, email, region) VALUES (?, ?, ?, ?)",
            CUSTOMERS,
        )
        conn.executemany(
            "INSERT OR IGNORE INTO products (product_id, product_name, category, is_returnable) VALUES (?, ?, ?, ?)",
            PRODUCTS,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO policy_versions
                (policy_id, version, effective_from, effective_until, region, purchase_channel, is_active)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            POLICY_VERSIONS,
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO orders
                (order_id, customer_id, purchase_date, delivery_date, purchase_channel, region, order_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            ORDERS,
        )
        conn.executemany(
            """
            INSERT INTO order_items (order_id, product_id, quantity, unit_price)
            SELECT ?, ?, ?, ?
            WHERE NOT EXISTS (
                SELECT 1 FROM order_items WHERE order_id = ? AND product_id = ?
            )
            """,
            [(o, p, q, u, o, p) for (o, p, q, u) in ORDER_ITEMS],
        )
        conn.executemany(
            """
            INSERT OR IGNORE INTO return_requests
                (request_id, order_id, customer_message, request_date, product_condition,
                 purchase_proof_available, packaging_available, request_status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            RETURN_REQUESTS,
        )

    return {
        "customers": len(CUSTOMERS),
        "products": len(PRODUCTS),
        "policy_versions": len(POLICY_VERSIONS),
        "orders": len(ORDERS),
        "order_items": len(ORDER_ITEMS),
        "return_requests": len(RETURN_REQUESTS),
    }
