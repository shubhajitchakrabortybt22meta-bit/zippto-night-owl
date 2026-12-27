-- 04_unit_economics.sql : where the margin comes from and where it goes

-- Average rupees per order, step by step, night against day (since launch)
CREATE OR REPLACE VIEW ue_steps AS
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       count(*)                  AS orders,
       avg(gmv)                  AS gmv,
       avg(discount)             AS discount,
       avg(goods_margin)         AS goods_margin,        -- 22% of (GMV - discount)
       avg(delivery_fee)         AS delivery_fee,
       avg(net_revenue)          AS net_revenue,
       avg(rider_cost)           AS rider_cost,
       avg(packaging_cost)       AS packaging_cost,
       avg(margin_before_store)  AS margin_before_store,
       avg(store_cost)           AS store_cost,
       avg(contribution_margin)  AS contribution_margin,
       sum(contribution_margin)  AS total_margin,
       avg(refund_gmv)           AS refund_gmv
FROM order_margin
WHERE since_launch
GROUP BY is_night;

-- Margin per order by hour band and city (since launch)
CREATE OR REPLACE VIEW ue_band_city AS
SELECT hour_band, coalesce(city, 'All cities') AS city,
       count(*)                 AS orders,
       avg(gmv)                 AS aov,
       avg(net_revenue)         AS net_revenue,
       avg(rider_cost)          AS rider_cost,
       avg(store_cost)          AS store_cost,
       avg(contribution_margin) AS contribution_margin
FROM order_margin
WHERE since_launch
GROUP BY GROUPING SETS ((hour_band, city), (hour_band));

-- Each city's nights: how many orders a store gets and how many it needs to break even
CREATE OR REPLACE VIEW ue_city_night AS
WITH o AS (
    SELECT city, count(*) AS night_orders, avg(margin_before_store) AS margin_before_store
    FROM order_margin WHERE since_launch AND is_night GROUP BY city
), s AS (
    SELECT city, count(*) AS store_nights, sum(night_store_cost) AS store_cost, any_value(night_store_cost) AS unit_cost
    FROM store_nights GROUP BY city
)
SELECT city, night_orders, store_nights,
       night_orders / store_nights                        AS orders_per_store_night,
       margin_before_store,
       store_cost / night_orders                          AS store_cost_per_order,
       margin_before_store - store_cost / night_orders    AS contribution_margin,
       unit_cost / margin_before_store                    AS breakeven_orders_per_store_night,
       night_orders * margin_before_store - store_cost    AS total_margin
FROM o JOIN s USING (city);

-- Same view for each of the 16 night stores
CREATE OR REPLACE VIEW ue_store_night AS
WITH s AS (SELECT store_id, city, count(*) AS nights, sum(night_store_cost) AS store_cost FROM store_nights GROUP BY ALL)
SELECT s.city, s.store_id, count(*) AS night_orders,
       count(*) / any_value(s.nights)                               AS orders_per_night,
       avg(m.margin_before_store)                                   AS margin_before_store,
       avg(m.margin_before_store) - any_value(s.store_cost) / count(*) AS contribution_margin
FROM order_margin m JOIN s USING (store_id)
WHERE m.since_launch AND m.is_night
GROUP BY s.city, s.store_id;

-- Night hours. The cost sheet gives one cost per store-night, so splitting it equally over
-- the 4 hours is an assumption, shown only to see which hours carry the night.
CREATE OR REPLACE VIEW ue_hour_night AS
SELECT hour_ist, count(*) AS orders,
       count(*) / (SELECT count(*) FROM store_nights)              AS orders_per_store_hour,
       avg(contribution_margin)                                    AS contribution_margin,
       avg(margin_before_store)                                    AS margin_before_store,
       (SELECT sum(night_store_cost) FROM store_nights) / 4 / count(*) AS store_cost_if_split_by_hour,
       avg(margin_before_store) - (SELECT sum(night_store_cost) FROM store_nights) / 4 / count(*) AS margin_if_split_by_hour
FROM order_margin
WHERE since_launch AND is_night
GROUP BY hour_ist;

-- Could fewer night stores carry the same orders? The data can say two things about it.
-- (1) Are deliveries later on nights when a store is busier?
CREATE OR REPLACE VIEW ue_busy_nights AS
WITH n AS (SELECT store_id, order_date, count(*) AS orders, count(*) FILTER (WHERE on_time) AS on_time
           FROM orders_clean WHERE since_launch AND is_night GROUP BY ALL)
SELECT CASE WHEN orders <= 20 THEN '1. up to 20' WHEN orders <= 30 THEN '2. 21 to 30' WHEN orders <= 40 THEN '3. 31 to 40'
            WHEN orders <= 50 THEN '4. 41 to 50' ELSE '5. more than 50' END AS orders_that_night,
       count(*) AS store_nights, sum(orders) AS orders, max(orders) AS busiest_night,
       100.0 * sum(on_time) / sum(orders) AS on_time_pct
FROM n GROUP BY 1;

-- (2) Is a customer tied to one store, or already served by several?
CREATE OR REPLACE VIEW ue_stores_per_customer AS
SELECT count(*) AS customers_with_3_plus_night_orders,
       100.0 * avg((stores >= 2)::INT) AS served_by_2_plus_stores_pct
FROM (SELECT customer_id, count(DISTINCT store_id) AS stores
      FROM orders_clean WHERE since_launch AND is_night GROUP BY 1 HAVING count(*) >= 3);
