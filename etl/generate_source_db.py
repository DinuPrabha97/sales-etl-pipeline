"""
generate_source_db.py
----------------------
Creates a realistic SQLite OLTP source database simulating a sales system.
This represents the "source system" that the ETL pipeline reads from.

Tables:
    customers   - customer master data (will be used for SCD Type 2)
    products    - product catalog
    regions     - sales regions
    sales_reps  - sales representatives
    orders      - order headers
    order_items - order line items

Run:
    python etl/generate_source_db.py
"""

import sqlite3
import random
from datetime import datetime, timedelta
from pathlib import Path
from faker import Faker

fake = Faker()
random.seed(42)
Faker.seed(42)

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "source_db" / "sales_source.db"
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

CATEGORIES = ["Electronics", "Clothing", "Food & Beverage", "Home & Garden", "Sports", "Books"]
REGIONS = [
    ("R01", "North", "Northern Province"),
    ("R02", "South", "Southern Province"),
    ("R03", "East",  "Eastern Province"),
    ("R04", "West",  "Western Province"),
    ("R05", "Central", "Central Province"),
]
SEGMENTS = ["Consumer", "Corporate", "Home Office"]
SHIP_MODES = ["Standard", "Express", "Same Day", "First Class"]
ORDER_STATUS = ["Completed", "Completed", "Completed", "Returned", "Cancelled"]


def create_schema(conn):
    conn.executescript("""
        DROP TABLE IF EXISTS order_items;
        DROP TABLE IF EXISTS orders;
        DROP TABLE IF EXISTS customers;
        DROP TABLE IF EXISTS products;
        DROP TABLE IF EXISTS sales_reps;
        DROP TABLE IF EXISTS regions;
        DROP TABLE IF EXISTS etl_watermark;

        CREATE TABLE regions (
            region_id     TEXT PRIMARY KEY,
            region_name   TEXT NOT NULL,
            province      TEXT NOT NULL
        );

        CREATE TABLE sales_reps (
            rep_id        TEXT PRIMARY KEY,
            full_name     TEXT NOT NULL,
            region_id     TEXT REFERENCES regions(region_id),
            hire_date     TEXT NOT NULL,
            commission_pct REAL NOT NULL
        );

        CREATE TABLE customers (
            customer_id   TEXT PRIMARY KEY,
            full_name     TEXT NOT NULL,
            email         TEXT NOT NULL,
            segment       TEXT NOT NULL,
            city          TEXT NOT NULL,
            region_id     TEXT REFERENCES regions(region_id),
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );

        CREATE TABLE products (
            product_id    TEXT PRIMARY KEY,
            product_name  TEXT NOT NULL,
            category      TEXT NOT NULL,
            sub_category  TEXT NOT NULL,
            unit_cost     REAL NOT NULL,
            unit_price    REAL NOT NULL,
            created_at    TEXT NOT NULL,
            updated_at    TEXT NOT NULL
        );

        CREATE TABLE orders (
            order_id      TEXT PRIMARY KEY,
            customer_id   TEXT REFERENCES customers(customer_id),
            rep_id        TEXT REFERENCES sales_reps(rep_id),
            order_date    TEXT NOT NULL,
            ship_date     TEXT NOT NULL,
            ship_mode     TEXT NOT NULL,
            order_status  TEXT NOT NULL,
            created_at    TEXT NOT NULL
        );

        CREATE TABLE order_items (
            item_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id      TEXT REFERENCES orders(order_id),
            product_id    TEXT REFERENCES products(product_id),
            quantity      INTEGER NOT NULL,
            unit_price    REAL NOT NULL,
            discount_pct  REAL NOT NULL,
            line_total    REAL NOT NULL,
            created_at    TEXT NOT NULL
        );

        CREATE TABLE etl_watermark (
            table_name    TEXT PRIMARY KEY,
            last_loaded   TEXT NOT NULL
        );
    """)


def insert_regions(conn):
    conn.executemany(
        "INSERT INTO regions VALUES (?,?,?)", REGIONS
    )
    return [r[0] for r in REGIONS]


def insert_sales_reps(conn, region_ids, n=20):
    reps = []
    for i in range(1, n+1):
        rep_id = f"REP{i:03d}"
        hire = fake.date_between(start_date="-5y", end_date="-6m")
        reps.append((
            rep_id, f"{fake.name()}",
            random.choice(region_ids),
            str(hire), round(random.uniform(0.03, 0.12), 3)
        ))
    conn.executemany("INSERT INTO sales_reps VALUES (?,?,?,?,?)", reps)
    return [r[0] for r in reps]


def insert_customers(conn, region_ids, n=500):
    customers = []
    now = datetime(2025, 1, 1)
    for i in range(1, n+1):
        created = now - timedelta(days=random.randint(30, 730))
        customers.append((
            f"CUST{i:04d}", fake.name(), fake.email(),
            random.choice(SEGMENTS), fake.city(),
            random.choice(region_ids),
            str(created), str(created)
        ))
    conn.executemany("INSERT INTO customers VALUES (?,?,?,?,?,?,?,?)", customers)
    return [c[0] for c in customers]


def insert_products(conn, n=100):
    products = []
    now = datetime(2025, 1, 1)
    for i in range(1, n+1):
        cat = random.choice(CATEGORIES)
        cost = round(random.uniform(5, 500), 2)
        price = round(cost * random.uniform(1.2, 2.5), 2)
        created = now - timedelta(days=random.randint(60, 900))
        products.append((
            f"PROD{i:04d}", fake.catch_phrase()[:60], cat,
            f"{cat} - Type {random.randint(1,5)}",
            cost, price, str(created), str(created)
        ))
    conn.executemany("INSERT INTO products VALUES (?,?,?,?,?,?,?,?)", products)
    return [p[0] for p in products]


def insert_orders(conn, customer_ids, rep_ids, product_ids, n=2000):
    orders = []
    items = []
    start = datetime(2024, 1, 1)
    end   = datetime(2025, 12, 31)
    for i in range(1, n+1):
        order_date = start + timedelta(days=random.randint(0, (end-start).days))
        ship_date  = order_date + timedelta(days=random.randint(1, 7))
        order_id   = f"ORD{i:05d}"
        created    = str(order_date)
        orders.append((
            order_id,
            random.choice(customer_ids),
            random.choice(rep_ids),
            str(order_date.date()),
            str(ship_date.date()),
            random.choice(SHIP_MODES),
            random.choice(ORDER_STATUS),
            created
        ))
        # 1-5 line items per order
        for _ in range(random.randint(1, 5)):
            qty      = random.randint(1, 20)
            price    = round(random.uniform(10, 600), 2)
            disc     = round(random.choice([0, 0, 0, 0.05, 0.1, 0.15, 0.2]), 2)
            total    = round(qty * price * (1 - disc), 2)
            items.append((
                order_id, random.choice(product_ids),
                qty, price, disc, total, created
            ))
    conn.executemany(
        "INSERT INTO orders VALUES (?,?,?,?,?,?,?,?)", orders
    )
    conn.executemany(
        "INSERT INTO order_items(order_id,product_id,quantity,unit_price,discount_pct,line_total,created_at) VALUES (?,?,?,?,?,?,?)",
        items
    )
    # Seed watermark to a date before all data so first run loads everything
    conn.execute(
        "INSERT INTO etl_watermark VALUES ('orders', '2023-12-31 00:00:00')"
    )
    conn.execute(
        "INSERT INTO etl_watermark VALUES ('customers', '2023-12-31 00:00:00')"
    )


if __name__ == "__main__":
    if DB_PATH.exists():
        DB_PATH.unlink()
    conn = sqlite3.connect(DB_PATH)
    create_schema(conn)
    region_ids  = insert_regions(conn)
    rep_ids     = insert_sales_reps(conn, region_ids)
    customer_ids = insert_customers(conn, region_ids)
    product_ids  = insert_products(conn)
    insert_orders(conn, customer_ids, rep_ids, product_ids)
    conn.commit()
    conn.close()
    print(f"Source database created: {DB_PATH}")
    print("  5 regions, 20 sales reps, 500 customers, 100 products, 2000 orders")
