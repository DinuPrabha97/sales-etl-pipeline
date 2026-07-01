# Sales ETL Pipeline

> An incremental ETL pipeline demonstrating production-grade Data Engineering patterns — watermark-based extraction, SCD Type 2 dimensional modelling, an explicit data quality framework, and idempotent fact loading into a PostgreSQL star schema warehouse.

![Dashboard Overview](docs/dashboard_overview.png)

---

## Table of Contents

- [Overview](#overview)
- [Architecture](#architecture)
- [Data Model](#data-model-star-schema)
- [Key Features](#key-features)
- [Project Structure](#project-structure)
- [Tech Stack](#tech-stack)
- [Setup & Usage](#setup--usage)
- [Data Quality Checks](#data-quality-checks)
- [SCD Type 2 — Customer History](#scd-type-2--customer-history)
- [Incremental Loading](#incremental-loading)
- [Sample Analytics Queries](#sample-analytics-queries)
- [Dashboard Screenshots](#dashboard-screenshots)

---

## Overview

Most ETL tutorials demonstrate a simple full-load pattern — truncate, reload, repeat. This project goes further by implementing patterns you'd actually encounter in a professional data engineering role:

| Pattern | What it solves |
|---|---|
| **Incremental extraction** | Only new/changed rows are pulled each run — not the entire table |
| **SCD Type 2** | Customer history is preserved across attribute changes |
| **Data quality framework** | 8 explicit validation rules with structured logging |
| **Idempotent fact loading** | Re-running the pipeline never creates duplicate fact rows |
| **Star schema warehouse** | Analytical queries run against a properly modelled PostgreSQL DW |

---

## Architecture

```mermaid
flowchart LR
    A[(SQLite Source DB\nOrders / Customers\nProducts / Regions)] -->|extract.py\nWatermark-based\nincremental pull| B[Pandas\nTransform Layer]
    B -->|DQ Checks\n8 validation rules| C{DQ Report}
    C -->|Pass| D[(PostgreSQL\nWarehouse)]
    C -->|Fail| E[Warning Log\nPipeline continues]
    D --> F[Reporting Views\nvw_sales_summary\nvw_monthly_revenue]
    G[warehouse.etl_watermark] -->|last loaded ts| A
    D -->|update after load| G
```

---

## Data Model (Star Schema)

```mermaid
erDiagram
    DIM_CUSTOMER ||--o{ FACT_SALES : places
    DIM_PRODUCT  ||--o{ FACT_SALES : includes
    DIM_SALES_REP||--o{ FACT_SALES : handles
    DIM_REGION   ||--o{ FACT_SALES : located_in
    DIM_DATE     ||--o{ FACT_SALES : "order date"

    DIM_CUSTOMER {
        int customer_key PK
        string customer_id
        string full_name
        string segment
        string city
        date valid_from
        date valid_to
        bool is_current
    }
    DIM_PRODUCT {
        int product_key PK
        string product_id
        string product_name
        string category
        numeric unit_cost
        numeric unit_price
    }
    FACT_SALES {
        int sale_key PK
        string order_id
        int item_id
        int customer_key FK
        int product_key FK
        int rep_key FK
        int region_key FK
        int order_date_key FK
        numeric quantity
        numeric line_total
        numeric gross_revenue
        numeric discount_amount
    }
```

---

## Key Features

### Incremental Extraction via Watermarks

The `warehouse.etl_watermark` table stores the last successful load timestamp per entity. Each pipeline run only processes rows created after that timestamp — keeping runs fast and predictable regardless of source table size.

```
1. Read watermark:  orders last_loaded = '2024-06-01 12:00:00'
2. Query source:    SELECT * FROM orders WHERE created_at > '2024-06-01 12:00:00'
3. Load new rows:   INSERT into warehouse
4. Update mark:     Set last_loaded = now()
```

The first run loads everything (watermark starts at 2023-12-31). Subsequent runs process only the delta.

### SCD Type 2 — Full Customer Version History

When a customer changes their segment or city, the old record is expired and a new version is inserted — preserving the original context of all historical sales transactions.

```
BEFORE:
customer_key=1 | segment=Consumer  | valid_from=2024-01-01 | valid_to=NULL       | is_current=TRUE

AFTER update to segment=Corporate:
customer_key=1 | segment=Consumer  | valid_from=2024-01-01 | valid_to=2025-06-01 | is_current=FALSE
customer_key=9 | segment=Corporate | valid_from=2025-06-01 | valid_to=NULL       | is_current=TRUE
```

Historical sales records continue pointing to `customer_key=1`, so analytics by segment remain accurate for past periods.

### Idempotent Fact Loading

Facts are loaded with `INSERT ON CONFLICT DO NOTHING` — making every pipeline run safe to re-execute. No manual cleanup or deduplication is required if a run is repeated.

---

## Project Structure

```
sales-etl-pipeline/
├── data/
│   └── source_db/              # SQLite source database (generated)
├── docs/                       # Dashboard screenshots
│   ├── dashboard_overview.png
│   ├── dashboard_queries.png
│   ├── dashboard_setup.md
│   └── 1.png / 2.png / 3.png / 4.png
├── etl/
│   ├── generate_source_db.py   # Seeds SQLite with synthetic data
│   ├── db_connection.py        # Connection helpers for SQLite + PostgreSQL
│   ├── extract.py              # Watermark-based incremental extraction
│   ├── transform.py            # Cleaning, DQ checks, SCD prep
│   ├── load.py                 # SCD Type 2 upserts + incremental fact load
│   └── run_pipeline.py         # Pipeline entry point
├── sql/
│   └── schema.sql              # Staging + star schema DDL + reporting views
├── tests/
│   └── test_transform.py       # 7 pytest unit tests
├── docker-compose.yml
├── requirements.txt
├── .env.example
└── README.md
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| ETL Logic | Python — pandas, SQLAlchemy, psycopg2 |
| Source Database | SQLite (OLTP) |
| Data Warehouse | PostgreSQL 16 (star schema) |
| Containerisation | Docker Compose |
| Testing | pytest |

---

## Setup & Usage

### Prerequisites

- Python 3.11+
- Docker Desktop

### 1. Clone and install

```bash
git clone https://github.com/<your-username>/sales-etl-pipeline.git
cd sales-etl-pipeline

python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

pip install -r requirements.txt
cp .env.example .env
```

### 2. Start PostgreSQL

```bash
docker compose up -d
```

> Uses port `5433` to avoid conflicts with any local PostgreSQL instance on `5432`.

Alternatively, create the database manually and apply the schema:

```bash
psql -U postgres -c "CREATE DATABASE sales_dw;"
psql -U postgres -d sales_dw -f sql/schema.sql
```

### 3. Generate the source database

```bash
python etl/generate_source_db.py
```

Creates `data/source_db/sales_source.db` seeded with:
- 500 customers
- 100 products
- 2,000 orders
- ~5,000 order line items

### 4. Run the pipeline

```bash
python etl/run_pipeline.py
```

Run it a **second time** to observe incremental behaviour — it will extract 0 new rows since the watermark now covers all existing data.

### 5. Run tests

```bash
python -m pytest tests/ -v
```

### 6. Simulate an incremental load

To see SCD Type 2 and incremental extraction in action, update a customer record in the source and re-run the pipeline:

```python
import sqlite3, datetime

conn = sqlite3.connect("data/source_db/sales_source.db")
now = str(datetime.datetime.now())

# Trigger SCD Type 2 — change a customer's segment
conn.execute(
    "UPDATE customers SET segment='Corporate', updated_at=? WHERE customer_id='CUST0001'",
    (now,)
)
conn.commit()
conn.close()
```

Then re-run `python etl/run_pipeline.py` and query `warehouse.dim_customer` — you will see two rows for `CUST0001`: one expired version and one current version.

---

## Data Quality Checks

All DQ checks run against the extracted delta before any data is written to the warehouse. Failures are logged as warnings and the pipeline continues — allowing partial loads while surfacing data issues for review.

| Check | Table | Validation |
|---|---|---|
| `null_check` | customers | `customer_id`, `full_name`, `email`, `segment` not null |
| `duplicate_customer_id` | customers | No duplicate `customer_id` values in delta |
| `null_check` | orders | `order_id`, `customer_id`, `order_date` not null |
| `duplicate_order_id` | orders | No duplicate `order_id` values in delta |
| `valid_order_status` | orders | Status is one of `Completed`, `Returned`, `Cancelled` |
| `positive_quantity` | order_items | `quantity > 0` |
| `non_negative_line_total` | order_items | `line_total ≥ 0` |
| `discount_range_0_to_1` | order_items | `discount_pct` between `0` and `1` |

---

## Sample Analytics Queries

```sql
-- Monthly revenue by region
SELECT year, month_name, region_name, net_revenue
FROM warehouse.vw_monthly_revenue
ORDER BY year, month, region_name;
```

```sql
-- Top 10 products by revenue
SELECT p.product_name, p.category,
       SUM(f.line_total) AS total_revenue,
       SUM(f.quantity)   AS units_sold
FROM warehouse.fact_sales f
JOIN warehouse.dim_product p ON f.product_key = p.product_key
WHERE f.order_status = 'Completed'
GROUP BY p.product_name, p.category
ORDER BY total_revenue DESC
LIMIT 10;
```

```sql
-- SCD Type 2 — full customer version history
SELECT customer_id, full_name, segment, city,
       valid_from, valid_to, is_current
FROM warehouse.dim_customer
WHERE customer_id = 'CUST0001'
ORDER BY valid_from;
```

```sql
-- Sales rep performance by region
SELECT sr.full_name, r.region_name,
       COUNT(DISTINCT f.order_id) AS orders_handled,
       SUM(f.line_total)          AS total_revenue
FROM warehouse.fact_sales f
JOIN warehouse.dim_sales_rep sr ON f.rep_key    = sr.rep_key
JOIN warehouse.dim_region    r  ON f.region_key = r.region_key
GROUP BY sr.full_name, r.region_name
ORDER BY total_revenue DESC;
```

---

## Dashboard Screenshots

**Overview**

![Dashboard Overview](docs/dashboard_overview.png)

**Query Results**

![Dashboard Queries](docs/dashboard_queries.png)

**Pipeline Setup**

![Setup Step 1](docs/1.png)

![Setup Step 2](docs/2.png)

![Setup Step 3](docs/3.png)

![Setup Step 4](docs/4.png)