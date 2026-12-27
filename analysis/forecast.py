"""4-week night demand forecast (weeks 17 to 20) and what each plan would earn.

Demand is modelled as two groups of customers:
  control : a flat weekly level (no trend is visible, no weekday pattern is visible)
  free    : the same level x (1 + lift), where the lift fades a little every week
That is all 8 weeks of data can support. It is also what lets us ask "what if everyone pays?".
"""
import numpy as np
import pandas as pd
from scipy.optimize import minimize

FREE, CONTROL = "free_delivery", "control"


def fit_two_groups(control, free, size_ratio):
    """Poisson maximum likelihood. Returns weekly control level, starting lift, fade speed."""
    x = np.arange(len(control))

    def loss(p):
        level, lift0, fade = np.exp(p)
        mu_c = np.full(len(x), level)
        mu_f = level * size_ratio * (1 + lift0 * np.exp(-fade * x))
        return (mu_c - control * np.log(mu_c)).sum() + (mu_f - free * np.log(mu_f)).sum()

    start = np.log([np.mean(control), 0.35, 0.2])
    return np.exp(minimize(loss, start, method="Nelder-Mead", options=dict(xatol=1e-6, fatol=1e-6, maxiter=4000)).x)


def project(params, size_ratio, n_seen, horizon):
    level, lift0, fade = params
    x = np.arange(n_seen, n_seen + horizon)
    return np.full(horizon, level), level * size_ratio * (1 + lift0 * np.exp(-fade * x))


def backtest(weekly, size_ratio):
    """Hide the last weeks, forecast them, compare with what happened. Three simple rivals included."""
    rows = []
    for last_seen in range(11, 16):
        seen = weekly.loc[:last_seen]
        actual = weekly.loc[last_seen + 1:last_seen + 4].sum(axis=1).to_numpy(float)
        h, total = len(actual), seen.sum(axis=1).to_numpy(float)
        c, f = project(fit_two_groups(seen[CONTROL].to_numpy(float), seen[FREE].to_numpy(float), size_ratio), size_ratio, len(seen), h)
        slope = np.polyfit(np.arange(len(total)), total, 1)
        guesses = {"Two-group model": c + f,
                   "Repeat last week": np.repeat(total[-1], h),
                   "Average so far": np.repeat(total.mean(), h),
                   "Straight-line trend": np.polyval(slope, np.arange(len(total), len(total) + h))}
        for name, g in guesses.items():
            rows.append(dict(last_week_seen=last_seen, weeks_ahead=h, method=name,
                             error_pct=100 * np.abs(g - actual).sum() / actual.sum(),
                             bias_pct=100 * (g - actual).sum() / actual.sum()))
    return pd.DataFrame(rows)


def forecast(user_week, n_users, horizon=4, sims=1000, seed=5):
    """Point forecast plus 95% range. The range covers who happened to be in the sample,
    the fitted parameters and ordinary week-to-week noise. It does not cover a change in the market."""
    wide = {g: user_week[user_week.experiment_group == g].pivot(index="customer_id", columns="week_no", values="night_orders").to_numpy(float)
            for g in (CONTROL, FREE)}
    sums = {g: m.sum(axis=0) for g, m in wide.items()}
    cov = {g: np.cov(m, rowvar=False) * len(m) for g, m in wide.items()}
    ratio = n_users[FREE] / n_users[CONTROL]
    all_users = n_users[FREE] + n_users[CONTROL]
    noise = max(1.0, ((sums[CONTROL] - sums[CONTROL].mean())**2 / sums[CONTROL].mean()).sum() / (len(sums[CONTROL]) - 1))

    params = fit_two_groups(sums[CONTROL], sums[FREE], ratio)
    c, f = project(params, ratio, 8, horizon)
    point = {"Test keeps running (half free)": c + f, "Everyone pays Rs 25": c / n_users[CONTROL] * all_users}

    rng, draws = np.random.default_rng(seed), {k: [] for k in point}
    for _ in range(sims):
        sc = rng.multivariate_normal(sums[CONTROL], cov[CONTROL])
        sf = rng.multivariate_normal(sums[FREE], cov[FREE])
        c, f = project(fit_two_groups(sc, sf, ratio), ratio, 8, horizon)
        for k, mu in {"Test keeps running (half free)": c + f, "Everyone pays Rs 25": c / n_users[CONTROL] * all_users}.items():
            draws[k].append(mu + rng.normal(0, np.sqrt(noise * mu)))
    rows, totals = [], []
    for k, p in point.items():
        d = np.array(draws[k])
        for i in range(horizon):
            rows.append(dict(plan=k, week_no=17 + i, orders=p[i], low=np.percentile(d[:, i], 2.5), high=np.percentile(d[:, i], 97.5)))
        totals.append(dict(plan=k, orders=p.sum(), low=np.percentile(d.sum(axis=1), 2.5), high=np.percentile(d.sum(axis=1), 97.5)))
    return pd.DataFrame(rows), pd.DataFrame(totals), dict(level=params[0], lift0=params[1], fade=params[2], noise=noise)


# ---------------------------------------------------------------- what each plan earns
PLANS = {
    "Today: half free, 16 stores": None,
    "Everyone pays Rs 25, 16 stores": dict(Bengaluru=4, Mumbai=4, Gurugram=4, Hyderabad=4),
    "Everyone pays, close Gurugram and Hyderabad nights, 8 stores": dict(Bengaluru=4, Mumbai=4, Gurugram=0, Hyderabad=0),
    "Now: everyone pays, 2 stores each in Gurugram and Hyderabad, 12 stores": dict(Bengaluru=4, Mumbai=4, Gurugram=2, Hyderabad=2),
    "Then: also 3 stores each in Bengaluru and Mumbai, 10 stores": dict(Bengaluru=3, Mumbai=3, Gurugram=2, Hyderabad=2),
}


def plan_pnl(users, store_cost=2300.0, nights=56, kept=1.0, extra_cost_per_order=0.0, sims=1000, seed=3):
    """8-week night P&L if all customers behaved like the paying (control) group in their city.
    kept = share of orders that survive when a city runs fewer night stores."""
    ctl = users[users.experiment_group == CONTROL]
    city_size = users.city.value_counts()
    stats_by_city = {c: (g[["night_margin", "night_orders"]].mean().to_numpy(),
                         g[["night_margin", "night_orders"]].cov().to_numpy() / len(g)) for c, g in ctl.groupby("city")}
    rng, rows = np.random.default_rng(seed), []
    for name, stores in PLANS.items():
        if stores is None:
            margin, orders = users.night_margin.sum(), users.night_orders.sum()
            pnl = margin - extra_cost_per_order * orders - 16 * nights * store_cost
            rows.append(dict(plan=name, stores=16, orders=orders, pnl=pnl, per_order=pnl / orders,
                             orders_per_store_night=orders / nights / 16, low=np.nan, high=np.nan))
            continue
        pnl = orders = 0.0
        sim = np.zeros(sims)
        for city, k in stores.items():
            if k == 0:
                continue
            keep = kept if k < 4 else 1.0
            mean, cov = stats_by_city[city]
            m, o = mean * city_size[city] * keep
            d = rng.multivariate_normal(mean, cov, sims) * city_size[city] * keep
            pnl += m - extra_cost_per_order * o - k * nights * store_cost
            sim += d[:, 0] - extra_cost_per_order * d[:, 1] - k * nights * store_cost
            orders += o
        n = sum(stores.values())
        rows.append(dict(plan=name, stores=n, orders=orders, pnl=pnl, per_order=pnl / orders,
                         orders_per_store_night=orders / nights / n,
                         low=np.percentile(sim, 2.5), high=np.percentile(sim, 97.5)))
    return pd.DataFrame(rows)


def orders_we_can_lose(users, store_cost=2300.0, nights=56):
    """For the 'Now' plan: what share of Gurugram and Hyderabad night orders must stay
    (a) to beat closing those two cities at night, (b) for nights overall to stay above zero."""
    pnl = plan_pnl(users, store_cost, nights).set_index("plan").pnl
    closed, now = pnl.filter(like="close").iloc[0], pnl.filter(like="Now").iloc[0]
    cost = 4 * nights * store_cost
    margin = now - closed + cost            # what the two cities earn before store cost if every order stays
    return dict(must_keep_to_beat_closing_pct=100 * cost / margin, must_keep_to_stay_above_zero_pct=100 * (cost - closed) / margin)
