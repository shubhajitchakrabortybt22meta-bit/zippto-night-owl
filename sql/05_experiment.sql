-- 05_experiment.sql : one row per assigned customer, before and after launch
-- Everyone who was assigned is kept, including the ~79% who never ordered at night.
-- Dropping them would break the randomisation.

CREATE OR REPLACE TABLE user_outcomes AS
SELECT
    e.customer_id, e.experiment_group, c.city,
    date_diff('day', c.signup_date, DATE '2026-09-28')                                AS tenure_days,
    -- before launch (used to check the split was fair)
    count(m.order_id) FILTER (WHERE NOT m.since_launch)                               AS pre_orders,
    coalesce(sum(m.gmv) FILTER (WHERE NOT m.since_launch), 0)                         AS pre_gmv,
    coalesce(sum(m.discount) FILTER (WHERE NOT m.since_launch), 0)                    AS pre_discount,
    coalesce(sum(m.refund_gmv) FILTER (WHERE NOT m.since_launch), 0)                  AS pre_refund,
    coalesce(sum(m.contribution_margin) FILTER (WHERE NOT m.since_launch), 0)         AS pre_margin,
    -- nights since launch
    count(m.order_id) FILTER (WHERE m.since_launch AND m.is_night)                    AS night_orders,
    coalesce(sum(m.gmv) FILTER (WHERE m.since_launch AND m.is_night), 0)              AS night_gmv,
    coalesce(sum(m.margin_before_store) FILTER (WHERE m.since_launch AND m.is_night), 0) AS night_margin,  -- before the fixed store cost
    coalesce(sum(m.contribution_margin) FILTER (WHERE m.since_launch AND m.is_night), 0) AS night_margin_full,
    -- days since launch
    count(m.order_id) FILTER (WHERE m.since_launch AND NOT m.is_night)                AS day_orders,
    coalesce(sum(m.gmv) FILTER (WHERE m.since_launch AND NOT m.is_night), 0)          AS day_gmv,
    coalesce(sum(m.contribution_margin) FILTER (WHERE m.since_launch AND NOT m.is_night), 0) AS day_margin
FROM experiment e
JOIN customers c USING (customer_id)
LEFT JOIN order_margin m ON m.customer_id = e.customer_id
GROUP BY ALL;

-- Night orders per assigned customer, per week (zeros kept)
CREATE OR REPLACE TABLE user_week AS
SELECT u.customer_id, u.experiment_group, w.week_no,
       coalesce(n.night_orders, 0) AS night_orders,
       coalesce(n.night_margin, 0) AS night_margin
FROM user_outcomes u
CROSS JOIN (SELECT unnest(generate_series(9, 16))::INT AS week_no) w
LEFT JOIN (SELECT customer_id, week_no, count(*) AS night_orders, sum(margin_before_store) AS night_margin
           FROM order_margin WHERE since_launch AND is_night GROUP BY ALL) n
       ON n.customer_id = u.customer_id AND n.week_no = w.week_no;

-- Did free delivery bring in more night customers, or the same ones sooner?
CREATE OR REPLACE VIEW cumulative_triers AS
WITH first_night AS (
    SELECT customer_id, experiment_group, min(week_no) AS first_week
    FROM orders_clean WHERE since_launch AND is_night GROUP BY ALL
), users AS (SELECT experiment_group, count(*) AS users FROM experiment GROUP BY 1)
SELECT w.week_no, u.experiment_group,
       100.0 * count(f.customer_id) / any_value(u.users) AS tried_night_pct
FROM (SELECT unnest(generate_series(9, 16))::INT AS week_no) w
CROSS JOIN users u
LEFT JOIN first_night f ON f.experiment_group = u.experiment_group AND f.first_week <= w.week_no
GROUP BY ALL;
