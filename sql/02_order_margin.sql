-- 02_order_margin.sql : contribution margin for every order
-- net revenue  = 22% x (GMV - discount) + delivery fee
-- margin       = net revenue - rider cost for that hour - packaging - night store cost

-- Every night-enabled store x every night since launch, even if it sold nothing.
-- Building it from a calendar (not from orders) is what stops empty nights from vanishing.
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, d.night_date,
       coalesce(n.night_orders, 0) AS night_orders,
       c.night_store_cost
FROM stores s
CROSS JOIN (SELECT unnest(generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY))::DATE AS night_date) d
CROSS JOIN cost_sheet c
LEFT JOIN (SELECT store_id, order_date AS night_date, count(*) AS night_orders
           FROM orders_clean WHERE is_night AND since_launch
           GROUP BY ALL) n
       ON n.store_id = s.store_id AND n.night_date = d.night_date
WHERE s.night_enabled;

CREATE OR REPLACE TABLE order_margin AS
WITH parts AS (
    SELECT o.*,
           c.goods_margin_rate * (o.gmv - o.discount)              AS goods_margin,
           rc.rider_cost,
           c.packaging_cost,
           coalesce(sn.night_store_cost / sn.night_orders, 0)      AS store_cost  -- that store-night's cost, shared by its orders
    FROM orders_clean o
    CROSS JOIN cost_sheet c
    JOIN rider_cost rc ON rc.hour_ist = o.hour_ist
    LEFT JOIN store_nights sn
           ON o.is_night AND sn.store_id = o.store_id AND sn.night_date = o.order_date
)
SELECT *,
       goods_margin + delivery_fee                                              AS net_revenue,
       goods_margin + delivery_fee - rider_cost - packaging_cost                AS margin_before_store,
       goods_margin + delivery_fee - rider_cost - packaging_cost - store_cost   AS contribution_margin
FROM parts;
