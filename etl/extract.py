"""
extract.py
----------
EXTRACT stage — incremental extraction from the SQLite source database.

Uses the watermark timestamps stored in warehouse.etl_watermark to extract
only rows that are NEW or CHANGED since the last successful pipeline run.
This avoids re-processing the entire dataset on every run.

First run:  watermark = 2023-12-31 → extracts everything
Subsequent: watermark = last run timestamp → extracts only new/changed rows
"""

import logging
import pandas as pd
from sqlalchemy import text

from db_connection import get_source_conn, get_warehouse_engine

logger = logging.getLogger(__name__)


def _get_watermark(table_name: str) -> str:
    """Read the last loaded timestamp for a table from the warehouse control table."""
    engine = get_warehouse_engine()
    with engine.connect() as conn:
        result = conn.execute(
            text("SELECT last_loaded FROM warehouse.etl_watermark WHERE table_name = :t"),
            {"t": table_name}
        ).fetchone()
    return str(result[0]) if result else "2000-01-01 00:00:00"


def extract_static_dimensions() -> dict:
    """
    Extract static/rarely-changing dimensions (regions, products, sales_reps).
    These are always fully extracted since they don't change often.
    """
    conn = get_source_conn()
    regions    = pd.read_sql("SELECT * FROM regions",    conn)
    products   = pd.read_sql("SELECT * FROM products",   conn)
    sales_reps = pd.read_sql("SELECT * FROM sales_reps", conn)
    conn.close()

    logger.info("Extracted static dims: %s regions, %s products, %s sales_reps",
                len(regions), len(products), len(sales_reps))
    return {"regions": regions, "products": products, "sales_reps": sales_reps}


def extract_incremental() -> dict:
    """
    Extract only new/changed customers and orders since the last watermark.
    """
    orders_wm    = _get_watermark("orders")
    customers_wm = _get_watermark("customers")

    conn = get_source_conn()

    customers_delta = pd.read_sql(
        "SELECT * FROM customers WHERE updated_at > ?",
        conn, params=(customers_wm,)
    )

    orders_delta = pd.read_sql(
        "SELECT * FROM orders WHERE created_at > ?",
        conn, params=(orders_wm,)
    )

    if len(orders_delta) > 0:
        order_ids = orders_delta["order_id"].tolist()
        placeholders = ",".join("?" * len(order_ids))
        items_delta = pd.read_sql(
            f"SELECT * FROM order_items WHERE order_id IN ({placeholders})",
            conn, params=order_ids
        )
    else:
        items_delta = pd.DataFrame()

    conn.close()

    logger.info("Incremental extract: %s new/changed customers, %s new orders, %s new items",
                len(customers_delta), len(orders_delta), len(items_delta))
    return {
        "customers_delta": customers_delta,
        "orders_delta":    orders_delta,
        "items_delta":     items_delta,
    }


def extract() -> dict:
    """Run full extraction — static dims + incremental transactional data."""
    static      = extract_static_dimensions()
    incremental = extract_incremental()
    return {**static, **incremental}
