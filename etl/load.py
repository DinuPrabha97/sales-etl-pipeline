"""
load.py
-------
LOAD stage — writes transformed data into the PostgreSQL warehouse.

Key features:
    1. SCD Type 2 for dim_customer:
       - New customers → INSERT as current record
       - Changed customers (segment/city) → expire old record, INSERT new version
       - Unchanged customers → skip
    2. Upsert for static dimensions (region, product, sales_rep)
    3. Incremental INSERT for fact_sales (UNIQUE constraint prevents duplicates)
    4. Watermark update after successful load
"""

import logging
from datetime import date, datetime
import pandas as pd
from sqlalchemy import text

from db_connection import get_warehouse_engine

logger = logging.getLogger(__name__)


def upsert_dim_region(df: pd.DataFrame, engine):
    if df.empty:
        return
    with engine.begin() as conn:
        for _, row in df.iterrows():
            conn.execute(text("""
                INSERT INTO warehouse.dim_region (region_id, region_name, province)
                VALUES (:region_id, :region_name, :province)
                ON CONFLICT (region_id) DO UPDATE SET
                    region_name = EXCLUDED.region_name,
                    province    = EXCLUDED.province
            """), row.to_dict())
    logger.info("Upserted %s rows into warehouse.dim_region", len(df))


def upsert_dim_product(df: pd.DataFrame, engine):
    if df.empty:
        return
    with engine.begin() as conn:
        for _, row in df.iterrows():
            conn.execute(text("""
                INSERT INTO warehouse.dim_product
                    (product_id, product_name, category, sub_category, unit_cost, unit_price)
                VALUES (:product_id, :product_name, :category, :sub_category, :unit_cost, :unit_price)
                ON CONFLICT (product_id) DO UPDATE SET
                    product_name = EXCLUDED.product_name,
                    category     = EXCLUDED.category,
                    unit_cost    = EXCLUDED.unit_cost,
                    unit_price   = EXCLUDED.unit_price
            """), row.to_dict())
    logger.info("Upserted %s rows into warehouse.dim_product", len(df))


def upsert_dim_sales_rep(df: pd.DataFrame, engine):
    if df.empty:
        return
    with engine.begin() as conn:
        for _, row in df.iterrows():
            conn.execute(text("""
                INSERT INTO warehouse.dim_sales_rep
                    (rep_id, full_name, region_id, hire_date, commission_pct)
                VALUES (:rep_id, :full_name, :region_id, :hire_date, :commission_pct)
                ON CONFLICT (rep_id) DO UPDATE SET
                    full_name      = EXCLUDED.full_name,
                    commission_pct = EXCLUDED.commission_pct
            """), row.to_dict())
    logger.info("Upserted %s rows into warehouse.dim_sales_rep", len(df))


def load_dim_date(df: pd.DataFrame, engine):
    if df.empty:
        return
    with engine.begin() as conn:
        for _, row in df.iterrows():
            conn.execute(text("""
                INSERT INTO warehouse.dim_date
                    (date_key, full_date, year, quarter, month, month_name,
                     day, day_name, week_of_year, is_weekend)
                VALUES (:date_key, :full_date, :year, :quarter, :month, :month_name,
                        :day, :day_name, :week_of_year, :is_weekend)
                ON CONFLICT (date_key) DO NOTHING
            """), row.to_dict())
    logger.info("Loaded %s rows into warehouse.dim_date", len(df))


def apply_scd_type2_customers(df: pd.DataFrame, engine):
    """
    SCD Type 2 logic for dim_customer:
      - For each incoming customer record:
        1. Check if a current record exists in the warehouse
        2. If NO  → INSERT as new current record
        3. If YES → Compare tracked attributes (segment, city)
           a. If SAME    → skip (no change)
           b. If CHANGED → expire old record (valid_to = today, is_current = FALSE)
                           INSERT new record (valid_from = today, is_current = TRUE)

    SCD tracked attributes: segment, city
    """
    if df.empty:
        logger.info("No customer changes to process")
        return

    today = date.today()
    inserted = expired = skipped = 0

    with engine.begin() as conn:
        for _, row in df.iterrows():
            cid = row["customer_id"]

            existing = conn.execute(text("""
                SELECT customer_key, segment, city
                FROM warehouse.dim_customer
                WHERE customer_id = :cid AND is_current = TRUE
            """), {"cid": cid}).fetchone()

            if existing is None:
                # New customer — insert fresh record
                conn.execute(text("""
                    INSERT INTO warehouse.dim_customer
                        (customer_id, full_name, email, segment, city, region_id,
                         valid_from, valid_to, is_current, source_updated_at)
                    VALUES (:customer_id, :full_name, :email, :segment, :city, :region_id,
                            :valid_from, NULL, TRUE, :updated_at)
                """), {
                    "customer_id": cid,
                    "full_name":   row["full_name"],
                    "email":       row["email"],
                    "segment":     row["segment"],
                    "city":        row["city"],
                    "region_id":   row["region_id"],
                    "valid_from":  today,
                    "updated_at":  row.get("updated_at"),
                })
                inserted += 1

            else:
                customer_key, old_segment, old_city = existing
                changed = (old_segment != row["segment"]) or (old_city != row["city"])

                if changed:
                    # Expire old record
                    conn.execute(text("""
                        UPDATE warehouse.dim_customer
                        SET valid_to = :today, is_current = FALSE
                        WHERE customer_key = :key
                    """), {"today": today, "key": customer_key})

                    # Insert new version
                    conn.execute(text("""
                        INSERT INTO warehouse.dim_customer
                            (customer_id, full_name, email, segment, city, region_id,
                             valid_from, valid_to, is_current, source_updated_at)
                        VALUES (:customer_id, :full_name, :email, :segment, :city, :region_id,
                                :valid_from, NULL, TRUE, :updated_at)
                    """), {
                        "customer_id": cid,
                        "full_name":   row["full_name"],
                        "email":       row["email"],
                        "segment":     row["segment"],
                        "city":        row["city"],
                        "region_id":   row["region_id"],
                        "valid_from":  today,
                        "updated_at":  row.get("updated_at"),
                    })
                    expired += 1
                else:
                    skipped += 1

    logger.info("SCD Type 2 customers: %s inserted, %s expired+versioned, %s unchanged",
                inserted, expired, skipped)


def load_fact_sales(fact: pd.DataFrame, engine):
    if fact.empty:
        logger.info("No new fact rows to load")
        return

    # Pull surrogate keys
    customer_keys = pd.read_sql(
        "SELECT customer_key, customer_id FROM warehouse.dim_customer WHERE is_current = TRUE",
        engine
    )
    product_keys = pd.read_sql(
        "SELECT product_key, product_id FROM warehouse.dim_product", engine
    )
    rep_keys = pd.read_sql(
        "SELECT rep_key, rep_id, region_id FROM warehouse.dim_sales_rep", engine
    )
    region_keys = pd.read_sql(
        "SELECT region_key, region_id FROM warehouse.dim_region", engine
    )

    f = fact.merge(customer_keys, on="customer_id", how="left")
    f = f.merge(product_keys,  on="product_id",  how="left")
    f = f.merge(rep_keys,      on="rep_id",       how="left")   # brings in region_id via the rep
    f = f.merge(region_keys,   on="region_id",    how="left")

    fact_final = f[[
        "order_id", "item_id", "customer_key", "product_key", "rep_key", "region_key",
        "order_date_key", "ship_date_key", "ship_mode", "order_status",
        "quantity", "unit_price", "discount_pct", "line_total",
        "gross_revenue", "discount_amount"
    ]].copy()

    fact_final["order_date_key"] = pd.to_numeric(fact_final["order_date_key"], errors="coerce").astype("Int64")
    fact_final["ship_date_key"]  = pd.to_numeric(fact_final["ship_date_key"],  errors="coerce").astype("Int64")

    for col in ["customer_key", "product_key", "rep_key", "region_key"]:
       fact_final[col] = fact_final[col].astype(object).where(fact_final[col].notna(), None)

    inserted = 0
    with engine.begin() as conn:
        for _, row in fact_final.iterrows():
            try:
                conn.execute(text("""
                    INSERT INTO warehouse.fact_sales
                        (order_id, item_id, customer_key, product_key, rep_key, region_key,
                         order_date_key, ship_date_key, ship_mode, order_status,
                         quantity, unit_price, discount_pct, line_total,
                         gross_revenue, discount_amount)
                    VALUES (:order_id, :item_id, :customer_key, :product_key, :rep_key, :region_key,
                            :order_date_key, :ship_date_key, :ship_mode, :order_status,
                            :quantity, :unit_price, :discount_pct, :line_total,
                            :gross_revenue, :discount_amount)
                    ON CONFLICT (order_id, item_id) DO NOTHING
                """), row.to_dict())
                inserted += 1
            except Exception as e:
                logger.warning("Skipped row order_id=%s item_id=%s: %s",
                               row.get("order_id"), row.get("item_id"), e)

    logger.info("Loaded %s rows into warehouse.fact_sales", inserted)


def update_watermarks(engine):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")
    with engine.begin() as conn:
        conn.execute(text("""
            INSERT INTO warehouse.etl_watermark (table_name, last_loaded)
            VALUES ('orders', :now), ('customers', :now)
            ON CONFLICT (table_name) DO UPDATE SET last_loaded = EXCLUDED.last_loaded
        """), {"now": now})
    logger.info("Watermarks updated to %s", now)


def load(transformed: dict):
    engine = get_warehouse_engine()

    upsert_dim_region(transformed["dim_region"], engine)
    upsert_dim_product(transformed["dim_product"], engine)
    upsert_dim_sales_rep(transformed["dim_sales_rep"], engine)
    load_dim_date(transformed["dim_date"], engine)
    apply_scd_type2_customers(transformed["dim_customer"], engine)
    load_fact_sales(transformed["fact_sales"], engine)
    update_watermarks(engine)
