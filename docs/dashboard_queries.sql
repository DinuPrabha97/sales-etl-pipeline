-- =====================================================================
-- Metabase Dashboard Queries — Sales ETL Pipeline
--
-- Paste each block into a separate Metabase "New Question → SQL query",
-- save it, then add it to the "Sales Warehouse Overview" dashboard.
-- See docs/dashboard_setup.md for the full walkthrough.
-- =====================================================================


-- ---------------------------------------------------------------------
-- 1. Monthly Net Revenue by Region
-- Chart type: Line or bar chart, X = month_name, series = region_name
-- ---------------------------------------------------------------------
SELECT
    year,
    month,
    month_name,
    region_name,
    net_revenue
FROM warehouse.vw_monthly_revenue
ORDER BY year, month, region_name;


-- ---------------------------------------------------------------------
-- 2. Top 10 Products by Revenue
-- Chart type: Bar chart, X = product_name, Y = total_revenue
-- ---------------------------------------------------------------------
SELECT
    p.product_name,
    p.category,
    SUM(f.line_total) AS total_revenue,
    SUM(f.quantity)   AS units_sold
FROM warehouse.fact_sales f
JOIN warehouse.dim_product p ON f.product_key = p.product_key
WHERE f.order_status = 'Completed'
GROUP BY p.product_name, p.category
ORDER BY total_revenue DESC
LIMIT 10;


-- ---------------------------------------------------------------------
-- 3. Order Status Breakdown
-- Chart type: Pie/donut chart
-- ---------------------------------------------------------------------
SELECT
    order_status,
    COUNT(DISTINCT order_id) AS order_count
FROM warehouse.fact_sales
GROUP BY order_status
ORDER BY order_count DESC;


-- ---------------------------------------------------------------------
-- 4. Sales Rep Leaderboard
-- Chart type: Table, sorted by total_revenue descending
-- ---------------------------------------------------------------------
SELECT
    sr.full_name           AS sales_rep,
    r.region_name,
    COUNT(DISTINCT f.order_id) AS orders_handled,
    SUM(f.line_total)          AS total_revenue
FROM warehouse.fact_sales f
JOIN warehouse.dim_sales_rep sr ON f.rep_key    = sr.rep_key
JOIN warehouse.dim_region    r  ON f.region_key = r.region_key
GROUP BY sr.full_name, r.region_name
ORDER BY total_revenue DESC;


-- ---------------------------------------------------------------------
-- 5. Customer Segment Distribution (current customers only)
-- Chart type: Pie/donut chart
-- Note: filters to is_current = TRUE so expired SCD Type 2 versions
-- don't double-count customers.
-- ---------------------------------------------------------------------
SELECT
    segment,
    COUNT(*) AS customer_count
FROM warehouse.dim_customer
WHERE is_current = TRUE
GROUP BY segment
ORDER BY customer_count DESC;


-- ---------------------------------------------------------------------
-- 6. SCD Type 2 — Customer Version History
-- Chart type: Table
-- This is the tile that demonstrates the SCD Type 2 pattern. It shows
-- every version of every customer whose record has changed at least
-- once (i.e. has more than one row) — the clearest visual proof the
-- pipeline is tracking history rather than overwriting it.
-- ---------------------------------------------------------------------
SELECT
    customer_id,
    full_name,
    segment,
    city,
    valid_from,
    valid_to,
    is_current
FROM warehouse.dim_customer
WHERE customer_id IN (
    SELECT customer_id
    FROM warehouse.dim_customer
    GROUP BY customer_id
    HAVING COUNT(*) > 1
)
ORDER BY customer_id, valid_from;

-- Tip: before this tile has any data, run the incremental-load demo from
-- the main README (UPDATE customers SET segment='Corporate' ... for
-- CUST0001, then re-run the pipeline). Refresh this tile afterward and
-- you'll see two rows appear for CUST0001.


-- ---------------------------------------------------------------------
-- Bonus 7. Data Quality Overview (optional 7th tile, if you log DQ
-- results to a table — not built into this pipeline by default. If you
-- add one, a simple pass/fail count per check works well here.)
-- ---------------------------------------------------------------------
-- Placeholder: wire this up if/when you persist DQ check results
-- to a table such as warehouse.dq_check_log.
