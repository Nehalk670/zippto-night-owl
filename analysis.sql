-- =============================================================================
-- Zippto Night Owl — Analytical SQL Queries (DuckDB)
-- =============================================================================
-- Expects the following cleaned tables/views registered by analysis.py:
--   raw_orders             : Unmodified rows from data/orders.csv
--   orders_delivered       : Cleaned, deduplicated, non-test DELIVERED orders
--                            with IST timestamps, canonical city names, linked
--                            refund_amount, rider_cost_per_order, and
--                            experiment_group.
--   orders_refunds         : Cleaned, deduplicated, non-test REFUNDED (-R) rows
--                            linked to their original order_id.
--   store_nights           : Complete grid of night-enabled stores x operating
--                            nights since launch (2026-09-28 to 2026-11-22),
--                            so zero-order store-nights are always included.
--   customers              : data/customers.csv
--   stores                 : data/stores.csv
--   riders                 : data/riders.csv
--   experiment_assignment  : data/experiment_assignment.csv
--   cost_rider_by_hour     : data/cost_rider_by_hour.csv
--   cost_params            : 1-row table from data/cost_sheet.json:
--                            (gross_margin_on_goods, packaging_cost_per_order,
--                             night_store_cost_per_store_per_night_inr)
--
-- Definitions:
--   Night        : 00:00 <= IST hour < 04:00 (is_night = TRUE)
--   Day          : all other open hours (06:00-23:59 IST)
--   Since launch : created_at_ist >= '2026-09-28 00:00:00' (Weeks 9-16)
--   Net revenue  : 0.22 * (gmv - discount) + delivery_fee  (per cost_sheet.json)
-- =============================================================================

-- [Q1]
-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT
    COUNT(*) AS delivered_orders
FROM orders_delivered;

-- [Q2]
-- Q2: Net GMV (GMV minus refunds) by city since launch, ranked highest to lowest
SELECT
    RANK() OVER (ORDER BY SUM(gmv - refund_amount) DESC) AS city_rank,
    city,
    COUNT(*) AS delivered_orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(gmv - refund_amount), 2) AS net_gmv
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY city
ORDER BY net_gmv DESC;

-- [Q3]
-- Q3: Percentage share of night orders since launch
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct
FROM orders_delivered
WHERE since_launch = TRUE;

-- [Q4]
-- Q4: Average order value (GMV) for night and day orders since launch
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (06:00-24:00 IST)' END AS daypart,
    COUNT(*) AS delivered_orders,
    ROUND(AVG(gmv), 2) AS avg_order_value_inr,
    ROUND(AVG(gmv - discount), 2) AS avg_after_discount_inr,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee_inr
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q5]
-- Q5: On-time delivery % (delivered_minutes <= promised_minutes) since launch
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (06:00-24:00 IST)' END AS daypart,
    SUM(CASE WHEN on_time THEN 1 ELSE 0 END) AS on_time_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN on_time THEN 1 ELSE 0 END) / COUNT(*), 2) AS on_time_pct,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q6]
-- Q6: Contribution margin per order for night and day orders since launch
-- Includes fixed night store cost for ALL night-enabled store-nights (even zero-order nights)
WITH night_fixed AS (
    SELECT
        COUNT(*) AS total_store_nights,
        COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS total_night_store_cost
    FROM store_nights
),
by_daypart AS (
    SELECT
        o.is_night,
        COUNT(*) AS orders,
        SUM(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
        SUM(o.rider_cost_per_order) AS rider_cost,
        SUM(p.packaging_cost_per_order) AS packaging_cost,
        CASE WHEN o.is_night THEN (SELECT total_night_store_cost FROM night_fixed) ELSE 0.0 END AS store_night_cost
    FROM orders_delivered o
    CROSS JOIN cost_params p
    WHERE o.since_launch = TRUE
    GROUP BY o.is_night
)
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (06:00-24:00 IST)' END AS daypart,
    orders,
    ROUND(net_revenue / orders, 2) AS net_revenue_per_order,
    ROUND(rider_cost / orders, 2) AS rider_cost_per_order,
    ROUND(packaging_cost / orders, 2) AS packaging_cost_per_order,
    ROUND(store_night_cost / orders, 2) AS store_cost_per_order,
    ROUND((net_revenue - rider_cost - packaging_cost) / orders, 2) AS cm_before_store_per_order,
    ROUND((net_revenue - rider_cost - packaging_cost - store_night_cost) / orders, 2) AS cm_per_order,
    ROUND(net_revenue - rider_cost - packaging_cost - store_night_cost, 2) AS total_cm_inr
FROM by_daypart
ORDER BY is_night DESC;

-- [Q7]
-- Q7: City with the most negative contribution margin per night order (since launch)
WITH city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS fixed_store_cost
    FROM store_nights
    GROUP BY city
),
city_orders AS (
    SELECT
        o.city,
        COUNT(*) AS night_orders,
        SUM(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
        SUM(o.rider_cost_per_order) AS rider_cost,
        SUM(p.packaging_cost_per_order) AS packaging_cost
    FROM orders_delivered o
    CROSS JOIN cost_params p
    WHERE o.since_launch = TRUE AND o.is_night = TRUE
    GROUP BY o.city
)
SELECT
    c.city,
    o.night_orders,
    c.store_nights,
    ROUND(o.night_orders * 1.0 / c.store_nights, 2) AS orders_per_store_night,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost) / o.night_orders, 2) AS cm_before_store_per_order,
    ROUND(c.fixed_store_cost / o.night_orders, 2) AS store_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - c.fixed_store_cost) / o.night_orders, 2) AS cm_per_night_order,
    ROUND(o.net_revenue - o.rider_cost - o.packaging_cost - c.fixed_store_cost, 2) AS total_night_cm_inr
FROM city_store_cost c
LEFT JOIN city_orders o ON c.city = o.city
ORDER BY cm_per_night_order ASC;

-- [Q8]
-- Q8: Night repeat rate (% of customers with >=2 night orders among those with >=1 night order since launch)
WITH per_customer AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_night_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM per_customer;

-- [Q9]
-- Q9: Refund rate (refunded GMV / GMV) for night and day orders since launch
-- Refunds are linked by original order_id, NOT by the refund row's +6h timestamp
SELECT
    CASE WHEN is_night THEN 'Night (00:00-04:00 IST)' ELSE 'Day (06:00-24:00 IST)' END AS daypart,
    SUM(CASE WHEN refund_amount > 0 THEN 1 ELSE 0 END) AS refunded_orders,
    COUNT(*) AS total_orders,
    ROUND(SUM(refund_amount), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(100.0 * SUM(refund_amount) / SUM(gmv), 2) AS refund_rate_pct
FROM orders_delivered
WHERE since_launch = TRUE
GROUP BY is_night
ORDER BY is_night DESC;

-- [Q10]
-- Q10: Number of duplicate order rows removed (by business key order_id)
SELECT
    COUNT(*) AS total_raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;

-- [Q11]
-- Q11: Number of raw rows with timestamps stamped in UTC (ISO-8601 'Z' suffix; all legacy_pos)
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) AS utc_raw_rows,
    ROUND(100.0 * SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) / COUNT(*), 2) AS utc_share_pct
FROM raw_orders;

-- [Q12]
-- Q12: Experiment — night orders per assigned user for free_delivery vs control since launch & % lift
WITH assigned AS (
    SELECT
        experiment_group,
        COUNT(DISTINCT customer_id) AS assigned_users
    FROM experiment_assignment
    GROUP BY experiment_group
),
night_by_group AS (
    SELECT
        experiment_group,
        COUNT(*) AS night_orders
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY experiment_group
),
rates AS (
    SELECT
        a.experiment_group,
        a.assigned_users,
        COALESCE(n.night_orders, 0) AS night_orders,
        COALESCE(n.night_orders, 0) * 1.0 / a.assigned_users AS night_orders_per_user
    FROM assigned a
    LEFT JOIN night_by_group n ON a.experiment_group = n.experiment_group
)
SELECT
    experiment_group,
    assigned_users,
    night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(
        100.0 * (night_orders_per_user / MAX(CASE WHEN experiment_group = 'control' THEN night_orders_per_user END) OVER () - 1),
        2
    ) AS lift_vs_control_pct
FROM rates
ORDER BY experiment_group DESC;

-- [UE_BY_HOUR]
-- Contribution margin by IST hour since launch (fixed night cost allocated proportionally across night orders)
WITH night_totals AS (
    SELECT
        (SELECT COUNT(*) FROM store_nights) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS total_store_cost,
        (SELECT COUNT(*) FROM orders_delivered WHERE since_launch = TRUE AND is_night = TRUE) AS total_night_orders
)
SELECT
    o.hour_ist,
    o.is_night,
    COUNT(*) AS orders,
    ROUND(AVG(o.gmv), 2) AS aov,
    ROUND(AVG(o.discount), 2) AS avg_discount,
    ROUND(AVG(o.delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee), 2) AS net_rev_per_order,
    ROUND(AVG(o.rider_cost_per_order), 2) AS rider_cost_per_order,
    ROUND(p.packaging_cost_per_order, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN o.is_night THEN nt.total_store_cost / nt.total_night_orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND(
        AVG(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.rider_cost_per_order - p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nt.total_store_cost / nt.total_night_orders ELSE 0.0 END,
        2
    ) AS cm_per_order
FROM orders_delivered o
CROSS JOIN cost_params p
CROSS JOIN night_totals nt
WHERE o.since_launch = TRUE
GROUP BY o.hour_ist, o.is_night, p.packaging_cost_per_order, nt.total_store_cost, nt.total_night_orders
ORDER BY o.hour_ist;

-- [UE_BY_HOUR_BAND]
-- Contribution margin by hour band since launch
WITH night_totals AS (
    SELECT
        (SELECT COUNT(*) FROM store_nights) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS total_store_cost,
        (SELECT COUNT(*) FROM orders_delivered WHERE since_launch = TRUE AND is_night = TRUE) AS total_night_orders
)
SELECT
    o.hour_band,
    o.is_night,
    COUNT(*) AS orders,
    ROUND(SUM(o.gmv - o.refund_amount), 2) AS net_gmv,
    ROUND(AVG(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee), 2) AS net_rev_per_order,
    ROUND(AVG(o.rider_cost_per_order), 2) AS rider_cost_per_order,
    ROUND(p.packaging_cost_per_order, 2) AS packaging_cost_per_order,
    ROUND(CASE WHEN o.is_night THEN nt.total_store_cost / nt.total_night_orders ELSE 0.0 END, 2) AS store_cost_per_order,
    ROUND(
        AVG(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.rider_cost_per_order - p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nt.total_store_cost / nt.total_night_orders ELSE 0.0 END,
        2
    ) AS cm_per_order,
    ROUND(
        SUM(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.rider_cost_per_order - p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nt.total_store_cost * COUNT(*) / nt.total_night_orders ELSE 0.0 END,
        2
    ) AS total_cm_inr
FROM orders_delivered o
CROSS JOIN cost_params p
CROSS JOIN night_totals nt
WHERE o.since_launch = TRUE
GROUP BY o.hour_band, o.is_night, p.packaging_cost_per_order, nt.total_store_cost, nt.total_night_orders
ORDER BY MIN(o.hour_ist);

-- [UE_REFUND_SENSITIVITY]
-- Sensitivity check comparing cost_sheet.json formula vs refund-adjusted net revenue
WITH night_fixed AS (
    SELECT COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS total_store_cost
    FROM store_nights
)
SELECT
    CASE WHEN o.is_night THEN 'Night' ELSE 'Day' END AS daypart,
    COUNT(*) AS orders,
    ROUND((SUM(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee)
        - SUM(o.rider_cost_per_order + p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nf.total_store_cost ELSE 0.0 END) / COUNT(*), 2) AS cm_spec_formula,
    ROUND((SUM(p.gross_margin_on_goods * (o.gmv - o.discount - o.refund_amount) + o.delivery_fee)
        - SUM(o.rider_cost_per_order + p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nf.total_store_cost ELSE 0.0 END) / COUNT(*), 2) AS cm_refund_on_goods_margin,
    ROUND((SUM(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.refund_amount)
        - SUM(o.rider_cost_per_order + p.packaging_cost_per_order)
        - CASE WHEN o.is_night THEN nf.total_store_cost ELSE 0.0 END) / COUNT(*), 2) AS cm_full_refund_deducted
FROM orders_delivered o
CROSS JOIN cost_params p
CROSS JOIN night_fixed nf
WHERE o.since_launch = TRUE
GROUP BY o.is_night, nf.total_store_cost
ORDER BY o.is_night DESC;

-- [CITY_CONTROL_SCENARIO]
-- Night economics by city using control-group variable margin (simulating removing free delivery)
WITH city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        COUNT(*) * (SELECT night_store_cost_per_store_per_night_inr FROM cost_params) AS fixed_store_cost
    FROM store_nights
    GROUP BY city
),
city_all AS (
    SELECT
        city,
        COUNT(*) AS actual_orders
    FROM orders_delivered
    WHERE since_launch = TRUE AND is_night = TRUE
    GROUP BY city
),
city_ctrl AS (
    SELECT
        o.city,
        AVG(p.gross_margin_on_goods * (o.gmv - o.discount) + o.delivery_fee - o.rider_cost_per_order - p.packaging_cost_per_order) AS ctrl_cm_pre_store
    FROM orders_delivered o
    CROSS JOIN cost_params p
    WHERE o.since_launch = TRUE AND o.is_night = TRUE AND o.experiment_group = 'control'
    GROUP BY o.city
)
SELECT
    s.city,
    a.actual_orders,
    s.store_nights,
    ROUND(a.actual_orders * 1.0 / s.store_nights, 1) AS orders_per_store_night,
    ROUND(c.ctrl_cm_pre_store, 2) AS ctrl_cm_pre_store_per_ord,
    ROUND((SELECT night_store_cost_per_store_per_night_inr FROM cost_params) / c.ctrl_cm_pre_store, 1) AS breakeven_orders_per_store_night,
    ROUND(c.ctrl_cm_pre_store - s.fixed_store_cost / a.actual_orders, 2) AS projected_cm_no_free_delivery,
    ROUND(c.ctrl_cm_pre_store - (s.fixed_store_cost / 2.0) / a.actual_orders, 2) AS projected_cm_half_stores_no_free_deliv
FROM city_store_cost s
JOIN city_all a ON s.city = a.city
JOIN city_ctrl c ON s.city = c.city
ORDER BY projected_cm_no_free_delivery DESC;
