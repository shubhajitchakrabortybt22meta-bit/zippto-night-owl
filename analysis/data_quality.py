"""Data quality log: every issue, rows affected, the fix, and what goes wrong if you skip it."""
import duckdb
import pandas as pd


def one(con, sql):
    return con.execute(sql).fetchall()[0]


def issue_log(con):
    raw = one(con, "SELECT count(*) FROM raw_orders")[0]
    dup, exact = one(con, """SELECT count(*) - count(DISTINCT order_id),
        count(*) - (SELECT count(*) FROM (SELECT DISTINCT * EXCLUDE raw_row FROM raw_orders)) FROM raw_orders""")
    # how the two copies of an order differ
    pair = """SELECT order_id, count(DISTINCT created_at_raw) AS t, count(DISTINCT city_raw) AS c, count(DISTINCT ts_ist) AS ist,
                     count(DISTINCT was_utc) AS sys FROM std_orders GROUP BY order_id HAVING count(*) > 1"""
    both_sys, same_ist, city_only = one(con, f"""SELECT count(*) FILTER (WHERE sys = 2), count(*) FILTER (WHERE sys = 2 AND ist = 1),
                     count(*) FILTER (WHERE t = 1 AND c > 1) FROM ({pair})""")
    spell, spell_rows, blanks = one(con, """SELECT count(DISTINCT city_raw), count(*) FILTER (WHERE city_raw <> city),
                     count(*) FILTER (WHERE city_raw <> trim(city_raw)) FROM std_orders""")
    mismatch = one(con, """SELECT count(*) FROM std_orders o JOIN stores s USING (store_id) JOIN riders r USING (rider_id)
                     LEFT JOIN customers c USING (customer_id) WHERE o.city <> s.city OR o.city <> r.city OR (c.city IS NOT NULL AND o.city <> c.city)""")[0]
    utc = one(con, "SELECT count(*) FROM std_orders WHERE was_utc")[0]
    ref_raw = one(con, "SELECT count(*) FROM raw_orders WHERE status = 'REFUNDED'")[0]
    ref, lag_lo, lag_hi, orphan = one(con, """SELECT count(*), min(date_diff('second', p.ts_ist, r.refund_ts_ist)) / 3600, max(date_diff('second', p.ts_ist, r.refund_ts_ist)) / 3600,
                     count(*) FILTER (WHERE p.order_id IS NULL) FROM refunds r LEFT JOIN orders_clean p USING (order_id)""")
    night_ref, night_ref_own = one(con, """SELECT count(*) FILTER (WHERE p.is_night), count(*) FILTER (WHERE p.is_night AND hour(r.refund_ts_ist) < 4)
                     FROM refunds r JOIN orders_clean p USING (order_id)""")
    test_raw, test = one(con, "SELECT (SELECT count(*) FROM std_orders WHERE is_test), (SELECT count(*) FROM dedup_orders WHERE is_test)")
    can_raw, can = one(con, "SELECT (SELECT count(*) FROM std_orders WHERE status = 'CANCELLED'), (SELECT count(*) FROM dedup_orders WHERE status = 'CANCELLED' AND NOT is_test)")
    dedup = one(con, "SELECT count(*) FROM dedup_orders")[0]
    clean = one(con, "SELECT count(*) FROM orders_clean")[0]

    log = pd.DataFrame([
        ("Duplicate orders", dup,
         f"Only {exact:,} are exact copies. {city_only:,} differ in city spelling and {both_sys:,} were logged once by the app (IST) and once by legacy_pos (UTC).",
         "Kept one row per order_id after fixing city and time. SELECT DISTINCT would have left 2,569 copies in." if dup - exact == 2569 else "Kept one row per order_id.",
         f"{raw:,} rows", f"{dedup:,} rows"),
        ("UTC and IST mixed", utc,
         "Every legacy_pos row is in UTC (ends in Z). App rows are in IST.",
         f"Added 5 h 30 min to UTC rows. Proof: {same_ist:,} of {both_sys:,} orders logged by both systems match to the second after the shift.",
         "2 time formats", "1 (IST)"),
        ("City spellings", spell_rows,
         f"{spell} spellings of 4 cities, including {blanks:,} rows with a trailing space.",
         f"Trimmed, lower-cased and mapped to 4 names. Rows that disagree with the store, rider or customer city afterwards: {mismatch}.",
         f"{spell} names", "4 names"),
        ("Refunds as negative rows", ref_raw,
         f"{ref:,} refunds after removing duplicates. Each is stamped exactly {lag_lo:g} hours after its order" + ("" if lag_lo == lag_hi else f" to {lag_hi:g}") + ".",
         f"Moved to a refund column on the parent order (all matched, {orphan} orphans). By its own time, {night_ref_own} of {night_ref:,} night-order refunds would count as night.",
         f"{ref_raw:,} negative rows", "0"),
        ("Test orders", test_raw,
         "Customer C_TEST_QA, order ids starting with T, GMV of Rs 1.",
         f"Removed. That is {test} separate test orders once duplicates are out.", f"{test_raw:,} rows", "0"),
        ("Cancelled orders", can_raw,
         "Not on the brief's list. They never arrived, and the questions ask for delivered orders.",
         f"Removed. That is {can:,} separate orders once duplicates and tests are out.", f"{can_raw:,} rows", "0"),
    ], columns=["issue", "raw_rows_affected", "what_we_found", "fix", "before", "after"])

    steps = pd.DataFrame([
        ("Raw rows", raw, None),
        ("Remove duplicate copies", dedup, dedup - raw),
        ("Remove test orders", dedup - test, -test),
        ("Move refund rows to a column", dedup - test - ref, -ref),
        ("Remove cancelled orders", clean, -can),
    ], columns=["step", "rows_left", "change"])
    steps["change"] = steps["change"].astype("Int64")
    assert dedup - test - ref - can == clean, "row waterfall does not add up"
    return log, steps


def clean_checks(con):
    """Things that could have been wrong and were not."""
    q = {
        "Delivered orders with zero or negative GMV": "SELECT count(*) FROM orders_clean WHERE gmv <= 0",
        "Delivered orders with no delivery time": "SELECT count(*) FROM orders_clean WHERE delivered_minutes IS NULL",
        "Orders from unknown customers, stores or riders": """SELECT count(*) FROM orders_clean o LEFT JOIN customers c USING (customer_id)
              LEFT JOIN stores s USING (store_id) LEFT JOIN riders r USING (rider_id) WHERE c.customer_id IS NULL OR s.store_id IS NULL OR r.rider_id IS NULL""",
        "Orders placed before the customer signed up": "SELECT count(*) FROM orders_clean o JOIN customers c USING (customer_id) WHERE o.order_date < c.signup_date",
        "Night orders before launch": "SELECT count(*) FROM orders_clean WHERE is_night AND NOT since_launch",
        "Night orders from stores not open at night": "SELECT count(*) FROM orders_clean o JOIN stores s USING (store_id) WHERE o.is_night AND NOT s.night_enabled",
        "Orders in the closed hours, 04:00 to 06:00": "SELECT count(*) FROM orders_clean WHERE hour_ist IN (4, 5)",
        "Refunds larger than the order": "SELECT count(*) FROM orders_clean WHERE refund_gmv > gmv + 0.005",
        "Customers in both experiment groups": "SELECT count(*) FROM (SELECT customer_id FROM experiment GROUP BY 1 HAVING count(*) > 1)",
        "Night orders charged the wrong fee for their group": """SELECT count(*) FROM orders_clean WHERE is_night
              AND delivery_fee <> CASE experiment_group WHEN 'free_delivery' THEN 0 ELSE 25 END""",
        "Store-nights with no orders": "SELECT count(*) FROM store_nights WHERE night_orders = 0",
    }
    return pd.DataFrame([(k, one(con, v)[0]) for k, v in q.items()], columns=["check", "rows_found"])


def skip_one_fix(clean_sql, margin_sql):
    """Rebuild everything with one fix left out, to see how far the headline numbers move."""
    variants = {
        "All fixes on": [],
        "Skip the UTC to IST fix": [("+ INTERVAL 330 MINUTE", "")],
        "Skip removing duplicates": [("QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_row) = 1", "")],
        "Remove exact copies only": [("QUALIFY row_number() OVER (PARTITION BY order_id ORDER BY raw_row) = 1",
                                      "QUALIFY row_number() OVER (PARTITION BY order_id, city_raw, created_at_raw ORDER BY raw_row) = 1")],
        "Keep test orders": [("WHERE o.status = 'DELIVERED' AND NOT o.is_test", "WHERE o.status = 'DELIVERED'")],
        "Use the refund's own time": [],
    }
    rows = []
    for name, edits in variants.items():
        sql = clean_sql
        for old, new in edits:
            assert old in sql, f"pattern not found: {old}"
            sql = sql.replace(old, new)
        con = duckdb.connect()
        con.execute(sql)
        con.execute(margin_sql)
        orders, nights, share, margin = one(con, """SELECT (SELECT count(*) FROM orders_clean), count(*) FILTER (WHERE is_night),
                100.0 * count(*) FILTER (WHERE is_night) / count(*),
                (sum(margin_before_store) FILTER (WHERE is_night) - (SELECT sum(night_store_cost) FROM store_nights)) / count(*) FILTER (WHERE is_night)
                FROM order_margin WHERE since_launch""")
        if name == "Use the refund's own time":
            refund = one(con, """SELECT 100.0 * (SELECT sum(refund_gmv) FROM refunds WHERE hour(refund_ts_ist) < 4 AND refund_ts_ist >= TIMESTAMP '2026-09-28')
                                 / (SELECT sum(gmv) FROM orders_clean WHERE is_night AND since_launch)""")[0]
        else:
            refund = one(con, "SELECT 100.0 * sum(refund_gmv) / sum(gmv) FROM orders_clean WHERE is_night AND since_launch")[0]
        rows.append(dict(version=name, delivered_orders=orders, night_orders=nights, night_share_pct=share,
                         night_margin_per_order=margin, night_refund_rate_pct=refund))
        con.close()
    return pd.DataFrame(rows)
