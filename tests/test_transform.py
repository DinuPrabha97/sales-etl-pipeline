"""
test_transform.py
------------------
Unit tests for transform.py and data quality checks.
Run: pytest tests/ -v
"""

import sys
from pathlib import Path
import pandas as pd
import pytest

sys.path.append(str(Path(__file__).resolve().parent.parent / "etl"))

from transform import (
    transform_regions,
    transform_products,
    transform_sales_reps,
    transform_customers_delta,
    build_dim_date,
    run_dq_checks,
)


def test_transform_regions_strips_whitespace():
    df = pd.DataFrame({
        "region_id": ["R01"],
        "region_name": [" North "],
        "province": [" Northern Province "],
    })
    out = transform_regions(df)
    assert out.loc[0, "region_name"] == "North"
    assert out.loc[0, "province"] == "Northern Province"


def test_transform_products_numeric_coercion():
    df = pd.DataFrame({
        "product_id": ["P1"],
        "product_name": ["Widget"],
        "category": ["Electronics"],
        "sub_category": ["Gadgets"],
        "unit_cost": ["abc"],
        "unit_price": ["99.99"],
    })
    out = transform_products(df)
    assert out.loc[0, "unit_cost"] == 0.0
    assert out.loc[0, "unit_price"] == 99.99


def test_transform_customers_deduplicates():
    df = pd.DataFrame({
        "customer_id": ["C1", "C1", "C2"],
        "full_name": ["Alice", "Alice", "Bob"],
        "email": ["a@a.com", "a@a.com", "b@b.com"],
        "segment": ["Consumer", "Consumer", "Corporate"],
        "city": ["Colombo", "Colombo", "Kandy"],
        "region_id": ["R01", "R01", "R02"],
        "created_at": ["2024-01-01", "2024-01-01", "2024-01-02"],
        "updated_at": ["2024-01-01", "2024-01-01", "2024-01-02"],
    })
    out = transform_customers_delta(df)
    assert len(out) == 2


def test_transform_customers_lowercases_email():
    df = pd.DataFrame({
        "customer_id": ["C1"],
        "full_name": ["Alice"],
        "email": ["ALICE@EXAMPLE.COM"],
        "segment": ["Consumer"],
        "city": ["Colombo"],
        "region_id": ["R01"],
        "created_at": ["2024-01-01"],
        "updated_at": ["2024-01-01"],
    })
    out = transform_customers_delta(df)
    assert out.loc[0, "email"] == "alice@example.com"


def test_build_dim_date_range():
    out = build_dim_date("2024-01-01", "2024-01-07")
    assert len(out) == 7
    assert out["date_key"].iloc[0] == 20240101
    assert out["is_weekend"].iloc[5] == True  # 2024-01-06 is Saturday


def test_dq_check_detects_duplicate_orders():
    raw = {
        "customers_delta": pd.DataFrame(),
        "orders_delta": pd.DataFrame({
            "order_id": ["O1", "O1"],
            "customer_id": ["C1", "C1"],
            "order_date": ["2024-01-01", "2024-01-01"],
            "order_status": ["Completed", "Completed"],
        }),
        "items_delta": pd.DataFrame(),
    }
    report = run_dq_checks(raw)
    dupe_check = next(r for r in report.results if r.check_name == "duplicate_order_id")
    assert not dupe_check.passed
    assert dupe_check.rows_failed == 1


def test_dq_check_passes_clean_data():
    raw = {
        "customers_delta": pd.DataFrame({
            "customer_id": ["C1"],
            "full_name": ["Alice"],
            "email": ["a@a.com"],
            "segment": ["Consumer"],
        }),
        "orders_delta": pd.DataFrame({
            "order_id": ["O1"],
            "customer_id": ["C1"],
            "order_date": ["2024-01-01"],
            "order_status": ["Completed"],
        }),
        "items_delta": pd.DataFrame({
            "quantity": [5],
            "line_total": [100.0],
            "discount_pct": [0.1],
        }),
    }
    report = run_dq_checks(raw)
    assert not report.has_failures()
