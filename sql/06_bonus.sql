-- 06_bonus.sql : do night users order more by day, do they come back, and weekly demand

-- Day orders per customer, 8 weeks before and 8 weeks after launch
CREATE OR REPLACE VIEW night_users_by_day AS
SELECT CASE WHEN night_orders > 0 THEN 'Ordered at night' ELSE 'Never ordered at night' END AS customer_type,
       count(*)              AS customers,
       avg(pre_orders)       AS day_orders_before_launch,
       avg(day_orders)       AS day_orders_after_launch,
       avg(night_orders)     AS night_orders_after_launch
FROM user_outcomes
GROUP BY 1;

-- Of customers whose first night order was in week X, how many order at night in week X+n?
CREATE OR REPLACE VIEW night_retention AS
WITH f AS (SELECT customer_id, min(week_no) AS first_week FROM orders_clean WHERE since_launch AND is_night GROUP BY 1),
     a AS (SELECT DISTINCT customer_id, week_no FROM orders_clean WHERE since_launch AND is_night)
SELECT f.first_week, a.week_no - f.first_week AS weeks_later, count(*) AS active_customers,
       100.0 * count(*) / max(count(*)) OVER (PARTITION BY f.first_week) AS active_pct
FROM f JOIN a USING (customer_id)
GROUP BY f.first_week, a.week_no;

-- Weekly night health: orders, active customers, first-timers
CREATE OR REPLACE VIEW night_weekly AS
WITH f AS (SELECT customer_id, min(week_no) AS first_week FROM orders_clean WHERE since_launch AND is_night GROUP BY 1)
SELECT o.week_no, count(*) AS night_orders,
       count(DISTINCT o.customer_id) AS night_customers,
       count(DISTINCT o.customer_id) FILTER (WHERE f.first_week = o.week_no) AS first_time_night_customers,
       count(*) / count(DISTINCT o.customer_id)::DOUBLE AS orders_per_active_customer
FROM orders_clean o JOIN f USING (customer_id)
WHERE since_launch AND is_night
GROUP BY o.week_no;

-- Daily night orders, the input to the forecast
CREATE OR REPLACE VIEW night_daily AS
SELECT order_date, week_no, city, experiment_group, count(*) AS night_orders
FROM orders_clean
WHERE since_launch AND is_night
GROUP BY ALL;
