"""Create the schema and load deterministic synthetic e-commerce data into PostgreSQL.

Dates cover the 24 months up to today, so questions like "last month" always have data.

    python db/seed.py --database-url postgresql://user:pass@localhost:5432/insightql
"""
from __future__ import annotations

import argparse
import os
import random
from datetime import date, timedelta
from pathlib import Path

import psycopg
from psycopg import sql

CITIES = [
    ("Bengaluru", "Karnataka"), ("Mysuru", "Karnataka"), ("Mumbai", "Maharashtra"), ("Pune", "Maharashtra"),
    ("Delhi", "Delhi"), ("Chennai", "Tamil Nadu"), ("Coimbatore", "Tamil Nadu"), ("Hyderabad", "Telangana"),
    ("Kolkata", "West Bengal"), ("Ahmedabad", "Gujarat"), ("Jaipur", "Rajasthan"), ("Lucknow", "Uttar Pradesh"),
]
SEGMENTS = [("Consumer", 0.65), ("Corporate", 0.2), ("Small Business", 0.15)]
CATALOG = {
    "Electronics": {"Phones": (8000, 60000), "Laptops": (35000, 120000), "Accessories": (300, 4000)},
    "Home": {"Kitchen": (400, 9000), "Furniture": (3000, 40000), "Decor": (250, 5000)},
    "Fashion": {"Men": (500, 5000), "Women": (500, 6000), "Footwear": (900, 8000)},
    "Books": {"Fiction": (199, 899), "Technology": (399, 2499)},
}
STATUS = [("delivered", 0.82), ("shipped", 0.06), ("cancelled", 0.06), ("returned", 0.06)]
CHANNELS = [("web", 0.4), ("mobile", 0.45), ("marketplace", 0.15)]
RETURN_REASONS = ["Damaged", "Wrong item", "Size issue", "Not as described", "Changed mind"]
FIRST = ["Aarav", "Diya", "Rohan", "Ananya", "Vikram", "Isha", "Kabir", "Meera", "Arjun", "Sneha", "Rahul", "Priya"]
LAST = ["Sharma", "Iyer", "Reddy", "Nair", "Gupta", "Patel", "Singh", "Rao", "Das", "Khan", "Joshi", "Menon"]


def weighted(rng: random.Random, pairs):
    return rng.choices([p[0] for p in pairs], weights=[p[1] for p in pairs])[0]


def generate(n_customers: int, n_orders: int, seed: int = 42, today: date | None = None):
    rng = random.Random(seed)
    today = today or date.today()
    start = today - timedelta(days=730)

    customers = []
    for cid in range(1, n_customers + 1):
        city, state = rng.choice(CITIES)
        signup = start + timedelta(days=rng.randint(0, 700))
        customers.append((cid, f"{rng.choice(FIRST)} {rng.choice(LAST)}", city, state,
                          weighted(rng, SEGMENTS), signup))

    products = []
    pid = 1
    for category, subs in CATALOG.items():
        for sub, (lo, hi) in subs.items():
            for j in range(1, 6):
                price = round(rng.uniform(lo, hi), -1)
                cost = round(price * rng.uniform(0.55, 0.8), 2)
                products.append((pid, f"{sub} Item {j}", category, sub, price, cost))
                pid += 1

    orders, items, returns = [], [], []
    item_id = 1
    for oid in range(1, n_orders + 1):
        cust = rng.choice(customers)
        # skewed towards recent dates -> a mild growth trend in the data
        day = start + timedelta(days=int(730 * (rng.random() ** 0.85)))
        if day < cust[5]:
            day = cust[5]
        if day > today:
            day = today
        status = weighted(rng, STATUS)
        orders.append((oid, cust[0], day, status, weighted(rng, CHANNELS)))
        order_total = 0.0
        for _ in range(rng.choices([1, 2, 3, 4], weights=[55, 25, 12, 8])[0]):
            prod = rng.choice(products)
            qty = rng.choices([1, 2, 3], weights=[80, 15, 5])[0]
            discount = rng.choice([0, 0, 0, 0.05, 0.1, 0.15, 0.2])
            items.append((item_id, oid, prod[0], qty, prod[4], discount))
            order_total += qty * prod[4] * (1 - discount)
            item_id += 1
        if status == "returned":
            returns.append((len(returns) + 1, oid, min(day + timedelta(days=rng.randint(2, 20)), today),
                            rng.choice(RETURN_REASONS), round(order_total, 2)))
    return customers, products, orders, items, returns


def load(database_url: str, n_customers: int, n_orders: int) -> None:
    schema = (Path(__file__).parent / "schema.sql").read_text()
    customers, products, orders, items, returns = generate(n_customers, n_orders)
    with psycopg.connect(database_url, autocommit=False) as conn, conn.cursor() as cur:
        cur.execute(schema)
        for table, cols, rows in [
            ("customers", "customer_id, name, city, state, segment, signup_date", customers),
            ("products", "product_id, name, category, sub_category, unit_price, unit_cost", products),
            ("orders", "order_id, customer_id, order_date, status, channel", orders),
            ("order_items", "order_item_id, order_id, product_id, quantity, unit_price, discount", items),
            ("returns", "return_id, order_id, return_date, reason, refund_amount", returns),
        ]:
            with cur.copy(f"COPY {table} ({cols}) FROM STDIN") as copy:
                for row in rows:
                    copy.write_row(row)
            print(f"{table:12s} {len(rows):>7,d} rows")
        reader_pw = os.environ.get("READER_PASSWORD")
        if reader_pw:
            cur.execute(sql.SQL("ALTER ROLE insightql_reader PASSWORD {}").format(sql.Literal(reader_pw)))
        conn.commit()


DUCKDB_TABLES = {
    "customers": ("customer_id INTEGER PRIMARY KEY, name VARCHAR, city VARCHAR, state VARCHAR, "
                  "segment VARCHAR, signup_date DATE"),
    "products": ("product_id INTEGER PRIMARY KEY, name VARCHAR, category VARCHAR, sub_category VARCHAR, "
                 "unit_price DECIMAL(10,2), unit_cost DECIMAL(10,2)"),
    "orders": "order_id INTEGER PRIMARY KEY, customer_id INTEGER, order_date DATE, status VARCHAR, channel VARCHAR",
    "order_items": ("order_item_id INTEGER PRIMARY KEY, order_id INTEGER, product_id INTEGER, quantity INTEGER, "
                    "unit_price DECIMAL(10,2), discount DECIMAL(4,2)"),
    "returns": ("return_id INTEGER PRIMARY KEY, order_id INTEGER, return_date DATE, reason VARCHAR, "
                "refund_amount DECIMAL(12,2)"),
}


def load_duckdb(path: str, n_customers: int = 2000, n_orders: int = 20000) -> None:
    """Build the same dataset in a DuckDB file (free demo: no database server needed)."""
    import duckdb

    data = dict(zip(DUCKDB_TABLES, generate(n_customers, n_orders), strict=True))
    Path(path).unlink(missing_ok=True)
    con = duckdb.connect(path)
    import pandas as pd

    for table, ddl in DUCKDB_TABLES.items():
        con.execute(f"CREATE TABLE {table} ({ddl})")
        cols = [c.split()[0] for c in ddl.split(", ")]
        frame = pd.DataFrame(data[table], columns=cols)  # bulk insert via a DataFrame scan
        con.register("frame", frame)
        con.execute(f"INSERT INTO {table} SELECT * FROM frame")
        con.unregister("frame")
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--database-url", default=os.environ.get("ADMIN_DATABASE_URL"))
    ap.add_argument("--customers", type=int, default=2000)
    ap.add_argument("--orders", type=int, default=20000)
    ap.add_argument("--duckdb", help="write a DuckDB file at this path instead of PostgreSQL")
    args = ap.parse_args()
    if args.duckdb:
        load_duckdb(args.duckdb, args.customers, args.orders)
        raise SystemExit(0)
    if not args.database_url:
        raise SystemExit("Pass --database-url or set ADMIN_DATABASE_URL")
    load(args.database_url, args.customers, args.orders)
