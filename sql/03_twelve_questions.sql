-- 03_twelve_questions.sql : one query per business question.
-- Night = 00:00 to 03:59 IST. Since launch = orders on or after 28 Sep 2026, 00:00 IST.
-- run_all.py runs each block below and writes outputs/answer_table.csv

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT count(*) AS delivered_orders
FROM orders_clean;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT rank() OVER (ORDER BY sum(gmv - refund_gmv) DESC) AS city_rank,
       city,
       round(sum(gmv), 2)              AS gmv,
       round(sum(refund_gmv), 2)       AS refunds,
       round(sum(gmv - refund_gmv), 2) AS net_gmv
FROM orders_clean
WHERE since_launch
GROUP BY city
ORDER BY net_gmv DESC;

-- Q3: What share of orders since launch are night orders (%)?
SELECT count(*) FILTER (WHERE is_night)                              AS night_orders,
       count(*)                                                      AS all_orders,
       round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2) AS night_share_pct
FROM orders_clean
WHERE since_launch;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       count(*)           AS orders,
       round(avg(gmv), 2) AS avg_order_value
FROM orders_clean
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Q5: What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       round(100.0 * count(*) FILTER (WHERE delivered_minutes <= promised_minutes)
             / count(*), 2) AS on_time_pct
FROM orders_clean
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Q6: What is the contribution margin per order for night and for day orders since launch (including store-nights with no orders)?
WITH orders AS (
    SELECT is_night, count(*) AS orders, sum(margin_before_store) AS margin_before_store
    FROM order_margin
    WHERE since_launch
    GROUP BY is_night
), store AS (
    SELECT sum(night_store_cost) AS night_store_cost   -- 16 stores x 56 nights, sold or not
    FROM store_nights
)
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       orders,
       round(margin_before_store / orders, 2)          AS margin_before_store_cost,
       round(is_night::INT * night_store_cost / orders, 2) AS night_store_cost_per_order,
       round((margin_before_store - is_night::INT * night_store_cost) / orders, 2)
                                                       AS contribution_margin_per_order
FROM orders CROSS JOIN store          -- is_night::INT is 1 at night, 0 by day
ORDER BY is_night DESC;

-- Q7: Which city has the most negative contribution margin per night order?
WITH orders AS (
    SELECT city, count(*) AS night_orders, sum(margin_before_store) AS margin_before_store
    FROM order_margin
    WHERE since_launch AND is_night
    GROUP BY city
), store AS (
    SELECT city, sum(night_store_cost) AS night_store_cost
    FROM store_nights
    GROUP BY city
)
SELECT city, night_orders,
       round((margin_before_store - night_store_cost) / night_orders, 2)
           AS contribution_margin_per_night_order
FROM orders JOIN store USING (city)
ORDER BY contribution_margin_per_night_order;

-- Q8: Night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?
WITH per_customer AS (
    SELECT customer_id, count(*) AS night_orders
    FROM orders_clean
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT count(*)                                  AS night_customers,
       count(*) FILTER (WHERE night_orders >= 2) AS repeat_customers,
       round(100.0 * count(*) FILTER (WHERE night_orders >= 2) / count(*), 2)
           AS night_repeat_rate_pct
FROM per_customer;

-- Q9: What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       round(sum(gmv), 2)                           AS gmv,
       round(sum(refund_gmv), 2)                    AS refunded_gmv,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS refund_rate_pct
FROM orders_clean          -- refund_gmv sits on the original order, so the order's time decides
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;

-- Q10: How many duplicate order rows did you remove?
SELECT count(*)                            AS raw_rows,
       count(DISTINCT order_id)            AS distinct_order_ids,
       count(*) - count(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT count(*) AS utc_rows
FROM raw_orders
WHERE created_at LIKE '%Z';

-- Q12: Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?
WITH assigned AS (
    SELECT experiment_group, count(*) AS assigned_users
    FROM experiment
    GROUP BY experiment_group
), ordered AS (
    SELECT experiment_group, count(*) AS night_orders
    FROM orders_clean
    WHERE since_launch AND is_night
    GROUP BY experiment_group
), rate AS (
    SELECT experiment_group, assigned_users, night_orders,
           night_orders / assigned_users::DOUBLE AS orders_per_user
    FROM assigned JOIN ordered USING (experiment_group)
)
SELECT experiment_group, assigned_users, night_orders,
       round(orders_per_user, 4) AS night_orders_per_assigned_user,
       round(100 * (orders_per_user / (SELECT orders_per_user FROM rate
                                       WHERE experiment_group = 'control') - 1), 2)
           AS lift_vs_control_pct
FROM rate
ORDER BY experiment_group DESC;
