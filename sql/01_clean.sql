-- 01_clean.sql : raw export -> clean, delivered orders in IST
-- Nothing is deleted from raw_orders, so every count in the report can be traced back.

-- ---------------------------------------------------------------- raw tables
CREATE OR REPLACE TABLE raw_orders AS
SELECT row_number() OVER () AS raw_row, *
FROM read_csv('data/raw/orders.csv.gz', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stores AS
SELECT store_id, city, night_enabled::BOOLEAN AS night_enabled
FROM read_csv('data/raw/stores.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE riders AS
SELECT rider_id, city
FROM read_csv('data/raw/riders.csv', header = true, all_varchar = true);

-- Dates in these two files can arrive as 28-09-2026 or 2026-09-28. Both are handled.
CREATE OR REPLACE TABLE customers AS
SELECT customer_id, city,
       coalesce(try_strptime(signup_date, '%d-%m-%Y'),
                try_strptime(signup_date, '%Y-%m-%d'))::DATE AS signup_date
FROM read_csv('data/raw/customers.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE experiment AS
SELECT customer_id, experiment_group,
       coalesce(try_strptime(assigned_at, '%d-%m-%Y'),
                try_strptime(assigned_at, '%Y-%m-%d'))::DATE AS assigned_at
FROM read_csv('data/raw/experiment_assignment.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE rider_cost AS
SELECT hour::INT AS hour_ist, rider_cost_per_order::DOUBLE AS rider_cost
FROM read_csv('data/raw/cost_rider_by_hour.csv', header = true, all_varchar = true);

CREATE OR REPLACE TABLE cost_sheet AS
SELECT gross_margin_on_goods::DOUBLE                      AS goods_margin_rate,
       packaging_cost_per_order::DOUBLE                   AS packaging_cost,
       night_store_cost_per_store_per_night_inr::DOUBLE   AS night_store_cost
FROM read_json('data/raw/cost_sheet.json');

-- ---------------------------------------------------------------- step 1: standardise
-- One row in, one row out. Fixes city spellings and puts every timestamp in IST.
CREATE OR REPLACE TABLE std_orders AS
SELECT
    raw_row,
    order_id,
    replace(order_id, '-R', '')            AS parent_order_id,   -- refund rows are <order_id>-R
    customer_id, store_id, rider_id,
    city                                   AS city_raw,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
    END                                    AS city,
    created_at                             AS created_at_raw,
    right(created_at, 1) = 'Z'             AS was_utc,           -- all legacy_pos rows end in Z
    CASE WHEN right(created_at, 1) = 'Z'
         THEN strptime(created_at, '%Y-%m-%dT%H:%M:%SZ') + INTERVAL 330 MINUTE   -- UTC + 5:30
         ELSE strptime(created_at, '%Y-%m-%d %H:%M:%S')
    END                                    AS ts_ist,
    source_system, status,
    gmv::DOUBLE                            AS gmv,
    discount::DOUBLE                       AS discount,
    delivery_fee::DOUBLE                   AS delivery_fee,
    nullif(promo_code, '')                 AS promo_code,
    promised_minutes::INT                  AS promised_minutes,
    try_cast(delivered_minutes AS DOUBLE)  AS delivered_minutes,
    is_test = 'True'                       AS is_test
FROM raw_orders;

-- ---------------------------------------------------------------- step 2: one row per order_id
-- Copies of an order often carry a different city spelling or the other time format,
-- so SELECT DISTINCT misses most of them. order_id is the only safe key.
CREATE OR REPLACE TABLE dedup_orders AS
SELECT * FROM std_orders
QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_row) = 1;

-- ---------------------------------------------------------------- step 3: refunds become a column
-- Refund rows are stamped 6 hours after the order, so their own time puts them in the
-- wrong part of the day. We attach each refund to its parent order and use the order's time.
CREATE OR REPLACE TABLE refunds AS
SELECT parent_order_id AS order_id, -gmv AS refund_gmv, ts_ist AS refund_ts_ist
FROM dedup_orders
WHERE status = 'REFUNDED' AND NOT is_test;

-- ---------------------------------------------------------------- step 4: delivered, real orders only
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.rider_id, o.city, o.ts_ist,
    o.ts_ist::DATE                                               AS order_date,
    hour(o.ts_ist)                                               AS hour_ist,
    hour(o.ts_ist) < 4                                           AS is_night,       -- 00:00 to 03:59
    o.ts_ist >= TIMESTAMP '2026-09-28 00:00:00'                  AS since_launch,
    date_diff('day', DATE '2026-08-03', o.ts_ist::DATE) // 7 + 1 AS week_no,        -- 1 to 16, launch = 9
    CASE WHEN hour(o.ts_ist) < 4  THEN '00-04 Night'
         WHEN hour(o.ts_ist) < 6  THEN '04-06 Closed'
         WHEN hour(o.ts_ist) < 10 THEN '06-10 Morning'
         WHEN hour(o.ts_ist) < 14 THEN '10-14 Midday'
         WHEN hour(o.ts_ist) < 18 THEN '14-18 Afternoon'
         WHEN hour(o.ts_ist) < 22 THEN '18-22 Evening'
         ELSE '22-24 Late evening' END                           AS hour_band,
    o.gmv, o.discount, o.delivery_fee, o.promo_code,
    coalesce(r.refund_gmv, 0)                                    AS refund_gmv,
    o.promised_minutes, o.delivered_minutes,
    o.delivered_minutes <= o.promised_minutes                    AS on_time,
    e.experiment_group
FROM dedup_orders o
LEFT JOIN refunds r    ON r.order_id = o.order_id
LEFT JOIN experiment e ON e.customer_id = o.customer_id
WHERE o.status = 'DELIVERED' AND NOT o.is_test;
