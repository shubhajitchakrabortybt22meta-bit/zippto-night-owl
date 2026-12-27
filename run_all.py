"""Rebuild every number in this project from the raw files.

    pip install -r requirements-analysis.txt
    python run_all.py            (well under a minute)

Order of work: clean -> margin -> 12 questions -> unit economics -> experiment -> bonus.
Results go to outputs/ as CSV. The dashboard and the report read those files, nothing is typed by hand.
"""
import json
import os
import re
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

from analysis import data_quality, experiment, forecast

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
sys.stdout.reconfigure(encoding="utf-8")      # so the rupee sign prints in every terminal
OUT, CLEAN = ROOT / "outputs", ROOT / "data" / "clean"
OUT.mkdir(exist_ok=True)
CLEAN.mkdir(parents=True, exist_ok=True)


def sql(name):
    return (ROOT / "sql" / name).read_text(encoding="utf-8")


def save(df, name, digits=6):
    df.round(digits).to_csv(OUT / name, index=False)
    return df


# ---------------------------------------------------------------- the 12 questions
def crore(x):
    return f"₹{x:,.0f} (₹{x / 1e7:.2f} crore)"


def read_answer(q, d):
    """Turn a query result into one readable line. d is the result table."""
    r = d.to_dict("records")
    by = {x.get("part_of_day"): x for x in r}
    return {
        1: lambda: f"{r[0]['delivered_orders']:,}",
        2: lambda: "; ".join(f"{x['city_rank']}. {x['city']} {crore(x['net_gmv'])}" for x in r),
        3: lambda: f"{r[0]['night_share_pct']:.2f}% ({r[0]['night_orders']:,} of {r[0]['all_orders']:,})",
        4: lambda: f"Night ₹{by['Night']['avg_order_value']:.2f}; Day ₹{by['Day']['avg_order_value']:.2f}",
        5: lambda: f"Night {by['Night']['on_time_pct']:.2f}%; Day {by['Day']['on_time_pct']:.2f}%",
        6: lambda: f"Night -₹{abs(by['Night']['contribution_margin_per_order']):.2f}; Day +₹{by['Day']['contribution_margin_per_order']:.2f}",
        7: lambda: f"{r[0]['city']}, -₹{abs(r[0]['contribution_margin_per_night_order']):.2f} per night order",
        8: lambda: f"{r[0]['night_repeat_rate_pct']:.2f}% ({r[0]['repeat_customers']:,} of {r[0]['night_customers']:,} customers)",
        9: lambda: f"Night {by['Night']['refund_rate_pct']:.2f}%; Day {by['Day']['refund_rate_pct']:.2f}%",
        10: lambda: f"{r[0]['duplicate_rows_removed']:,}",
        11: lambda: f"{r[0]['utc_rows']:,}",
        12: lambda: (f"Free delivery {r[0]['night_orders_per_assigned_user']:.4f}; control {r[1]['night_orders_per_assigned_user']:.4f}; "
                     f"lift +{r[0]['lift_vs_control_pct']:.2f}%"),
    }[q]()


def twelve_questions(con):
    rows = []
    for m in re.finditer(r"^-- Q(\d+): (.*?)\n(.*?)(?=^-- Q\d+:|\Z)", sql("03_twelve_questions.sql"), flags=re.S | re.M):
        q, question, query = int(m[1]), m[2].strip(), m[3].strip()
        rows.append(dict(q=q, question=question, answer=read_answer(q, con.execute(query).df()), query=query))
    table = pd.DataFrame(rows)
    assert len(table) == 12
    table.to_csv(OUT / "answer_table.csv", index=False, encoding="utf-8-sig")
    lines = ["# Answer table: the 12 business questions", "",
             "Every query runs on the tables built by `sql/01_clean.sql` and `sql/02_order_margin.sql`.", "",
             "| # | Question | Answer |", "|---|---|---|"]
    lines += [f"| {r.q} | {r.question} | **{r.answer}** |" for r in table.itertuples()]
    lines += ["", "## The query behind each answer", ""]
    for r in table.itertuples():
        lines += [f"**Q{r.q}. {r.question}**", "", f"Answer: {r.answer}", "", "```sql", r.query, "```", ""]
    (OUT / "answer_table.md").write_text("\n".join(lines), encoding="utf-8")
    return table


# ---------------------------------------------------------------- main
def main():
    con = duckdb.connect()
    for f in ["01_clean.sql", "02_order_margin.sql", "04_unit_economics.sql", "05_experiment.sql", "06_bonus.sql"]:
        con.execute(sql(f))
    get = lambda q: con.execute(q).df()

    # M1 data quality
    log, steps = data_quality.issue_log(con)
    save(log, "data_quality_log.csv")
    save(steps, "data_quality_row_counts.csv")
    save(data_quality.clean_checks(con), "data_quality_checks.csv")
    save(get("""SELECT h AS hour,
                       100.0 * count(*) FILTER (WHERE NOT was_utc AND hour(ts_ist) = h) / count(*) FILTER (WHERE NOT was_utc) AS app_ist,
                       100.0 * count(*) FILTER (WHERE was_utc AND hour(ts_ist - INTERVAL 330 MINUTE) = h) / count(*) FILTER (WHERE was_utc) AS legacy_as_stamped,
                       100.0 * count(*) FILTER (WHERE was_utc AND hour(ts_ist) = h) / count(*) FILTER (WHERE was_utc) AS legacy_after_fix
                FROM (SELECT * FROM dedup_orders WHERE status = 'DELIVERED' AND NOT is_test AND ts_ist >= TIMESTAMP '2026-09-28')
                CROSS JOIN (SELECT unnest(generate_series(0, 23))::INT AS h) GROUP BY h ORDER BY h"""), "data_quality_hour_profile.csv")
    save(get("""SELECT count(*) FILTER (WHERE is_night AND since_launch) AS true_night_orders,
                       count(*) FILTER (WHERE is_night AND since_launch AND hour(stamped) >= 4) AS night_filed_as_day,
                       count(*) FILTER (WHERE NOT is_night AND since_launch AND hour(stamped) < 4) AS day_filed_as_night,
                       count(*) FILTER (WHERE NOT since_launch AND hour(stamped) < 4) AS fake_nights_before_launch
                FROM (SELECT o.*, CASE WHEN d.was_utc THEN o.ts_ist - INTERVAL 330 MINUTE ELSE o.ts_ist END AS stamped
                      FROM orders_clean o JOIN dedup_orders d USING (order_id))"""), "data_quality_utc_effect.csv")
    save(data_quality.skip_one_fix(sql("01_clean.sql"), sql("02_order_margin.sql")), "data_quality_what_if_skipped.csv")

    save(get("""SELECT count(*) FILTER (WHERE p.is_night) AS refunds_on_night_orders,
                       count(*) FILTER (WHERE p.is_night AND hour(r.refund_ts_ist) < 4) AS of_those_stamped_at_night,
                       count(*) FILTER (WHERE NOT p.is_night AND p.since_launch AND hour(r.refund_ts_ist) < 4) AS day_order_refunds_stamped_at_night
                FROM refunds r JOIN orders_clean p USING (order_id)"""), "data_quality_refund_time.csv")
    save(get("""WITH c AS (SELECT is_night, customer_id, count(*) AS n FROM orders_clean WHERE since_launch GROUP BY ALL)
                SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day, count(*) AS customers,
                       100.0 * avg((n >= 2)::INT) AS repeat_rate_pct FROM c GROUP BY 1 ORDER BY 1"""), "repeat_rate_night_day.csv")

    # M3 answers
    answers = twelve_questions(con)

    # M2 unit economics
    save(get("SELECT * FROM ue_steps ORDER BY part_of_day"), "unit_economics_steps.csv")
    save(get("SELECT * FROM ue_band_city ORDER BY hour_band, city"), "unit_economics_hour_band_city.csv")
    save(get("SELECT * FROM ue_city_night ORDER BY contribution_margin"), "unit_economics_night_city.csv")
    save(get("SELECT * FROM ue_store_night ORDER BY city, store_id"), "unit_economics_night_store.csv")
    save(get("SELECT * FROM ue_hour_night ORDER BY hour_ist"), "unit_economics_night_hour.csv")
    save(get("SELECT * FROM ue_busy_nights ORDER BY 1"), "night_busy_vs_on_time.csv")
    save(get("SELECT * FROM ue_stores_per_customer"), "night_stores_per_customer.csv")
    save(get("""SELECT CASE WHEN is_night THEN 'Night' ELSE 'Day' END AS part_of_day,
                       100.0 * avg((delivered_minutes <= promised_minutes)::INT) AS on_time_own_promise_pct,
                       100.0 * avg((delivered_minutes <= 10)::INT) AS within_10_min_pct,
                       100.0 * avg((delivered_minutes <= 15)::INT) AS within_15_min_pct,
                       avg(delivered_minutes) AS avg_minutes, avg(promised_minutes) AS promised_minutes
                FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY 1"""), "on_time_same_yardstick.csv")

    # M4 experiment
    users, weeks = get("SELECT * FROM user_outcomes ORDER BY customer_id"), get("SELECT * FROM user_week ORDER BY customer_id, week_no")
    balance, split = experiment.check_randomisation(users)
    save(balance, "experiment_randomisation.csv", 6)
    effects = save(experiment.effects(users), "experiment_effects.csv", 6)
    save(experiment.weekly_lift(weeks), "experiment_weekly_lift.csv", 6)
    save(get("SELECT * FROM cumulative_triers ORDER BY week_no, experiment_group"), "experiment_cumulative_triers.csv")
    main_four = effects.set_index("metric").loc[["Conversion: customers with 1+ night order", "Frequency: night orders per assigned customer",
                                                 "AOV of night orders", "Night margin per assigned customer, before store cost"]].p_value
    on_time = get("SELECT experiment_group, 100.0 * avg(on_time::INT) AS pct FROM orders_clean WHERE since_launch AND is_night GROUP BY 1")
    summary = dict(split=split,
                   holm_adjusted_p=dict(zip(main_four.index, experiment.holm(main_four.to_numpy()))),
                   night_on_time_by_group=dict(zip(on_time.experiment_group, on_time.pct)),
                   adjusted=experiment.adjusted_lift(users),
                   permutation_p=experiment.permutation_p(users),
                   novelty=experiment.novelty_test(weeks),
                   first_two_weeks=experiment.lift_over(weeks, [9, 10]),
                   last_four_weeks=experiment.lift_over(weeks, [13, 14, 15, 16]),
                   last_two_weeks=experiment.lift_over(weeks, [15, 16]),
                   payback=experiment.payback(users))

    # Bonus
    n_users = users.experiment_group.value_counts().to_dict()
    save(get("SELECT * FROM night_users_by_day ORDER BY customer_type"), "bonus_night_users_by_day.csv")
    save(get("SELECT * FROM night_retention ORDER BY first_week, weeks_later"), "bonus_night_retention.csv")
    save(get("SELECT * FROM night_weekly ORDER BY week_no"), "bonus_night_weekly.csv")
    night, other = users[users.night_orders > 0], users[users.night_orders == 0]
    change = experiment.stats.ttest_ind(night.day_orders - night.pre_orders, other.day_orders - other.pre_orders, equal_var=False)
    ci = change.confidence_interval()
    summary["day_halo"] = dict(diff=(night.day_orders - night.pre_orders).mean() - (other.day_orders - other.pre_orders).mean(),
                               ci_low=ci.low, ci_high=ci.high, p_value=change.pvalue)
    weekly = get("SELECT week_no, experiment_group, sum(night_orders)::DOUBLE AS y FROM night_daily GROUP BY ALL").pivot(
        index="week_no", columns="experiment_group", values="y").sort_index()
    ratio = n_users["free_delivery"] / n_users["control"]
    save(forecast.backtest(weekly, ratio), "forecast_backtest.csv")
    fc, totals, params = forecast.forecast(weeks, n_users)
    save(fc, "forecast_weekly.csv", 1)
    save(totals, "forecast_total.csv", 1)
    summary["forecast"] = params
    weekday = get("SELECT dayofweek(order_date) AS d, sum(night_orders)::DOUBLE AS n FROM night_daily GROUP BY 1")
    summary["weekday_p"] = experiment.stats.chisquare(weekday.n).pvalue
    refund = get("SELECT avg(refund_gmv) AS r FROM order_margin WHERE since_launch AND is_night").r[0]
    plans = pd.concat([forecast.plan_pnl(users).assign(view="As per cost sheet"),
                       forecast.plan_pnl(users, extra_cost_per_order=0.22 * refund).assign(view="Refunds: goods come back"),
                       forecast.plan_pnl(users, extra_cost_per_order=refund).assign(view="Refunds: goods are lost"),
                       forecast.plan_pnl(users, kept=0.85).assign(view="Fewer stores lose 15% of orders")])
    save(plans, "plan_pnl.csv", 2)
    summary["plan"] = forecast.orders_we_can_lose(users)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=lambda v: float(v) if isinstance(v, np.generic) else str(v)))

    # Clean data for the dashboard
    con.execute(f"""COPY (SELECT order_id, customer_id, store_id, city, ts_ist, order_date, hour_ist, hour_band, is_night, since_launch, week_no,
                                 experiment_group, gmv, discount, delivery_fee, promo_code, refund_gmv, promised_minutes, delivered_minutes, on_time,
                                 goods_margin, net_revenue, rider_cost, packaging_cost, store_cost, margin_before_store, contribution_margin
                          FROM order_margin ORDER BY ts_ist, order_id)
                    TO '{(CLEAN / "orders_clean.parquet").as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"""COPY (SELECT customer_id, city, experiment_group, tenure_days FROM user_outcomes ORDER BY customer_id)
                    TO '{(CLEAN / "customers.parquet").as_posix()}' (FORMAT parquet, COMPRESSION zstd)""")
    con.execute(f"COPY (SELECT * FROM stores ORDER BY store_id) TO '{(CLEAN / 'stores.parquet').as_posix()}' (FORMAT parquet)")

    print(answers[["q", "answer"]].to_string(index=False))
    print("\nWritten to outputs/ and data/clean/")


if __name__ == "__main__":
    main()
