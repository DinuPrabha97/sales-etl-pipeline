-- =====================================================================
-- Sales ETL Pipeline — PostgreSQL Warehouse Schema
--
-- Two schemas:
--   staging   -> incremental landing tables (only new/changed rows)
--   warehouse -> star schema with SCD Type 2 on dim_customer
-- =====================================================================

CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS warehouse;

-- ---------------------------------------------------------------------
-- STAGING — incremental landing (truncated each run, then reloaded
--           with only rows newer than the last watermark)
-- ---------------------------------------------------------------------

DROP TABLE IF EXISTS staging.customers_delta CASCADE;
CREATE TABLE staging.customers_delta (
    customer_id   TEXT,
    full_name     TEXT,
    email         TEXT,
    segment       TEXT,
    city          TEXT,
    region_id     TEXT,
    created_at    TEXT,
    updated_at    TEXT,
    loaded_at     TIMESTAMP DEFAULT now()
);

DROP TABLE IF EXISTS staging.orders_delta CASCADE;
CREATE TABLE staging.orders_delta (
    order_id      TEXT,
    customer_id   TEXT,
    rep_id        TEXT,
    order_date    TEXT,
    ship_date     TEXT,
    ship_mode     TEXT,
    order_status  TEXT,
    created_at    TEXT,
    loaded_at     TIMESTAMP DEFAULT now()
);

DROP TABLE IF EXISTS staging.order_items_delta CASCADE;
CREATE TABLE staging.order_items_delta (
    item_id       INTEGER,
    order_id      TEXT,
    product_id    TEXT,
    quantity      INTEGER,
    unit_price    NUMERIC(12,2),
    discount_pct  NUMERIC(5,2),
    line_total    NUMERIC(12,2),
    created_at    TEXT,
    loaded_at     TIMESTAMP DEFAULT now()
);

-- ---------------------------------------------------------------------
-- WAREHOUSE — star schema
-- ---------------------------------------------------------------------

-- SCD Type 2 customer dimension
-- Each row represents one version of a customer record.
-- When a customer's segment or city changes, the old row is expired
-- (is_current = FALSE, valid_to set) and a new row is inserted.
DROP TABLE IF EXISTS warehouse.dim_customer CASCADE;
CREATE TABLE warehouse.dim_customer (
    customer_key  SERIAL PRIMARY KEY,
    customer_id   VARCHAR(20)  NOT NULL,       -- natural key
    full_name     VARCHAR(150) NOT NULL,
    email         VARCHAR(200),
    segment       VARCHAR(50),
    city          VARCHAR(100),
    region_id     VARCHAR(10),
    -- SCD Type 2 tracking columns
    valid_from    DATE         NOT NULL,
    valid_to      DATE,                        -- NULL = current record
    is_current    BOOLEAN      NOT NULL DEFAULT TRUE,
    source_updated_at TIMESTAMP
);
CREATE INDEX idx_dim_customer_id      ON warehouse.dim_customer(customer_id);
CREATE INDEX idx_dim_customer_current ON warehouse.dim_customer(customer_id, is_current);

DROP TABLE IF EXISTS warehouse.dim_product CASCADE;
CREATE TABLE warehouse.dim_product (
    product_key   SERIAL PRIMARY KEY,
    product_id    VARCHAR(20)  UNIQUE NOT NULL,
    product_name  VARCHAR(200),
    category      VARCHAR(100),
    sub_category  VARCHAR(100),
    unit_cost     NUMERIC(12,2),
    unit_price    NUMERIC(12,2)
);

DROP TABLE IF EXISTS warehouse.dim_sales_rep CASCADE;
CREATE TABLE warehouse.dim_sales_rep (
    rep_key       SERIAL PRIMARY KEY,
    rep_id        VARCHAR(20) UNIQUE NOT NULL,
    full_name     VARCHAR(150),
    region_id     VARCHAR(10),
    hire_date     DATE,
    commission_pct NUMERIC(5,3)
);

DROP TABLE IF EXISTS warehouse.dim_region CASCADE;
CREATE TABLE warehouse.dim_region (
    region_key    SERIAL PRIMARY KEY,
    region_id     VARCHAR(10) UNIQUE NOT NULL,
    region_name   VARCHAR(100),
    province      VARCHAR(100)
);

DROP TABLE IF EXISTS warehouse.dim_date CASCADE;
CREATE TABLE warehouse.dim_date (
    date_key      INT PRIMARY KEY,
    full_date     DATE NOT NULL,
    year          INT,
    quarter       INT,
    month         INT,
    month_name    VARCHAR(20),
    day           INT,
    day_name      VARCHAR(20),
    week_of_year  INT,
    is_weekend    BOOLEAN
);

DROP TABLE IF EXISTS warehouse.fact_sales CASCADE;
CREATE TABLE warehouse.fact_sales (
    sale_key          SERIAL PRIMARY KEY,
    order_id          VARCHAR(20)  NOT NULL,
    item_id           INT          NOT NULL,
    customer_key      INT REFERENCES warehouse.dim_customer(customer_key),
    product_key       INT REFERENCES warehouse.dim_product(product_key),
    rep_key           INT REFERENCES warehouse.dim_sales_rep(rep_key),
    region_key        INT REFERENCES warehouse.dim_region(region_key),
    order_date_key    INT REFERENCES warehouse.dim_date(date_key),
    ship_date_key     INT REFERENCES warehouse.dim_date(date_key),
    ship_mode         VARCHAR(20),
    order_status      VARCHAR(20),
    quantity          INT,
    unit_price        NUMERIC(12,2),
    discount_pct      NUMERIC(5,2),
    line_total        NUMERIC(12,2),
    gross_revenue     NUMERIC(12,2),   -- unit_price * quantity (before discount)
    discount_amount   NUMERIC(12,2),   -- gross_revenue - line_total
    UNIQUE(order_id, item_id)          -- idempotent loads
);
CREATE INDEX idx_fact_sales_customer   ON warehouse.fact_sales(customer_key);
CREATE INDEX idx_fact_sales_product    ON warehouse.fact_sales(product_key);
CREATE INDEX idx_fact_sales_rep        ON warehouse.fact_sales(rep_key);
CREATE INDEX idx_fact_sales_order_date ON warehouse.fact_sales(order_date_key);

-- ETL control table — tracks last successful load per entity
DROP TABLE IF EXISTS warehouse.etl_watermark CASCADE;
CREATE TABLE warehouse.etl_watermark (
    table_name    VARCHAR(50) PRIMARY KEY,
    last_loaded   TIMESTAMP   NOT NULL
);
INSERT INTO warehouse.etl_watermark VALUES
    ('orders',    '2023-12-31 00:00:00'),
    ('customers', '2023-12-31 00:00:00');

-- ---------------------------------------------------------------------
-- Reporting views
-- ---------------------------------------------------------------------

CREATE OR REPLACE VIEW warehouse.vw_sales_summary AS
SELECT
    f.order_id,
    f.item_id,
    c.full_name        AS customer_name,
    c.segment          AS customer_segment,
    r.region_name,
    p.product_name,
    p.category,
    sr.full_name       AS sales_rep,
    d.full_date        AS order_date,
    ds.full_date       AS ship_date,
    d.year,
    d.quarter,
    d.month_name,
    f.ship_mode,
    f.order_status,
    f.quantity,
    f.unit_price,
    f.discount_pct,
    f.discount_amount,
    f.line_total
FROM warehouse.fact_sales f
JOIN warehouse.dim_customer  c  ON f.customer_key  = c.customer_key
JOIN warehouse.dim_product   p  ON f.product_key   = p.product_key
JOIN warehouse.dim_sales_rep sr ON f.rep_key        = sr.rep_key
JOIN warehouse.dim_region    r  ON f.region_key     = r.region_key
JOIN warehouse.dim_date      d  ON f.order_date_key = d.date_key
JOIN warehouse.dim_date      ds ON f.ship_date_key  = ds.date_key;

CREATE OR REPLACE VIEW warehouse.vw_monthly_revenue AS
SELECT
    d.year,
    d.month,
    d.month_name,
    r.region_name,
    p.category,
    COUNT(DISTINCT f.order_id)    AS total_orders,
    SUM(f.quantity)               AS total_units,
    ROUND(SUM(f.line_total), 2)   AS net_revenue,
    ROUND(SUM(f.discount_amount), 2) AS total_discounts,
    ROUND(AVG(f.discount_pct), 3) AS avg_discount_rate
FROM warehouse.fact_sales f
JOIN warehouse.dim_date   d ON f.order_date_key = d.date_key
JOIN warehouse.dim_region r ON f.region_key     = r.region_key
JOIN warehouse.dim_product p ON f.product_key   = p.product_key
WHERE f.order_status = 'Completed'
GROUP BY d.year, d.month, d.month_name, r.region_name, p.category;
