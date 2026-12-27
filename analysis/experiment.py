"""Experiment readout: free night delivery (Rs 0) against control (Rs 25).

Two rules run through this file:
1. Every comparison is per ASSIGNED customer, including those who never ordered at night.
   Comparing only night buyers would compare two self-selected groups.
2. Orders from one customer are not independent, so standard errors are built from
   customer totals, never from single orders.
"""
import numpy as np
import pandas as pd
from scipy import stats

Z = 1.959964
FREE, CONTROL = "free_delivery", "control"


# ---------------------------------------------------------------- building blocks
def split(users, col):
    return (users.loc[users.experiment_group == FREE, col].astype(float),
            users.loc[users.experiment_group == CONTROL, col].astype(float))


def diff_in_means(free, control):
    """Difference in means with a Welch 95% CI and p-value."""
    t = stats.ttest_ind(free, control, equal_var=False)
    ci = t.confidence_interval(0.95)
    return dict(free=free.mean(), control=control.mean(), diff=free.mean() - control.mean(),
                ci_low=ci.low, ci_high=ci.high, p_value=t.pvalue)


def lift(free, control):
    """% lift of free over control. CI comes from the log of the ratio (delta method)."""
    m1, m0 = free.mean(), control.mean()
    se = np.sqrt(free.var(ddof=1) / len(free) / m1**2 + control.var(ddof=1) / len(control) / m0**2)
    r = np.log(m1 / m0)
    return dict(lift_pct=100 * (m1 / m0 - 1),
                lift_low=100 * (np.exp(r - Z * se) - 1),
                lift_high=100 * (np.exp(r + Z * se) - 1),
                lift_p=2 * stats.norm.sf(abs(r / se)))


def ratio_diff(users, num, den):
    """Difference in a per-order average such as AOV (sum of num / sum of den).
    Uses the delta method on customer totals, so heavy users do not fake precision."""
    def one(group):
        x = users[users.experiment_group == group]
        r = x[num].sum() / x[den].sum()
        e = x[num] - r * x[den]
        return r, (e**2).sum() / x[den].sum()**2
    (r1, v1), (r0, v0) = one(FREE), one(CONTROL)
    se = np.sqrt(v1 + v0)
    return dict(free=r1, control=r0, diff=r1 - r0, ci_low=r1 - r0 - Z * se, ci_high=r1 - r0 + Z * se,
                p_value=2 * stats.norm.sf(abs((r1 - r0) / se)))


# ---------------------------------------------------------------- 1. was the split fair?
def check_randomisation(users):
    """Compare the two groups on everything known BEFORE launch."""
    n1, n0 = (users.experiment_group == FREE).sum(), (users.experiment_group == CONTROL).sum()
    split_p = stats.chisquare([n1, n0]).pvalue
    city_p = stats.chi2_contingency(pd.crosstab(users.city, users.experiment_group))[1]
    u = users.assign(pre_any=(users.pre_orders > 0).astype(float))
    rows = []
    for col, name in [("tenure_days", "Days since signup"),
                      ("pre_any", "Ordered at least once before launch"),
                      ("pre_orders", "Orders before launch"),
                      ("pre_gmv", "GMV before launch (Rs)"),
                      ("pre_discount", "Discount before launch (Rs)"),
                      ("pre_refund", "Refunds before launch (Rs)"),
                      ("pre_margin", "Margin before launch (Rs)")]:
        f, c = split(u, col)
        d = diff_in_means(f, c)
        d["std_diff"] = d["diff"] / np.sqrt((f.var() + c.var()) / 2)   # under 0.1 is the usual "balanced" line
        rows.append(dict(check=name, **d))
    return pd.DataFrame(rows), dict(n_free=int(n1), n_control=int(n0), split_p=split_p, city_p=city_p)


# ---------------------------------------------------------------- 2. what did free delivery change?
def effects(users):
    u = users.assign(tried=(users.night_orders > 0).astype(float),
                     repeated=(users.night_orders >= 2).astype(float),
                     total_margin=users.night_margin + users.day_margin)
    rows = []

    def per_user(col, name, unit):
        f, c = split(u, col)
        rows.append(dict(metric=name, unit=unit, **diff_in_means(f, c), **lift(f, c)))

    def per_order(num, den, name, unit):
        r = ratio_diff(u, num, den)
        rows.append(dict(metric=name, unit=unit, **r, lift_pct=100 * (r["free"] / r["control"] - 1)))

    per_user("tried", "Conversion: customers with 1+ night order", "share")
    per_user("repeated", "Customers with 2+ night orders", "share")
    per_user("night_orders", "Frequency: night orders per assigned customer", "orders")
    per_order("night_gmv", "night_orders", "AOV of night orders", "Rs")
    per_order("night_margin", "night_orders", "Margin per night order, before store cost", "Rs")
    per_order("night_margin_full", "night_orders", "Margin per night order, after store cost", "Rs")
    per_user("night_margin", "Night margin per assigned customer, before store cost", "Rs")
    per_user("day_orders", "Day orders per assigned customer", "orders")
    per_user("total_margin", "Day + night margin per assigned customer, before store cost", "Rs")
    return pd.DataFrame(rows)


def adjusted_lift(users):
    """Same effect after adjusting for city, tenure and pre-launch ordering.
    If a chance imbalance were driving the result, this number would move."""
    import statsmodels.api as sm      # imported here so the dashboard does not need statsmodels
    y = users.night_orders.astype(float)
    X = pd.DataFrame({"free": (users.experiment_group == FREE).astype(float),
                      "pre_orders": users.pre_orders.astype(float),
                      "pre_any": (users.pre_orders > 0).astype(float),
                      "tenure": users.tenure_days.astype(float)}).join(
        pd.get_dummies(users.city, drop_first=True).astype(float))
    fit = sm.OLS(y, sm.add_constant(X)).fit(cov_type="HC1")
    base = y[users.experiment_group == CONTROL].mean()
    lo, hi = fit.conf_int().loc["free"]
    return dict(lift_pct=100 * fit.params["free"] / base, lift_low=100 * lo / base, lift_high=100 * hi / base)


def permutation_p(users, col="night_orders", n=5000, seed=11):
    """Shuffle the group labels n times. How often does chance alone give a gap this big?"""
    rng = np.random.default_rng(seed)
    y = users[col].to_numpy(float)
    k = int((users.experiment_group == FREE).sum())
    real = abs(diff_in_means(*split(users, col))["diff"])
    total, hits = y.sum(), 0
    for _ in range(n):
        s = rng.permutation(y)[:k].sum()
        hits += abs(s / k - (total - s) / (len(y) - k)) >= real
    return (hits + 1) / (n + 1)


def holm(p_values):
    """Adjust p-values for testing several metrics at once (Holm's step-down method)."""
    order, m, adjusted, running = np.argsort(p_values), len(p_values), np.empty(len(p_values)), 0.0
    for rank, i in enumerate(order):
        running = max(running, (m - rank) * p_values[i])
        adjusted[i] = min(1.0, running)
    return adjusted


# ---------------------------------------------------------------- 3. does it last?
def weekly_lift(user_week):
    rows = []
    for week, w in user_week.groupby("week_no"):
        f, c = split(w, "night_orders")
        fm, cm = split(w, "night_margin")
        m = diff_in_means(fm, cm)
        rows.append(dict(week_no=week, free=f.mean(), control=c.mean(), **lift(f, c),
                         margin_diff=m["diff"], margin_low=m["ci_low"], margin_high=m["ci_high"]))
    return pd.DataFrame(rows)


def lift_over(user_week, weeks):
    w = user_week[user_week.week_no.isin(weeks)].groupby(["customer_id", "experiment_group"], as_index=False).night_orders.sum()
    return lift(*split(w, "night_orders"))


def novelty_test(user_week):
    """Poisson model of weekly night orders. The free x week term says how fast the lift changes.
    Standard errors are clustered by customer because the same person appears 8 times."""
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    d = user_week.assign(free=(user_week.experiment_group == FREE).astype(int), week=user_week.week_no - 9)
    fit = smf.glm("night_orders ~ free * week", data=d, family=sm.families.Poisson()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(d.customer_id)[0]})
    lo, hi = fit.conf_int().loc["free:week"]
    return dict(weekly_change_pct=100 * (np.exp(fit.params["free:week"]) - 1),
                low=100 * (np.exp(lo) - 1), high=100 * (np.exp(hi) - 1), p_value=fit.pvalues["free:week"],
                control_trend_pct=100 * (np.exp(fit.params["week"]) - 1), control_trend_p=fit.pvalues["week"])


# ---------------------------------------------------------------- 4. did it pay?
def payback(users, fee=25.0):
    f, c = users[users.experiment_group == FREE], users[users.experiment_group == CONTROL]
    per_order_free = f.night_margin.sum() / f.night_orders.sum()
    per_order_control = c.night_margin.sum() / c.night_orders.sum()
    expected = c.night_orders.mean() * len(f)          # what the free group would have ordered anyway
    extra = f.night_orders.sum() - expected
    waived = fee * f.night_orders.sum()
    m = diff_in_means(f.night_margin, c.night_margin)
    return dict(margin_per_free_order=per_order_free, margin_per_paid_order=per_order_control,
                breakeven_lift_pct=100 * (per_order_control / per_order_free - 1),
                extra_orders=extra, fee_waived=waived, cost_per_extra_order=waived / extra,
                net_cost=m["diff"] * len(f), net_cost_low=m["ci_low"] * len(f), net_cost_high=m["ci_high"] * len(f))
