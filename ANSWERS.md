# Zippto Night Owl — Official Business Question Answers (Q1–Q12)

Generated directly from the cleaned dataset (`analysis.py`), exact question wording (`data/questions.md`), and verbatim executable DuckDB SQL (`analysis.sql`).

**Definitions:** Night = `00:00–04:00 IST` · Day = all other open hours (`06:00–24:00 IST`) · Since launch = `2026-09-28 00:00 IST` onwards (Weeks 9–16, cutoff `2026-11-22`).

---

## Data-Quality Cleaning Summary

| Cleaning Step | Rows Affected | Count Before | Count After | Explanation |
| --- | ---: | ---: | ---: | --- |
| Duplicate order rows | 3,702 | 340,249 | 336,547 | 1,133 exact duplicates + 2,569 differing only in city spelling or UTC/IST timestamp (incl. 17 test dupes). Action: Standardized city & IST first, verified 0 field conflicts, kept 1 row per order_id. |
| Inconsistent city spellings | 102,359 | 340,249 | 340,249 | 13 raw variants incl. trailing spaces ('bengaluru ', 'hyderabad '), BLR, Hyd, Bombay, Gurgaon. Action: Trimmed whitespace, lowercased, mapped to 4 canonical names (0 unmapped, 0 store/customer mismatches). |
| Mixed UTC & IST timestamps | 102,224 | 340,249 | 340,249 | legacy_pos rows stamped in ISO-8601 UTC ('Z'); app rows naive IST. Action: Parsed 'Z' rows as UTC and converted to IST (+05:30); verified hourly profile matches app. |
| Test / QA orders | 900 | 336,547 | 335,647 | 917 raw rows (900 unique) flagged is_test=True (C_TEST_QA, unmapped to experiment). Action: Excluded all is_test=True rows from analytics. |
| Refund rows stored separately | 10,005 | 335,647 | 325,642 | Negative GMV rows with '-R' suffix, status=REFUNDED, stamped exactly +6h after original order. Action: Kept separate from order counts; linked via order_id (NOT refund timestamp) to attribute to original daypart. |
| Cancelled orders | 8,661 | 325,642 | 316,981 | status=CANCELLED with null delivered_minutes. Action: Excluded from delivered-order KPIs per brief definitions. |

- **Final cleaned delivered orders:** **316,981** (2026-08-03 06:00:31 to 2026-11-22 23:59:33 IST).
- **Night store-night calendar:** **896** store-nights (`16 night-enabled stores × 56 nights`; `0` zero-order store-nights).

---

## Answers & Verbatim SQL Queries

### Q1. How many **delivered orders** are there after cleaning (all 16 weeks)?

**Answer:** 316,981 orders

_Cleaned non-test delivered orders from 3 Aug to 22 Nov 2026 after removing duplicates, test orders, cancelled orders, and keeping refund rows separate._

```sql
-- Q1: Total delivered orders after cleaning (all 16 weeks)
SELECT
    COUNT(*) AS delivered_orders
FROM orders_delivered
```

### Q2. What is the **net GMV** (GMV minus refunds) by city since launch? Rank the cities.

**Answer:** #1 Bengaluru: ₹32,123,772; #2 Mumbai: ₹29,164,027; #3 Gurugram: ₹17,017,373; #4 Hyderabad: ₹16,815,853

_Bengaluru leads total post-launch Net GMV (33.8%), followed closely by Mumbai (30.7%). Gurugram and Hyderabad are each roughly half Bengaluru's scale._

```sql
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
ORDER BY net_gmv DESC
```

### Q3. What **share of orders** since launch are night orders (%)?

**Answer:** 16.89% (29,343 / 173,726)

_Nearly 1 in 6 post-launch delivered orders are placed between 00:00 and 04:00 IST._

```sql
-- Q3: Percentage share of night orders since launch
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_order_share_pct
FROM orders_delivered
WHERE since_launch = TRUE
```

### Q4. What is the **average order value** (GMV) of night orders and of day orders since launch?

**Answer:** Night: ₹475.08 | Day: ₹575.30

_Night baskets are ₹100.22 (-17.4%) smaller than daytime baskets, compressing goods margin right when rider costs spike._

```sql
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
ORDER BY is_night DESC
```

### Q5. What is the **on-time %** (delivered within the promised minutes) for night and for day orders since launch?

**Answer:** Night: 80.31% | Day: 66.58%

_Night orders have a 15-minute promise (vs 10 min daytime) and lower traffic, resulting in 13.7 percentage points better SLA attainment._

```sql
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
ORDER BY is_night DESC
```

### Q6. What is the **contribution margin per order** for night and for day orders since launch (net revenue after discounts, minus rider cost, packaging and night store cost, including store-nights with no orders)?

**Answer:** Night: -₹21.52 | Day: ₹97.17

_Using cost_sheet.json (22% of GMV-discount + fee, minus rider, ₹7 packaging, and all 896 night store-nights × ₹2,300). Night makes +₹48.71 before fixed store cost but carries ₹70.23/order in store overhead._

```sql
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
ORDER BY is_night DESC
```

### Q7. Which **city** has the most negative contribution margin per night order?

**Answer:** Hyderabad (-₹52.14/order)

_Hyderabad averages only 22.6 orders/store-night across 4 stores, forcing ₹101.80 of fixed store cost onto every order (Gurugram is second at -₹50.65)._

```sql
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
ORDER BY cm_per_night_order ASC
```

### Q8. What is the **night repeat rate**: of customers with at least one night order since launch, what % placed 2 or more?

**Answer:** 85.72% (7,687 / 8,968)

_Late-night demand is concentrated in a loyal cohort: nearly 6 in 7 customers who tried night delivery returned for a second night order within 8 weeks._

```sql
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
FROM per_customer
```

### Q9. What is the **refund rate** (refunded GMV as % of GMV) for night and for day orders since launch?

**Answer:** Night: 2.72% | Day: 1.81%

_Linking '-R' refund rows to their original order_id (avoiding the +6h refund timestamp trap) shows night refund rate is 1.5x higher than daytime._

```sql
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
ORDER BY is_night DESC
```

### Q10. How many **duplicate order rows** did you remove?

**Answer:** 3,702 rows

_3,702 duplicate order_id rows removed across raw orders.csv (1,133 exact duplicates + 2,569 differing only in city spelling or UTC/IST timestamp; 17 of these were test-order duplicates)._

```sql
-- Q10: Number of duplicate order rows removed (by business key order_id)
SELECT
    COUNT(*) AS total_raw_rows,
    COUNT(DISTINCT order_id) AS unique_order_ids,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders
```

### Q11. How many **raw rows** have timestamps stamped in UTC?

**Answer:** 102,224 rows (30.04%)

_All legacy_pos rows carry ISO-8601 'Z' UTC timestamps (app rows are naive IST). Converting UTC to IST (+05:30) aligns the hourly distribution with app._

```sql
-- Q11: Number of raw rows with timestamps stamped in UTC (ISO-8601 'Z' suffix; all legacy_pos)
SELECT
    COUNT(*) AS total_raw_rows,
    SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) AS utc_raw_rows,
    ROUND(100.0 * SUM(CASE WHEN created_at LIKE '%Z' THEN 1 ELSE 0 END) / COUNT(*), 2) AS utc_share_pct
FROM raw_orders
```

### Q12. Experiment: how many **night orders per assigned user** did the free-delivery group and the control group place since launch, and what is the % lift?

**Answer:** Free delivery: 0.7467 | Control: 0.6501 | Lift: +14.85%

_Free delivery lifted cumulative 8-week night orders per user by 14.85%, but weekly lift declined from +36.6% (W9) to 0.0% (W16), consistent with a possible novelty effect._

```sql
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
ORDER BY experiment_group DESC
```
