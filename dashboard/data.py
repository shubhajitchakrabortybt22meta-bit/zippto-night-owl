"""Data access for the dashboard. One table of clean orders, one set of metric definitions."""
from pathlib import Path

import duckdb
import pandas as pd
import streamlit as st

from analysis import experiment as ex

ROOT = Path(__file__).resolve().parents[1]
CITIES = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
BANDS = ["00-04 Night", "06-10 Morning", "10-14 Midday", "14-18 Afternoon", "18-22 Evening", "22-24 Late evening"]
GROUPS = {"Everyone": None, "Free delivery": "free_delivery", "Control (₹25 fee)": "control"}
PART = "CASE WHEN is_night THEN 'Night' ELSE 'Day' END"

# Every number on the dashboard comes from these definitions.
METRICS = {
    "Margin per order": dict(sql="avg(contribution_margin)", fmt="rs2"),
    "Orders":           dict(sql="count(*)", fmt="int"),
    "GMV":              dict(sql="sum(gmv)", fmt="rs"),
    "AOV":              dict(sql="avg(gmv)", fmt="rs2"),
    "Repeat rate":      dict(sql=None, fmt="pct"),       # needs a per-customer step, see measure()
    "On-time":          dict(sql="100.0 * avg(on_time::INT)", fmt="pct"),
}


@st.cache_resource(show_spinner="Loading orders")
def connection():
    con = duckdb.connect()
    clean = ROOT / "data" / "clean"
    for table in ["orders_clean", "customers", "stores"]:
        con.execute(f"CREATE TABLE {table} AS SELECT * FROM read_parquet('{(clean / (table + '.parquet')).as_posix()}')")
    con.execute("ALTER TABLE orders_clean RENAME TO orders")
    con.execute("SET enable_external_access = false")    # from here on no query can touch files or the network
    con.execute("SET lock_configuration = true")
    return con


def fetch(sql):
    return connection().cursor().execute(sql).df()


@st.cache_data(show_spinner=False, max_entries=500)
def query(sql):
    """fetch() with a memory. For small results only: customer-level tables go through fetch()."""
    return fetch(sql)


@st.cache_data(show_spinner=False)
def output(name):
    """A results file written by run_all.py"""
    return pd.read_csv(ROOT / "outputs" / name)


# ---------------------------------------------------------------- formatting
def fmt(value, kind):
    if value is None or pd.isna(value):
        return "n/a"
    sign, v = ("−" if value < 0 else ""), abs(value)
    if kind == "rs":
        if v >= 1e7:
            return f"{sign}₹{v / 1e7:.2f} crore"
        if v >= 1e5:
            return f"{sign}₹{v / 1e5:.2f} lakh"
        return f"{sign}₹{v:,.0f}"
    return {"rs2": f"{sign}₹{v:,.2f}", "int": f"{sign}{v:,.0f}", "pct": f"{sign}{v:.1f}%", "num": f"{sign}{v:,.2f}", "num1": f"{sign}{v:,.1f}"}[kind]


# ---------------------------------------------------------------- filters to SQL
def quote(values):
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values)


def where(f, *extra):
    """f = dict(cities, bands, weeks, group). Empty means no filter."""
    parts = [f"week_no BETWEEN {f['weeks'][0]} AND {f['weeks'][1]}"]
    if f["cities"]:
        parts.append(f"city IN ({quote(f['cities'])})")
    if f["bands"]:
        parts.append(f"hour_band IN ({quote(f['bands'])})")
    if f["group"]:
        parts.append(f"experiment_group = '{f['group']}'")
    return "WHERE " + " AND ".join(parts + [e for e in extra if e])


def measure(metric, by, clause):
    """One metric, grouped by any list of columns or expressions given as {alias: sql}."""
    cols = ", ".join(f"{sql} AS {alias}" for alias, sql in by.items())
    lead = cols + ", " if cols else ""
    if metric == "Repeat rate":   # customers with 2+ orders inside each group, as % of its customers
        names = ", ".join(by) + ", " if by else ""
        return query(f"""SELECT {names}100.0 * avg((n >= 2)::INT) AS value, sum(n) AS orders
                         FROM (SELECT {lead}customer_id, count(*) AS n FROM orders {clause} GROUP BY ALL) GROUP BY ALL ORDER BY ALL""")
    return query(f"SELECT {lead}{METRICS[metric]['sql']} AS value, count(*) AS orders FROM orders {clause} GROUP BY ALL ORDER BY ALL")


def weekly(metric, clause, weeks):
    """Weekly trend. Repeat rate is cumulative, so its last point equals the headline tile."""
    if metric != "Repeat rate":
        return measure(metric, {"week_no": "week_no", "part": PART}, clause)
    return query(f"""
        WITH r AS (SELECT {PART} AS part, week_no, row_number() OVER (PARTITION BY is_night, customer_id ORDER BY ts_ist, order_id) AS rn
                   FROM orders {clause})
        SELECT w.week_no, r.part,
               100.0 * count(*) FILTER (WHERE rn = 2) / count(*) FILTER (WHERE rn = 1) AS value, count(*) AS orders
        FROM (SELECT unnest(generate_series({weeks[0]}, {weeks[1]}))::INT AS week_no) w JOIN r ON r.week_no <= w.week_no
        GROUP BY ALL ORDER BY ALL""")


def summary_table(by_alias, by_sql, clause):
    """The table under each drill-down level: all headline metrics side by side."""
    return query(f"""
        WITH s AS (SELECT {by_sql} AS {by_alias}, * FROM orders {clause}),
             c AS (SELECT {by_alias}, 100.0 * avg((n >= 2)::INT) AS repeat_rate
                   FROM (SELECT {by_alias}, customer_id, count(*) AS n FROM s GROUP BY ALL) GROUP BY ALL)
        SELECT s.{by_alias}, count(*) AS orders, 100.0 * avg(is_night::INT) AS night_share, sum(gmv) AS gmv, avg(gmv) AS aov,
               avg(contribution_margin) FILTER (WHERE is_night) AS night_margin,
               avg(contribution_margin) FILTER (WHERE NOT is_night) AS day_margin,
               any_value(c.repeat_rate) AS repeat_rate, 100.0 * avg(on_time::INT) AS on_time,
               100.0 * sum(refund_gmv) / sum(gmv) AS refund_rate
        FROM s JOIN c ON c.{by_alias} = s.{by_alias}
        GROUP BY s.{by_alias} ORDER BY s.{by_alias}""")


def experiment_users(cities, weeks):
    """One row per assigned customer for the chosen cities and weeks. Zeros are kept."""
    city = f"WHERE c.city IN ({quote(cities)})" if cities else ""
    inside = f"o.week_no BETWEEN {weeks[0]} AND {weeks[1]}"
    night, day = f"FILTER (WHERE o.is_night AND {inside})", f"FILTER (WHERE NOT o.is_night AND o.since_launch AND {inside})"
    return fetch(f"""
        SELECT c.customer_id, c.experiment_group, c.city,
               count(o.order_id) {night} AS night_orders,
               coalesce(sum(o.gmv) {night}, 0) AS night_gmv,
               coalesce(sum(o.margin_before_store) {night}, 0) AS night_margin,
               coalesce(sum(o.contribution_margin) {night}, 0) AS night_margin_full,
               count(o.order_id) {day} AS day_orders,
               coalesce(sum(o.contribution_margin) {day}, 0) AS day_margin
        FROM customers c LEFT JOIN orders o USING (customer_id) {city} GROUP BY ALL""")


def experiment_weeks(cities):
    city = f"WHERE c.city IN ({quote(cities)})" if cities else ""
    return fetch(f"""
        SELECT c.customer_id, c.experiment_group, w.week_no, coalesce(n.night_orders, 0) AS night_orders, coalesce(n.night_margin, 0) AS night_margin
        FROM customers c CROSS JOIN (SELECT unnest(generate_series(9, 16))::INT AS week_no) w
        LEFT JOIN (SELECT customer_id, week_no, count(*) AS night_orders, sum(margin_before_store) AS night_margin
                   FROM orders WHERE is_night GROUP BY ALL) n ON n.customer_id = c.customer_id AND n.week_no = w.week_no {city}""")


@st.cache_data(show_spinner="Comparing the two groups", max_entries=60)
def experiment_results(cities, weeks):
    """Everything the experiment page shows. Only the small summaries stay in memory, not the customer rows."""
    users = experiment_users(cities, weeks)
    by_week = experiment_weeks(cities)
    first = by_week[by_week.night_orders > 0].groupby("customer_id").week_no.min().rename("first_week")
    who = users[["customer_id", "experiment_group"]].merge(first, left_on="customer_id", right_index=True, how="left")
    tried = pd.DataFrame([dict(week_no=w, experiment_group=g, tried=100 * (d.first_week <= w).mean())
                          for w in range(9, 17) for g, d in who.groupby("experiment_group")])
    return ex.effects(users), ex.payback(users), ex.weekly_lift(by_week), tried
