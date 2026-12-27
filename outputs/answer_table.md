# Answer table: the 12 business questions

Every query runs on the tables built by `sql/01_clean.sql` and `sql/02_order_margin.sql`.

| # | Question | Answer |
|---|---|---|
| 1 | How many delivered orders are there after cleaning (all 16 weeks)? | **316,981** |
| 2 | What is the net GMV (GMV minus refunds) by city since launch? Rank the cities. | **1. Bengaluru ₹32,123,772 (₹3.21 crore); 2. Mumbai ₹29,164,027 (₹2.92 crore); 3. Gurugram ₹17,017,373 (₹1.70 crore); 4. Hyderabad ₹16,815,853 (₹1.68 crore)** |
| 3 | What share of orders since launch are night orders (%)? | **16.89% (29,343 of 173,726)** |
| 4 | What is the average order value (GMV) of night orders and of day orders since launch? | **Night ₹475.08; Day ₹575.30** |
| 5 | What is the on-time % (delivered within the promised minutes) for night and for day orders since launch? | **Night 80.31%; Day 66.58%** |
| 6 | What is the contribution margin per order for night and for day orders since launch (including store-nights with no orders)? | **Night -₹21.52; Day +₹97.17** |
| 7 | Which city has the most negative contribution margin per night order? | **Hyderabad, -₹52.14 per night order** |
| 8 | Night repeat rate: of customers with at least one night order since launch, what % placed 2 or more? | **85.72% (7,687 of 8,968 customers)** |
| 9 | What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch? | **Night 2.72%; Day 1.81%** |
| 10 | How many duplicate order rows did you remove? | **3,702** |
| 11 | How many raw rows have timestamps stamped in UTC? | **102,224** |
| 12 | Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift? | **Free delivery 0.7467; control 0.6501; lift +14.85%** |

## The query behind each answer

**Q1. How many delivered orders are there after cleaning (all 16 weeks)?**

Answer: 316,981

```sql
SELECT count(*) AS delivered_orders
FROM orders_clean;
```

**Q2. What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.**

Answer: 1. Bengaluru ₹32,123,772 (₹3.21 crore); 2. Mumbai ₹29,164,027 (₹2.92 crore); 3. Gurugram ₹17,017,373 (₹1.70 crore); 4. Hyderabad ₹16,815,853 (₹1.68 crore)

```sql
SELECT rank() OVER (ORDER BY sum(gmv - refund_gmv) DESC) AS city_rank,
       city,
       round(sum(gmv), 2)              AS gmv,
       round(sum(refund_gmv), 2)       AS refunds,
       round(sum(gmv - refund_gmv), 2) AS net_gmv
FROM orders_clean
WHERE since_launch
GROUP BY city
ORDER BY net_gmv DESC;
```

**Q3. What share of orders since launch are night orders (%)?**

Answer: 16.89% (29,343 of 173,726)

```sql
SELECT count(*) FILTER (WHERE is_night)                              AS night_orders,
       count(*)                                                      AS all_orders,
       round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2) AS night_share_pct
FROM orders_clean
WHERE since_launch;
```

**Q4. What is the average order value (GMV) of night orders and of day orders since launch?**

Answer: Night ₹475.08; Day ₹575.30

```sql
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       count(*)           AS orders,
       round(avg(gmv), 2) AS avg_order_value
FROM orders_clean
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

**Q5. What is the on-time % (delivered within the promised minutes) for night and for day orders since launch?**

Answer: Night 80.31%; Day 66.58%

```sql
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       round(100.0 * count(*) FILTER (WHERE delivered_minutes <= promised_minutes)
             / count(*), 2) AS on_time_pct
FROM orders_clean
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

**Q6. What is the contribution margin per order for night and for day orders since launch (including store-nights with no orders)?**

Answer: Night -₹21.52; Day +₹97.17

```sql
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
```

**Q7. Which city has the most negative contribution margin per night order?**

Answer: Hyderabad, -₹52.14 per night order

```sql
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
```

**Q8. Night repeat rate: of customers with at least one night order since launch, what % placed 2 or more?**

Answer: 85.72% (7,687 of 8,968 customers)

```sql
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
```

**Q9. What is the refund rate (refunded GMV as % of GMV) for night and for day orders since launch?**

Answer: Night 2.72%; Day 1.81%

```sql
SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
       round(sum(gmv), 2)                           AS gmv,
       round(sum(refund_gmv), 2)                    AS refunded_gmv,
       round(100.0 * sum(refund_gmv) / sum(gmv), 2) AS refund_rate_pct
FROM orders_clean          -- refund_gmv sits on the original order, so the order's time decides
WHERE since_launch
GROUP BY is_night
ORDER BY is_night DESC;
```

**Q10. How many duplicate order rows did you remove?**

Answer: 3,702

```sql
SELECT count(*)                            AS raw_rows,
       count(DISTINCT order_id)            AS distinct_order_ids,
       count(*) - count(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;
```

**Q11. How many raw rows have timestamps stamped in UTC?**

Answer: 102,224

```sql
SELECT count(*) AS utc_rows
FROM raw_orders
WHERE created_at LIKE '%Z';
```

**Q12. Experiment: how many night orders per assigned user did the free-delivery group and the control group place since launch, and what is the % lift?**

Answer: Free delivery 0.7467; control 0.6501; lift +14.85%

```sql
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
```
