"""Second opinion: recompute the 12 answers from the raw CSV in plain pandas.

This file shares no code with the SQL. If both routes agree, a mistake would have to be made
twice, in two languages, to slip through.

    python -m analysis.verify
"""
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
LAUNCH = pd.Timestamp("2026-09-28")


def pandas_answers():
    o = pd.read_csv(RAW / "orders.csv.gz", dtype=str, keep_default_na=False)
    utc = o.source_system.eq("legacy_pos")
    q11 = int(utc.sum())
    t = pd.to_datetime(o.created_at.str.slice(0, 10) + " " + o.created_at.str.slice(11, 19))
    o["t"] = t.where(~utc, t + pd.Timedelta(minutes=330))
    for c in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
        o[c] = pd.to_numeric(o[c], errors="coerce")

    before = len(o)
    o = o.groupby("order_id", sort=False).head(1)
    q10 = before - len(o)
    o = o[o.customer_id != "C_TEST_QA"]

    refund = o[o.status == "REFUNDED"].assign(order_id=lambda d: d.order_id.str[:-2]).set_index("order_id").gmv.abs()
    d = o[o.status == "DELIVERED"].copy()
    d["refund"] = d.order_id.map(refund).fillna(0)
    d["city"] = d.store_id.str[1:4].map({"BEN": "Bengaluru", "MUM": "Mumbai", "GUR": "Gurugram", "HYD": "Hyderabad"})  # city from the store, not the text
    q1 = len(d)
    s = d[d.t >= LAUNCH].copy()
    s["night"] = s.t.dt.hour.isin([0, 1, 2, 3])
    night, day = s[s.night], s[~s.night]

    cost = json.loads((RAW / "cost_sheet.json").read_text())
    rider = pd.read_csv(RAW / "cost_rider_by_hour.csv").set_index("hour").rider_cost_per_order
    stores = pd.read_csv(RAW / "stores.csv")
    s["m"] = cost["gross_margin_on_goods"] * (s.gmv - s.discount) + s.delivery_fee - s.t.dt.hour.map(rider) - cost["packaging_cost_per_order"]
    open_stores = stores[stores.night_enabled].groupby("city").size()
    nights = (pd.Timestamp("2026-11-22") - LAUNCH).days + 1
    rent = open_stores * nights * cost["night_store_cost_per_store_per_night_inr"]
    by_city = s[s.night].groupby("city").m.agg(["sum", "size"])
    city_cm = (by_city["sum"] - rent) / by_city["size"]

    per = night.groupby("customer_id").size()
    e = pd.read_csv(RAW / "experiment_assignment.csv")
    size = e.experiment_group.value_counts()
    got = night.customer_id.map(e.set_index("customer_id").experiment_group).value_counts()
    rate = got / size
    pct = lambda x: 100 * float(x)
    return {
        1: [q1],
        2: list((s.groupby("city").gmv.sum() - s.groupby("city").refund.sum()).sort_values(ascending=False).round(0)),
        3: [pct(s.night.mean())],
        4: [night.gmv.mean(), day.gmv.mean()],
        5: [pct((night.delivered_minutes <= night.promised_minutes).mean()), pct((day.delivered_minutes <= day.promised_minutes).mean())],
        6: [-(s[s.night].m.sum() - rent.sum()) / len(night), s[~s.night].m.mean()],
        7: [-city_cm.min()],
        8: [pct((per >= 2).mean())],
        9: [pct(night.refund.sum() / night.gmv.sum()), pct(day.refund.sum() / day.gmv.sum())],
        10: [q10],
        11: [q11],
        12: [rate["free_delivery"], rate["control"], 100 * (rate["free_delivery"] / rate["control"] - 1)],
    }


def numbers_in(answer, q):
    """Pull the figures out of the published answer text."""
    text = re.sub(r"\([^)]*\)", "", answer) if q in (2, 3, 8) else answer
    if q == 2:
        text = re.sub(r"\b\d\. ", "", text)
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", text)]


def main():
    table = pd.read_csv(ROOT / "outputs" / "answer_table.csv").set_index("q").answer
    ok = True
    for q, mine in pandas_answers().items():
        published = numbers_in(table[q], q)
        decimals = [len(x.split(".")[1]) if "." in x else 0 for x in re.findall(r"\d[\d,]*\.?\d*", re.sub(r"\([^)]*\)", "", re.sub(r"\b\d\. ", "", table[q])))]
        same = len(published) == len(mine) and all(abs(round(float(a), k) - b) < 1e-9 for a, b, k in zip(mine, published, decimals))
        ok &= same
        print(f"Q{q:<3}{'MATCH' if same else 'DIFFERENT'}   published {published}   pandas {[round(float(x), 4) for x in mine]}")
    print("\nAll 12 answers agree." if ok else "\nSomething does not agree. Do not publish.")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
