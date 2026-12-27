"""The pages of the dashboard."""
import pandas as pd
import streamlit as st

from dashboard import ask, charts
from dashboard.data import (BANDS, CITIES, GROUPS, METRICS, PART, experiment_results, fmt, measure, output, query, summary_table, weekly, where)

STORE_COST, NIGHTS = 2300, 56


# ---------------------------------------------------------------- shared pieces
def style():
    st.html("""<style>
    .block-container {padding-top: 4.2rem; padding-bottom: 3rem; max-width: 1240px;}
    h1, h2, h3 {letter-spacing: -0.01em;}
    .zp-head {display: flex; justify-content: space-between; align-items: flex-end; gap: 2rem; flex-wrap: wrap; margin-bottom: .4rem;}
    .zp-title {font-size: 2rem; font-weight: 650; line-height: 1.1; color: #1b1c2b;}
    .zp-sub {color: #5c5f77; font-size: 1rem; margin-top: .15rem;}
    .zp-clock {width: 380px; max-width: 100%;}
    .zp-cells {display: grid; grid-template-columns: repeat(24, 1fr); gap: 2px;}
    .zp-cells i {height: 12px; border-radius: 2px; background: #f2a600;}
    .zp-cells i.n {background: #3f4cc4;} .zp-cells i.c {background: #e8e9f2;}
    .zp-hours {display: grid; grid-template-columns: 4fr 2fr 18fr; font-size: .85rem; color: #5c5f77; margin-top: .2rem;}
    .zp-kpis {display: grid; grid-template-columns: repeat(6, 1fr); border-top: 1px solid #dcdeec; border-bottom: 1px solid #dcdeec; margin: .2rem 0 .6rem;}
    .zp-kpi {padding: .7rem .9rem .75rem; border-left: 1px solid #dcdeec;} .zp-kpi:first-child {border-left: 0; padding-left: 0;}
    .zp-kpi .l {color: #5c5f77; font-size: .95rem;} .zp-kpi .v {font-size: 1.75rem; font-weight: 620; line-height: 1.25; white-space: nowrap;}
    .zp-kpi .s {font-size: .92rem; color: #1b1c2b; line-height: 1.45; white-space: nowrap;} .zp-kpi .s b {font-weight: 500;}
    .zp-key {display: inline-block; width: 10px; height: 10px; border-radius: 2px; margin-right: .4rem;}
    .zp-say b {white-space: nowrap;}
    .zp-say {font-size: 1.12rem; line-height: 1.5; margin: .2rem 0 .3rem; max-width: 62rem;}
    @media (max-width: 1000px) {.zp-kpis {grid-template-columns: repeat(3, 1fr);} .zp-kpi:nth-child(4) {border-left: 0; padding-left: 0;}}
    @media (max-width: 560px) {.zp-kpis {grid-template-columns: repeat(2, 1fr);} .zp-kpi {border-left: 0; padding-left: 0;}}
    </style>""")


def header():
    cells = "".join(f"<i class='{'n' if h < 4 else 'c' if h < 6 else ''}'></i>" for h in range(24))
    st.html(f"""<div class="zp-head"><div><div class="zp-title">Zippto Night Owl</div>
      <div class="zp-sub">Does midnight to 4 AM delivery pay for itself? 3 Aug to 22 Nov 2026, all times in IST.</div></div>
      <div class="zp-clock" role="img" aria-label="Night is 00 to 04, closed 04 to 06, day is 06 to 24"><div class="zp-cells">{cells}</div>
      <div class="zp-hours"><span>Night</span><span>Shut</span><span>Day</span></div></div></div>""")


def say(text):
    st.html(f"<div class='zp-say'>{text}</div>")


def filter_bar(bands=True, group=True):
    keep = dict(persist_state="session")
    with st.container():
        a, b, c, d = st.columns([1.45, 1.25, 1.2, 1.0], gap="medium")
        cities = a.multiselect("City", CITIES, key="f_city", placeholder="All cities", **keep)
        chosen = b.multiselect("Hour band", BANDS, key="f_band", placeholder="All hours", disabled=not bands, **keep)
        weeks = c.slider("Weeks (nights launched in week 9)", 1, 16, (9, 16), key="f_weeks", **keep)
        who = d.selectbox("Experiment group", list(GROUPS), key="f_group", disabled=not group, **keep)
    return dict(cities=cities, bands=chosen if bands else [], weeks=weeks, group=GROUPS[who] if group else None)


def metric_picker(key):
    return st.segmented_control("Show", list(METRICS), default="Margin per order", required=True, key=key, persist_state="session")


def nothing_here():
    st.info("No orders match these filters. Nights only exist from week 9, so include week 9 or later, or clear a filter.")


# ---------------------------------------------------------------- 1. overview
def kpis(clause):
    cells = []
    for name in ["Orders", "GMV", "AOV", "Margin per order", "Repeat rate", "On-time"]:
        kind = METRICS[name]["fmt"]
        total = measure(name, {}, clause).value[0]
        split = measure(name, {"part": PART}, clause).set_index("part").value
        lines = "".join(f"<div class='s'><span class='zp-key' style='background:{charts.PART_COLOR[p]}'></span>{p} <b>{fmt(split[p], kind)}</b></div>"
                        for p in ["Night", "Day"] if p in split)
        cells.append(f"<div class='zp-kpi'><div class='l'>{name}</div><div class='v'>{fmt(total, kind)}</div>{lines}</div>")
    st.html(f"<div class='zp-kpis'>{''.join(cells)}</div>")


def overview():
    f = filter_bar()
    clause = where(f)
    m = measure("Margin per order", {"part": PART}, clause).set_index("part")
    if m.empty:
        return nothing_here()
    bits = []
    if "Night" in m.index:
        v = m.value["Night"]
        bits.append(f"Night orders {'lose' if v < 0 else 'earn'} <b>{fmt(abs(v), 'rs2')}</b> each")
    if "Day" in m.index:
        v = m.value["Day"]
        bits.append(f"day orders {'lose' if v < 0 else 'earn'} <b>{fmt(abs(v), 'rs2')}</b> each")
    text = ", ".join(bits)
    say(text[0].upper() + text[1:] + ", after rider, packaging and night store costs.")
    kpis(clause)
    metric = metric_picker("m_overview")
    left, right = st.columns([1.45, 1], gap="large")
    with left:
        st.markdown(f"**{metric} by week**" + (" (cumulative: customers with 2+ orders so far)" if metric == "Repeat rate" else ""))
        st.plotly_chart(charts.weeks_line(weekly(metric, clause, f["weeks"]), metric, f["weeks"][0] < 9 <= f["weeks"][1]), config=charts.CONFIG, theme=None, key="wk")
    with right:
        st.markdown(f"**{metric} by city**")
        st.plotly_chart(charts.grouped_bars(measure(metric, {"city": "city", "part": PART}, clause), "city", metric,
                                            [c for c in CITIES if not f["cities"] or c in f["cities"]], height=320, label_room=0.24), config=charts.CONFIG, theme=None, key="ct")
    st.markdown(f"**{metric} by hour**")
    st.plotly_chart(charts.hour_bars(measure(metric, {"hour_ist": "hour_ist", "part": PART}, clause), metric), config=charts.CONFIG, theme=None, key="hr")
    with st.expander("See the numbers as a table"):
        show_table(summary_table("Week", "week_no", clause))


# ---------------------------------------------------------------- 2. drill-down
TABLE = {   # column: (heading, format)
    "orders": ("Orders", "int"), "night_share": ("Night share", "pct"), "gmv": ("GMV", "rs"), "aov": ("AOV", "rs2"),
    "night_margin": ("Night margin per order", "rs2"), "day_margin": ("Day margin per order", "rs2"),
    "repeat_rate": ("Repeat rate", "pct"), "on_time": ("On-time", "pct"), "refund_rate": ("Refund rate", "pct")}


def nice(df, formats):
    """Show formatted text while the column still sorts as a number."""
    return df.style.format({c: (lambda v, k=k: fmt(v, k)) for c, k in formats.items() if c in df})


def show_table(df):
    df = df.rename(columns={k: v[0] for k, v in TABLE.items()})
    if "City" in df:
        df = df.sort_values("City", key=lambda c: c.map(CITIES.index))
    if "Date" in df:
        df["Date"] = pd.to_datetime(df["Date"]).dt.date
    st.dataframe(nice(df, {v[0]: v[1] for v in TABLE.values()}), hide_index=True)


def go_to(path):
    st.session_state.path = path


def drill_down():
    f = filter_bar()
    path = st.session_state.setdefault("path", [])
    if path and f["cities"] and path[0] not in f["cities"]:
        path = st.session_state.path = []
    names = ["All cities"] + path
    with st.container(horizontal=True, vertical_alignment="center", gap="small"):
        for i, name in enumerate(names):
            label = pd.Timestamp(name).strftime("%a %d %b") if i == 3 else name
            st.button(label, key=f"crumb_{i}", type="primary" if i == len(names) - 1 else "secondary", on_click=go_to, args=(path[:i],))
    say(["Click a bar to open a city.", "Click a bar to open a store.", "Click a point to open one day.", "Every order from this store on this day, with its own margin. Minutes are taken of promised."][len(path)])

    clause = where(f, f"city = '{path[0]}'" if path else "", f"store_id = '{path[1]}'" if len(path) > 1 else "",
                   f"order_date = DATE '{path[2]}'" if len(path) > 2 else "")
    if query(f"SELECT count(*) AS n FROM orders {clause}").n[0] == 0:
        return nothing_here()
    if len(path) == 3:
        return order_list(clause)

    metric = metric_picker("m_drill")
    alias, column = [("City", "city"), ("Store", "store_id"), ("Date", "order_date")][len(path)]
    df = measure(metric, {column: column, "part": PART}, clause)
    if column == "order_date":
        fig = charts.date_points(df, metric)
    else:
        fig = charts.grouped_bars(df, column, metric, [c for c in CITIES if c in set(df.city)] if column == "city" else None)
    event = st.plotly_chart(fig, config=charts.CONFIG, theme=None, on_select="rerun", selection_mode="points", key="drill_" + "_".join(path or ["top"]) + metric)
    if event.selection.points:
        picked = event.selection.points[0].get("customdata")
        go_to(path + [picked[0] if isinstance(picked, (list, tuple)) else picked])
        st.rerun()
    options = [str(v)[:10] for v in sorted(df[column].unique())]
    pick = st.selectbox("Or choose from the list", options, index=None, placeholder=f"Open a {alias.lower()}", key="pick_" + "_".join(path or ["top"]))
    if pick:
        go_to(path + [pick])
        st.rerun()
    show_table(summary_table(alias, column, clause))


def order_list(clause):
    kpis(clause)
    df = query(f"""SELECT strftime(ts_ist, '%H:%M') AS "Time", order_id AS "Order", customer_id AS "Customer", CASE experiment_group WHEN 'control' THEN 'Control' ELSE 'Free' END AS "Group", gmv AS "GMV",
        discount AS "Discount", goods_margin AS "22% of sales", delivery_fee AS "Fee", -rider_cost AS "Rider", -packaging_cost AS "Packaging",
        -store_cost AS "Night store", contribution_margin AS "Margin", refund_gmv AS "Refunded", delivered_minutes::INT || ' of ' || promised_minutes AS "Minutes"
        FROM orders {clause} ORDER BY ts_ist""")
    money = ["GMV", "Discount", "22% of sales", "Fee", "Rider", "Packaging", "Night store", "Margin", "Refunded"]
    st.dataframe(nice(df, {c: "rs2" for c in money}), hide_index=True, height=460)


# ---------------------------------------------------------------- 3. night margin
def night_margin():
    f = filter_bar(bands=False)
    clause = where(f, "since_launch")
    steps = query(f"""SELECT {PART} AS part, count(*) AS orders, avg(goods_margin) AS goods_margin, avg(delivery_fee) AS delivery_fee, avg(rider_cost) AS rider_cost,
                      avg(packaging_cost) AS packaging_cost, avg(store_cost) AS store_cost, avg(margin_before_store) AS before_store,
                      avg(contribution_margin) AS margin, sum(contribution_margin) AS total FROM orders {clause} GROUP BY ALL""").set_index("part")
    if "Night" not in steps.index:
        return nothing_here()
    n = steps.loc["Night"]
    say(f"Before the night store is paid for, a night order earns <b>{fmt(n.before_store, 'rs2')}</b>. The store costs <b>{fmt(n.store_cost, 'rs2')}</b> per order, "
        f"so {fmt(n.margin, 'rs2')} is left. That adds up to <b>{fmt(n.total, 'rs')}</b> over these weeks.")
    left, right = st.columns(2, gap="large")
    with left:
        st.markdown("**Where the money goes on a night order**")
        st.plotly_chart(charts.margin_steps(n, "Night"), config=charts.CONFIG, theme=None, key="wn")
    with right:
        st.markdown("**The same steps for a day order**")
        if "Day" in steps.index:
            st.plotly_chart(charts.margin_steps(steps.loc["Day"], "Day"), config=charts.CONFIG, theme=None, key="wd")
    left, right = st.columns([1, 1.15], gap="large")
    with left:
        st.markdown("**Margin per order by hour band and city**")
        st.plotly_chart(charts.margin_heatmap(measure("Margin per order", {"hour_band": "hour_band", "city": "city"}, clause), BANDS, CITIES),
                        config=charts.CONFIG, theme=None, key="hm")
    with right:
        st.markdown("**How busy each night store is**")
        rank = "CASE city " + " ".join(f"WHEN '{c}' THEN {i}" for i, c in enumerate(CITIES)) + " END"
        loads = query(f"""SELECT city, {rank} AS city_rank, store_id, count(*) / count(DISTINCT order_date)::DOUBLE AS orders_per_night, avg(contribution_margin) AS contribution_margin
                          FROM orders {clause} AND is_night GROUP BY ALL""")
        if f["group"]:
            st.caption("Clear the experiment group filter to see store loads. One group alone does not fill a store.")
        else:
            st.plotly_chart(charts.store_loads(loads, STORE_COST / n.before_store), config=charts.CONFIG, theme=None, key="sl")
    with st.expander("How margin is worked out"):
        st.markdown("Net revenue is 22% of (GMV − discount) plus the delivery fee. Margin takes off the rider cost for that hour, ₹7 packaging and, at night, "
                    "the store's ₹2,300 for that night shared equally by the orders it delivered. Refunds are not in this formula; the What next page lets you add them.")


# ---------------------------------------------------------------- 4. experiment
def verdict(row):
    if row.p_value >= 0.05:
        return "No clear change"
    return "Up" if row["diff"] > 0 else "Down"


def experiment_page():
    f = filter_bar(bands=False, group=False)
    weeks = (max(9, f["weeks"][0]), f["weeks"][1])
    if weeks[0] > weeks[1]:
        return nothing_here()
    effects, pay, lift_by_week, tried = experiment_results(tuple(f["cities"]), weeks)
    effects = effects.set_index("metric")
    conv, freq, aov, margin = (effects.loc[k] for k in ["Conversion: customers with 1+ night order", "Frequency: night orders per assigned customer",
                                                        "AOV of night orders", "Night margin per assigned customer, before store cost"])
    more = lambda v, d: f"<b>{abs(v):.{d}f}% {'more' if v > 0 else 'less'}</b>"
    say(f"Free delivery brought {more(freq.lift_pct, 1)} night orders per customer and {more(margin.lift_pct, 0)} night margin per customer. "
        f"Orders would have to rise by {pay['breakeven_lift_pct']:.0f}% to pay for the ₹25 it gives away.")
    cells = []
    for title, r, show in [("Conversion", conv, lambda v: f"{100 * v:.1f}%"), ("Night orders per customer", freq, lambda v: f"{v:.3f}"),
                           ("AOV", aov, lambda v: fmt(v, "rs2")), ("Night margin per customer", margin, lambda v: fmt(v, "rs2"))]:
        gap = {"Conversion": f"{100 * r['diff']:+.2f} points ({100 * r.ci_low:+.2f} to {100 * r.ci_high:+.2f})".replace("-", "−")}.get(title, f"{r['diff']:+.3f} ({r.ci_low:+.3f} to {r.ci_high:+.3f})".replace("-", "−")
              if title.startswith("Night orders") else f"{fmt(r['diff'], 'rs2')} ({fmt(r.ci_low, 'rs2')} to {fmt(r.ci_high, 'rs2')})")
        cells.append(f"<div class='zp-kpi'><div class='l'>{title}</div><div class='v'>{verdict(r)}</div>"
                     f"<div class='s'><span class='zp-key' style='background:{charts.FREE}'></span>Free <b>{show(r.free)}</b></div>"
                     f"<div class='s'><span class='zp-key' style='background:{charts.CONTROL}'></span>Control <b>{show(r.control)}</b></div>"
                     f"<div class='s' style='white-space:normal;color:#5c5f77'>{gap}</div></div>")
    st.html(f"<div class='zp-kpis' style='grid-template-columns:repeat(4,1fr)'>{''.join(cells)}</div>")
    st.caption("Differences are per assigned customer with 95% ranges in brackets. AOV is per order.")
    left, right = st.columns([1.25, 1], gap="large")
    with left:
        st.markdown("**Extra night orders from free delivery, week by week** (shaded: 95% range)")
        st.plotly_chart(charts.lift_line(lift_by_week, pay["breakeven_lift_pct"]), config=charts.CONFIG, theme=None, key="lf")
    with right:
        st.markdown("**Customers who have tried a night order so far**")
        st.plotly_chart(charts.two_group_lines(tried, "tried"), config=charts.CONFIG, theme=None, key="tr")
    st.markdown("Free delivery got people to try nights sooner. By week 16 the control group had caught up, and the order lift was gone even though delivery was still free.")
    with st.expander("All metrics"):
        t = effects.reset_index()[["metric", "free", "control", "diff", "ci_low", "ci_high", "p_value", "lift_pct"]]
        t.columns = ["Metric", "Free delivery", "Control", "Difference", "95% low", "95% high", "p-value", "Change %"]
        st.dataframe(t, hide_index=True, column_config={c: st.column_config.NumberColumn(format="%.4f") for c in t.columns[1:7]} | {"Change %": st.column_config.NumberColumn(format="%.1f%%")})
    with st.expander("Was the split fair? (all customers, before launch)"):
        t = output("experiment_randomisation.csv")
        t.columns = ["Before launch", "Free delivery", "Control", "Difference", "95% low", "95% high", "p-value", "Gap in standard deviations"]
        st.dataframe(t, hide_index=True)
        st.caption("Gaps under 0.1 standard deviations are treated as balanced. Two checks have small p-values, but the gaps are tiny (0.03) and adjusting for them leaves the lift at 14.9%.")


# ---------------------------------------------------------------- 5. what next
def what_next():
    say("Set a fee and the number of night stores, and see what nights would have earned over these 8 weeks. Demand comes from the customers who paid the ₹25 fee.")
    left, right = st.columns([1, 1.6], gap="large")
    with left:
        fee = st.slider("Delivery fee for everyone (₹)", 0, 45, 25, 5, key="p_fee", persist_state="session")
        cols = st.columns(4)
        default = {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 2, "Hyderabad": 2}
        stores = {c: cols[i].number_input(c, 0, 4, default[c], key=f"p_{c}", persist_state="session") for i, c in enumerate(CITIES)}
        kept = st.slider("Orders kept where stores are cut (%)", 50, 100, 100, 5, key="p_kept", persist_state="session")
        refund = st.radio("Refunds", ["Leave out (as in the cost sheet)", "Goods come back (lose 22%)", "Goods are lost (lose all)"], key="p_refund", persist_state="session")
    base = query("""WITH u AS (SELECT city, count(*) AS users FROM customers GROUP BY 1), c AS (SELECT city, count(*) AS users FROM customers WHERE experiment_group = 'control' GROUP BY 1)
        SELECT o.city, count(*) * any_value(u.users) / any_value(c.users)::DOUBLE AS orders, avg(margin_before_store - delivery_fee) AS before_fee, avg(refund_gmv) AS refund
        FROM orders o JOIN u USING (city) JOIN c USING (city) WHERE is_night AND experiment_group = 'control' GROUP BY o.city""").set_index("city").loc[CITIES]
    today = query("SELECT sum(contribution_margin) AS total, avg(contribution_margin) AS each FROM orders WHERE is_night").iloc[0]
    rows = []
    for city, r in base.iterrows():
        k = stores[city]
        orders = 0 if k == 0 else r.orders * (kept / 100 if k < 4 else 1)
        loss = r.refund * {"Leave": 0, "Goods come": 0.22, "Goods are": 1}[next(x for x in ["Leave", "Goods come", "Goods are"] if refund.startswith(x))]
        each = r.before_fee + fee - loss
        rows.append({"City": city, "Stores": k, "Orders a store gets": orders / NIGHTS / k if k else None, "Orders it needs": STORE_COST / each if k and each > 0 else None,
                     "Orders, 8 weeks": orders, "Night profit": orders * each - k * NIGHTS * STORE_COST})
    t = pd.DataFrame(rows)
    total, orders = t["Night profit"].sum(), t["Orders, 8 weeks"].sum()
    gap = total - today.total
    with right:
        a, b, c = st.columns(3)
        a.metric("Night profit over 8 weeks", fmt(total, "rs"), f"{fmt(abs(gap), 'rs')} {'better' if gap > 0 else 'worse'} than today", delta_color="normal" if gap > 0 else "inverse", delta_arrow="off")
        b.metric("Margin per night order", fmt(total / orders, "rs2") if orders else "n/a", f"today {fmt(today.each, 'rs2')}", delta_color="off", delta_arrow="off")
        c.metric("Night stores", int(t["Stores"].sum()), "today 16", delta_color="off", delta_arrow="off")
        st.dataframe(nice(t, {"Orders a store gets": "num1", "Orders it needs": "num1", "Orders, 8 weeks": "int", "Night profit": "rs"}), hide_index=True)
        st.caption("Orders a store gets and needs are per night.")
        if t["Orders a store gets"].fillna(0).max() > 66:
            st.warning("This plan needs more than 66 orders from one store in a night. No store has done that so far.")
        if fee > 25:
            st.warning("Nobody has paid more than ₹25 yet, so the test cannot say how many orders a higher fee would lose.")
    st.markdown("**Night orders: last 8 weeks and the next 4**")
    st.plotly_chart(charts.forecast_line(output("bonus_night_weekly.csv"), output("forecast_weekly.csv")), config=charts.CONFIG, theme=None, key="fc")
    tot = output("forecast_total.csv").set_index("plan")
    e, k = tot.loc["Everyone pays Rs 25"], tot.loc["Test keeps running (half free)"]
    error = output("forecast_backtest.csv").groupby("method").error_pct.mean()
    st.markdown(f"Expect about **{e.orders:,.0f}** night orders over weeks 17 to 20 if everyone pays ₹25 (95% range {e.low:,.0f} to {e.high:,.0f}), "
                f"and about {k.orders:,.0f} if the test keeps running. "
                f"When the last weeks were hidden and forecast, this method was off by {error['Two-group model']:.1f}% on average. Simply repeating the last week was off by {error['Repeat last week']:.1f}%.")


# ---------------------------------------------------------------- 6. ask the data
def ask_page():
    ask.page()


# ---------------------------------------------------------------- 7. answers and checks
def answers():
    say("The 12 business questions with the query behind each answer, and what was cleaned to get there.")
    for r in output("answer_table.csv").itertuples():
        with st.expander(f"**{r.q}.** {r.question}  \n{r.answer}"):
            st.code(r.query, language="sql")
    st.subheader("What was wrong with the raw data")
    log = output("data_quality_log.csv")
    log.columns = ["Issue", "Raw rows affected", "What we found", "Fix", "Before", "After"]
    st.table(log.assign(**{"Raw rows affected": log["Raw rows affected"].map("{:,}".format)}).set_index("Issue"))
    st.subheader("How far the answers move if one fix is skipped")
    w = output("data_quality_what_if_skipped.csv")
    w.columns = ["Version", "Delivered orders", "Night orders", "Night share %", "Night margin per order", "Night refund rate %"]
    st.dataframe(nice(w, {"Delivered orders": "int", "Night orders": "int", "Night share %": "num", "Night margin per order": "rs2", "Night refund rate %": "num"}), hide_index=True)
