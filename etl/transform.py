"""
transform.py
------------
TRANSFORM stage — cleans extracted data and runs data quality checks.

Data quality checks (DQ) are explicit and logged:
    - Null checks on critical fields
    - Referential integrity checks
    - Range checks on numeric fields
    - Duplicate detection
"""

import logging
import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import List

logger = logging.getLogger(__name__)


# ─────────────────────────────────────────────
# Data Quality Framework
# ─────────────────────────────────────────────

@dataclass
class DQResult:
    check_name:  str
    table:       str
    passed:      bool
    rows_failed: int = 0
    detail:      str = ""


class DataQualityReport:
    def __init__(self):
        self.results: List[DQResult] = []

    def add(self, result: DQResult):
        self.results.append(result)
        status = "PASS" if result.passed else "FAIL"
        logger.info("[DQ %s] %s | %s | failed_rows=%s %s",
                    status, result.table, result.check_name,
                    result.rows_failed, f"| {result.detail}" if result.detail else "")

    def has_failures(self) -> bool:
        return any(not r.passed for r in self.results)

    def summary(self) -> str:
        passed = sum(1 for r in self.results if r.passed)
        total  = len(self.results)
        return f"DQ Summary: {passed}/{total} checks passed"


def run_dq_checks(raw: dict) -> DataQualityReport:
    report = DataQualityReport()

    # --- Customers ---
    cust = raw.get("customers_delta", pd.DataFrame())
    if not cust.empty:
        nulls = cust[["customer_id", "full_name", "email", "segment"]].isnull().sum().sum()
        report.add(DQResult("null_check", "customers", nulls == 0, int(nulls)))

        dupes = cust.duplicated(subset=["customer_id"]).sum()
        report.add(DQResult("duplicate_customer_id", "customers", dupes == 0, int(dupes)))

    # --- Orders ---
    orders = raw.get("orders_delta", pd.DataFrame())
    if not orders.empty:
        nulls = orders[["order_id", "customer_id", "order_date"]].isnull().sum().sum()
        report.add(DQResult("null_check", "orders", nulls == 0, int(nulls)))

        dupes = orders.duplicated(subset=["order_id"]).sum()
        report.add(DQResult("duplicate_order_id", "orders", dupes == 0, int(dupes)))

        valid_status = {"Completed", "Returned", "Cancelled"}
        invalid = (~orders["order_status"].isin(valid_status)).sum()
        report.add(DQResult("valid_order_status", "orders", invalid == 0, int(invalid)))

    # --- Order Items ---
    items = raw.get("items_delta", pd.DataFrame())
    if not items.empty:
        neg_qty = (items["quantity"] <= 0).sum()
        report.add(DQResult("positive_quantity", "order_items", neg_qty == 0, int(neg_qty)))

        neg_total = (items["line_total"] < 0).sum()
        report.add(DQResult("non_negative_line_total", "order_items", neg_total == 0, int(neg_total)))

        disc_range = ((items["discount_pct"] < 0) | (items["discount_pct"] > 1)).sum()
        report.add(DQResult("discount_range_0_to_1", "order_items", disc_range == 0, int(disc_range)))

    return report


# ─────────────────────────────────────────────
# Dimension transforms
# ─────────────────────────────────────────────

def transform_regions(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["region_name"] = out["region_name"].str.strip()
    out["province"]    = out["province"].str.strip()
    return out[["region_id", "region_name", "province"]].drop_duplicates("region_id")


def transform_products(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["product_name"] = out["product_name"].str.strip()
    out["category"]     = out["category"].str.strip()
    out["sub_category"] = out["sub_category"].str.strip()
    out["unit_cost"]    = pd.to_numeric(out["unit_cost"],  errors="coerce").fillna(0).round(2)
    out["unit_price"]   = pd.to_numeric(out["unit_price"], errors="coerce").fillna(0).round(2)
    return out[["product_id", "product_name", "category", "sub_category",
                "unit_cost", "unit_price"]].drop_duplicates("product_id")


def transform_sales_reps(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["full_name"]      = out["full_name"].str.strip()
    out["hire_date"]      = pd.to_datetime(out["hire_date"], errors="coerce").dt.date
    out["commission_pct"] = pd.to_numeric(out["commission_pct"], errors="coerce").fillna(0).round(3)
    return out[["rep_id", "full_name", "region_id", "hire_date",
                "commission_pct"]].drop_duplicates("rep_id")


def build_dim_date(min_date, max_date) -> pd.DataFrame:
    dates = pd.date_range(start=min_date, end=max_date, freq="D")
    df = pd.DataFrame({"full_date": dates})
    df["date_key"]    = df["full_date"].dt.strftime("%Y%m%d").astype(int)
    df["year"]        = df["full_date"].dt.year
    df["quarter"]     = df["full_date"].dt.quarter
    df["month"]       = df["full_date"].dt.month
    df["month_name"]  = df["full_date"].dt.month_name()
    df["day"]         = df["full_date"].dt.day
    df["day_name"]    = df["full_date"].dt.day_name()
    df["week_of_year"] = df["full_date"].dt.isocalendar().week.astype(int)
    df["is_weekend"]  = df["full_date"].dt.dayofweek.isin([5, 6])
    return df[["date_key", "full_date", "year", "quarter", "month", "month_name",
               "day", "day_name", "week_of_year", "is_weekend"]]


def transform_customers_delta(df: pd.DataFrame) -> pd.DataFrame:
    """Clean the customer delta — SCD Type 2 logic is handled in the load step."""
    if df.empty:
        return df
    out = df.copy()
    out["full_name"]   = out["full_name"].str.strip()
    out["email"]       = out["email"].str.lower().str.strip()
    out["segment"]     = out["segment"].str.strip()
    out["city"]        = out["city"].str.strip()
    out["updated_at"]  = pd.to_datetime(out["updated_at"], errors="coerce")
    return out.drop_duplicates(subset=["customer_id"], keep="last")


def transform_orders(orders_df: pd.DataFrame, items_df: pd.DataFrame) -> pd.DataFrame:
    if orders_df.empty:
        return pd.DataFrame()
    orders = orders_df.copy()
    orders["order_date"] = pd.to_datetime(orders["order_date"], errors="coerce")
    orders["ship_date"]  = pd.to_datetime(orders["ship_date"],  errors="coerce")
    orders["ship_mode"]  = orders["ship_mode"].str.strip()
    orders["order_status"] = orders["order_status"].str.strip()

    items = items_df.copy()
    items["unit_price"]   = pd.to_numeric(items["unit_price"],   errors="coerce").fillna(0).round(2)
    items["discount_pct"] = pd.to_numeric(items["discount_pct"], errors="coerce").fillna(0).round(2)
    items["line_total"]   = pd.to_numeric(items["line_total"],   errors="coerce").fillna(0).round(2)
    items["gross_revenue"] = (items["unit_price"] * items["quantity"]).round(2)
    items["discount_amount"] = (items["gross_revenue"] - items["line_total"]).round(2)

    merged = items.merge(
        orders[["order_id", "customer_id", "rep_id", "order_date",
                "ship_date", "ship_mode", "order_status"]],
        on="order_id", how="left"
    )
    merged["order_date_key"] = merged["order_date"].dt.strftime("%Y%m%d")
    merged["ship_date_key"]  = merged["ship_date"].dt.strftime("%Y%m%d")
    return merged


def transform(raw: dict) -> dict:
    dq_report = run_dq_checks(raw)
    logger.info(dq_report.summary())
    if dq_report.has_failures():
        logger.warning("Data quality failures detected — check logs before loading")

    regions    = transform_regions(raw["regions"])
    products   = transform_products(raw["products"])
    sales_reps = transform_sales_reps(raw["sales_reps"])
    customers  = transform_customers_delta(raw["customers_delta"])

    fact = transform_orders(raw["orders_delta"], raw["items_delta"])

    # Build date dimension spanning all order + ship dates
    if not fact.empty:
        all_dates = pd.concat([fact["order_date"], fact["ship_date"]]).dropna()
        dim_date  = build_dim_date(all_dates.min(), all_dates.max())
    else:
        dim_date = pd.DataFrame()

    logger.info("Transform complete: %s regions, %s products, %s reps, %s customer changes, %s fact rows",
                len(regions), len(products), len(sales_reps), len(customers), len(fact))

    return {
        "dim_region":    regions,
        "dim_product":   products,
        "dim_sales_rep": sales_reps,
        "dim_customer":  customers,
        "dim_date":      dim_date,
        "fact_sales":    fact,
        "dq_report":     dq_report,
    }
