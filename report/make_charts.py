"""Charts for the report. Reads outputs/ only, so the pictures and the tables always agree.

    python report/make_charts.py
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parents[1]
OUT, SAVE = ROOT / "outputs", ROOT / "report" / "charts"
SAVE.mkdir(exist_ok=True)
INK, MUTED, GRID, AXIS = "#1b1c2b", "#5c5f77", "#e8e9f2", "#bfc2d4"
NIGHT, DAY, FREE, CONTROL, LOSS = "#3f4cc4", "#f2a600", "#00b894", "#8b8fa3", "#dc3c3d"
installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams.update({
    "font.family": [f for f in ("Calibri", "Carlito", "DejaVu Sans") if f in installed], "font.size": 11, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED, "ytick.color": MUTED,
    "axes.edgecolor": AXIS, "axes.linewidth": 0.8, "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
    "axes.grid": True, "axes.grid.axis": "y", "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True, "xtick.major.size": 0, "ytick.major.size": 0,
    "legend.frameon": False, "savefig.dpi": 220, "savefig.bbox": "tight", "savefig.pad_inches": 0.04})


def rs(v, digits=0):
    return f"{'−' if v < 0 else ''}₹{abs(v):,.{digits}f}"


def pct(v, digits=0):
    r = round(v, digits)
    return f"{'+' if r > 0 else '−' if r < 0 else ''}{abs(r):.{digits}f}%"


def read(name):
    return pd.read_csv(OUT / name)


def utc():
    d = read("data_quality_hour_profile.csv")
    fig, ax = plt.subplots(figsize=(6.5, 2.55))
    ax.axvspan(-0.5, 3.5, color=NIGHT, alpha=0.07, lw=0)
    ax.text(1.5, 9.35, "Night window", ha="center", color=MUTED, fontsize=10)
    ax.fill_between(d.hour, d.app_ist, color=CONTROL, alpha=0.22, lw=0, label="App orders (already IST)")
    ax.plot(d.hour, d.legacy_as_stamped, color=LOSS, lw=2, label="legacy_pos as stamped (UTC)")
    ax.plot(d.hour, d.legacy_after_fix, color=NIGHT, lw=2, label="legacy_pos after adding 5:30")
    ax.set(xlim=(-0.5, 23.5), ylim=(0, 10), xticks=range(0, 24, 2), xlabel="Hour of day")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.set_ylabel("Share of orders")
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=3, fontsize=10, handlelength=1.4, columnspacing=1.4)
    fig.savefig(SAVE / "utc_fix.png")


def steps():
    d = read("unit_economics_steps.csv").set_index("part_of_day")
    fig, axes = plt.subplots(1, 2, figsize=(6.5, 2.9), sharey=True, gridspec_kw=dict(wspace=0.06, width_ratios=[6, 5]))
    for ax, part, color in [(axes[0], "Night", NIGHT), (axes[1], "Day", DAY)]:
        s = d.loc[part]
        bars = [("22% of\nsales", s.goods_margin, color), ("Delivery\nfee", s.delivery_fee, color), ("Rider", -s.rider_cost, CONTROL), ("Pack-\naging", -s.packaging_cost, CONTROL)]
        if part == "Night":
            bars.append(("Night\nstore", -s.store_cost, CONTROL))
        level = 0
        for i, (_, change, c) in enumerate(bars):
            ax.bar(i, change, bottom=level, color=c, width=0.58)
            top = max(level, level + change)
            ax.text(i, top + 3 if change > 0 else min(level, level + change) - 3, rs(change), ha="center", va="bottom" if change > 0 else "top", fontsize=10.5)
            level += change
        n = len(bars)
        ax.bar(n, level, color=LOSS if level < 0 else INK, width=0.58)
        ax.text(n, level - 3 if level < 0 else level + 3, rs(level, 2), ha="center", va="top" if level < 0 else "bottom", fontweight="bold", fontsize=11)
        ax.axhline(0, color=AXIS, lw=1)
        ax.set_xticks(range(n + 1), [b[0] for b in bars] + ["Margin\nleft"], fontsize=9.5)
        ax.set_title(f"{part} order", loc="left", fontsize=11.5, fontweight="bold", color=INK)
        ax.spines["bottom"].set_visible(False)
    axes[0].set_ylim(-42, 162)
    axes[0].set_yticks([0, 50, 100, 150])
    axes[0].yaxis.set_major_formatter(FuncFormatter(lambda v, _: rs(v) if v else "0"))
    fig.savefig(SAVE / "margin_steps.png")


def stores():
    d = read("unit_economics_night_store.csv")
    order = ["Bengaluru", "Mumbai", "Gurugram", "Hyderabad"]
    need = 2300 / read("unit_economics_steps.csv").set_index("part_of_day").loc["Night", "margin_before_store"]
    fig, ax = plt.subplots(figsize=(6.5, 2.4))
    x, ticks = 0, []
    for city in order:
        g = d[d.city == city]
        xs = np.arange(len(g)) + x
        ax.bar(xs, g.orders_per_night, color=NIGHT, width=0.62)
        for a, v in zip(xs, g.orders_per_night):
            ax.text(a, v - 1.2, f"{v:.0f}", ha="center", va="top", color="white", fontsize=10)
        ticks.append(xs.mean())
        x += len(g) + 0.8
    ax.axhline(need, color=MUTED, lw=1.4, ls=(0, (5, 3)))
    ax.text(x - 1.2, need + 1, f"Needed to break even today: {need:.0f}", ha="right", fontsize=10.5)
    ax.set_xticks(ticks, order, color=INK, fontsize=11)
    ax.set(ylim=(0, 56), yticks=[0, 20, 40], ylabel="Orders per store\nper night")
    fig.savefig(SAVE / "store_loads.png")


def experiment():
    d, t = read("experiment_weekly_lift.csv"), read("experiment_cumulative_triers.csv")
    e = read("experiment_effects.csv").set_index("metric")
    m = e.loc["Margin per night order, before store cost"]
    need = 100 * (m.control / m.free - 1)
    fig, (a, b) = plt.subplots(1, 2, figsize=(6.5, 2.75), gridspec_kw=dict(width_ratios=[1.35, 1], wspace=0.24))
    a.fill_between(d.week_no, d.lift_low, d.lift_high, color=FREE, alpha=0.16, lw=0)
    a.plot(d.week_no, d.lift_pct, color=FREE, lw=2, marker="o", ms=6, mec="white", mew=1.2)
    for i in (0, len(d) - 1):
        a.text(d.week_no[i] + (0.18 if i == 0 else 0), d.lift_pct[i] + (3 if i == 0 else 4.5), pct(d.lift_pct[i]) if round(d.lift_pct[i]) else "0%", ha="left" if i == 0 else "center", fontsize=11)
    a.axhline(need, color=MUTED, lw=1.4, ls=(0, (5, 3)))
    a.text(16.3, need - 2, f"Lift needed to pay for itself: {need:.0f}%", ha="right", va="top", fontsize=10.5)
    a.axhline(0, color=AXIS, lw=1)
    a.set(ylim=(-10, 74), xlim=(8.7, 16.4), xticks=range(9, 17), yticks=[0, 20, 40, 60], xlabel="Week (nights launched in week 9)")
    a.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    a.set_title("Extra night orders from free delivery", loc="left", fontsize=11.5, fontweight="bold", color=INK)
    a.spines["bottom"].set_visible(False)
    for g, name, c in [("free_delivery", "Free delivery", FREE), ("control", "Control", CONTROL)]:
        k = t[t.experiment_group == g]
        b.plot(k.week_no, k.tried_night_pct, color=c, lw=2, marker="o", ms=5, mec="white", mew=1, label=name)
    b.set(ylim=(0, 25), xticks=range(9, 17), yticks=[0, 10, 20], xlabel="Week")
    b.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    b.set_title("Customers who have tried a night", loc="left", fontsize=11.5, fontweight="bold", color=INK)
    b.legend(loc="lower right", fontsize=10)
    fig.savefig(SAVE / "experiment.png")


def demand():
    w, f = read("bonus_night_weekly.csv"), read("forecast_weekly.csv")
    p, h = f[f.plan.str.startswith("Everyone")], f[f.plan.str.startswith("Test")]
    fig, ax = plt.subplots(figsize=(6.5, 2.35))
    ax.plot(w.week_no, w.night_orders, color=NIGHT, lw=2, marker="o", ms=6, mec="white", mew=1.2, label="Actual")
    ax.fill_between(p.week_no, p.low, p.high, color=CONTROL, alpha=0.22, lw=0, label="95% range")
    ax.plot(p.week_no, p.orders, color=CONTROL, lw=2, marker="o", ms=6, mec="white", mew=1.2, label="Forecast, everyone pays ₹25")
    ax.plot(h.week_no, h.orders, color=FREE, lw=2, marker="o", ms=5, mec="white", mew=1, label="Forecast, half still free")
    ax.set(ylim=(2900, 4100), yticks=[3000, 3500, 4000], xticks=range(9, 21), xlabel="Week", ylabel="Night orders a week")
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=4, fontsize=9.5, handlelength=1.4, columnspacing=1.2)
    fig.savefig(SAVE / "forecast.png")


if __name__ == "__main__":
    for draw in (utc, steps, stores, experiment, demand):
        draw()
        plt.close("all")
    print("Charts written to report/charts/")
