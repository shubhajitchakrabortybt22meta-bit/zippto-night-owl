"""Chart builders. Color always means the same thing: indigo = night, marigold = day,
green = free delivery, gray = control, red = below zero or below target."""
import math

import plotly.graph_objects as go

from dashboard.data import METRICS, fmt

INK, MUTED, GRID, AXIS = "#1b1c2b", "#5c5f77", "#e8e9f2", "#bfc2d4"
NIGHT, DAY, FREE, CONTROL, LOSS = "#3f4cc4", "#f2a600", "#00b894", "#8b8fa3", "#dc3c3d"
PART_COLOR = {"Night": NIGHT, "Day": DAY}
FONT = "Anek Latin, sans-serif"
CONFIG = {"displayModeBar": False, "scrollZoom": False}


def rupee_ticks(low, high, kind, steps=5):
    """Round tick values with the minus sign in front of the rupee sign."""
    raw = (high - low) / steps or 1
    size = 10 ** math.floor(math.log10(raw))
    step = next(m * size for m in (1, 2, 2.5, 5, 10) if m * size >= raw)
    first, last = math.floor(low / step), math.ceil(high / step)
    values = [i * step for i in range(first, last + 1)]
    return dict(tickmode="array", tickvals=values, ticktext=["0" if v == 0 else short(v, kind) for v in values])


def short(v, kind):
    sign, a = ("−" if v < 0 else ""), abs(v)
    if kind in ("rs", "rs2"):
        return f"{sign}₹{a / 1e7:g}cr" if a >= 1e7 else f"{sign}₹{a / 1e5:g}L" if a >= 1e5 else f"{sign}₹{a:,.0f}"
    return f"{sign}{a:g}%" if kind == "pct" else f"{sign}{a:,.0f}"


def base(height=320, legend=True, **kw):
    fig = go.Figure()
    fig.update_layout(
        height=height, margin=dict(l=8, r=16, t=28 if legend else 8, b=8), paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family=FONT, size=14, color=INK), showlegend=legend, bargap=0.35, bargroupgap=0.08,
        legend=dict(orientation="h", x=0, y=1.02, xanchor="left", yanchor="bottom", font=dict(color=MUTED), traceorder="normal", itemclick=False, itemdoubleclick=False),
        hoverlabel=dict(bgcolor="white", bordercolor=AXIS, font=dict(family=FONT, size=14, color=INK)), **kw)
    fig.update_xaxes(showgrid=False, linecolor=AXIS, tickfont=dict(color=MUTED), title_font=dict(color=MUTED, size=13), automargin=True, fixedrange=True)
    fig.update_yaxes(gridcolor=GRID, zeroline=True, zerolinecolor=AXIS, zerolinewidth=1, tickfont=dict(color=MUTED),
                     title_font=dict(color=MUTED, size=13), automargin=True, fixedrange=True)
    return fig


def labels(values, kind):
    return [fmt(v, kind) for v in values]


def y_scale(fig, low, high, kind):
    pad = 0.08 * (high - low or 1)
    fig.update_yaxes(range=[low - pad if low < 0 else low, high + pad], **rupee_ticks(low, high, kind))
    return fig


def weeks_line(df, metric, launch_visible):
    kind = METRICS[metric]["fmt"]
    fig = base(hovermode="x unified")
    for part in ["Day", "Night"]:
        d = df[df.part == part]
        if d.empty:
            continue
        fig.add_scatter(x=d.week_no, y=d.value, name=part, mode="lines+markers", line=dict(color=PART_COLOR[part], width=2),
                        marker=dict(size=8, line=dict(color="white", width=2)), customdata=labels(d.value, kind),
                        hovertemplate="<b>%{customdata}</b>")
    if launch_visible:
        fig.add_vline(x=8.5, line=dict(color=MUTED, width=1.5, dash="6px,4px"), annotation_text="Nights launched", annotation_position="top left",
                      annotation_font=dict(color=MUTED, size=13))
    fig.update_xaxes(title_text="Week", dtick=1)
    lo, hi = df.value.min(), df.value.max()
    lo = 0 if kind in ("int", "rs") else min(lo, 0) if kind == "rs2" and lo < 0 else lo - 0.15 * (hi - lo or 1)
    return y_scale(fig, lo, hi, kind)


def hour_bars(df, metric):
    kind = METRICS[metric]["fmt"]
    fig = base(height=260, legend=True)
    for part in ["Night", "Day"]:
        d = df[df.part == part]
        if not d.empty:
            fig.add_bar(x=d.hour_ist, y=d.value, name=part, marker=dict(color=PART_COLOR[part], cornerradius=4), customdata=labels(d.value, kind),
                        hovertemplate="%{x:02d}:00 to %{x:02d}:59<br><b>%{customdata}</b><extra></extra>")
    fig.update_xaxes(title_text="Hour of day (IST)", tickvals=list(range(24)), ticktext=[f"{h:02d}" for h in range(24)], range=[-0.6, 23.6])
    return y_scale(fig, min(0, df.value.min()), max(0, df.value.max()), kind)


def grouped_bars(df, name_col, metric, order=None, height=None, label_room=0.1):
    """Horizontal night and day bars per city or store. Clicking a bar drills in."""
    kind = METRICS[metric]["fmt"]
    names = order or sorted(df[name_col].unique())
    fig = base(height=height or 70 + 62 * len(names), legend=True)
    for part in ["Night", "Day"]:
        d = df[df.part == part].set_index(name_col).reindex(names).dropna(subset=["value"])
        if d.empty:
            continue
        fig.add_bar(y=d.index, x=d.value, name=part, orientation="h", marker=dict(color=PART_COLOR[part], cornerradius=4),
                    text=labels(d.value, kind), textposition="outside", textfont=dict(color=INK), cliponaxis=False,
                    customdata=d.index, hovertemplate="%{y}<br><b>%{text}</b><extra>" + part + "</extra>")
    fig.update_layout(margin_r=24)
    fig.update_yaxes(autorange="reversed", showgrid=False, zeroline=False, tickfont=dict(color=INK, size=14), categoryorder="array", categoryarray=names)
    low, high = min(0, df.value.min()), max(0, df.value.max())
    room = label_room * (high - low or 1)
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=AXIS, range=[low - room if low < 0 else 0, high + room], **rupee_ticks(low, high, kind))
    return fig


def date_points(df, metric):
    kind = METRICS[metric]["fmt"]
    fig = base(height=340)
    for part in ["Day", "Night"]:
        d = df[df.part == part]
        if d.empty:
            continue
        fig.add_scatter(x=d.order_date, y=d.value, name=part, mode="lines+markers", line=dict(color=PART_COLOR[part], width=2),
                        marker=dict(size=9, line=dict(color="white", width=2)), text=labels(d.value, kind), customdata=d.order_date.astype(str),
                        hovertemplate="%{x|%a %d %b}<br><b>%{text}</b><extra>" + part + "</extra>")
    lo, hi = df.value.min(), df.value.max()
    return y_scale(fig, min(lo, 0) if kind in ("int", "rs") or lo < 0 else lo, hi, kind)


def margin_steps(s, part):
    """Rupees per order, step by step. s is one row of averages."""
    color = PART_COLOR[part]
    steps = [("22% of sales", s.goods_margin, color), ("Delivery fee", s.delivery_fee, color), ("Rider", -s.rider_cost, CONTROL),
             ("Packaging", -s.packaging_cost, CONTROL), ("Night store", -s.store_cost, CONTROL)]
    fig, level = base(height=330, legend=False), 0.0
    for name, change, c in steps:
        if name == "Night store" and part == "Day":
            continue
        fig.add_bar(x=[name], y=[change], base=[level], marker=dict(color=c), text=[fmt(change, "rs2")], textposition="outside", textfont=dict(color=INK),
                    cliponaxis=False, hovertemplate=f"{name}<br><b>{fmt(change, 'rs2')}</b><extra></extra>")
        level += change
    fig.add_bar(x=["Margin left"], y=[level], marker=dict(color=LOSS if level < 0 else INK), text=[f"<b>{fmt(level, 'rs2')}</b>"], textposition="outside",
                textfont=dict(color=INK), cliponaxis=False, hovertemplate=f"Margin left<br><b>{fmt(level, 'rs2')}</b><extra></extra>")
    fig.update_layout(bargap=0.4, barmode="overlay")
    fig.update_yaxes(range=[-45, 165], **rupee_ticks(0, 150, "rs2", 3))
    return fig


def margin_heatmap(df, bands, cities):
    grid = df.pivot(index="hour_band", columns="city", values="value").reindex(index=[b for b in bands if b in set(df.hour_band)],
                                                                             columns=[c for c in cities if c in set(df.city)])
    text = [[fmt(v, "rs2") for v in row] for row in grid.to_numpy()]
    fig = base(height=70 + 44 * len(grid), legend=False)
    fig.add_heatmap(z=grid.to_numpy(), x=list(grid.columns), y=list(grid.index), text=text, texttemplate="%{text}", xgap=2, ygap=2, zmid=0, zmin=-110, zmax=110,
                    colorscale=[[0, "#ec8a8a"], [0.5, "#f1f1f3"], [1, "#9dc8f7"]], showscale=False, textfont=dict(color=INK, size=14),
                    hovertemplate="%{x}, %{y}<br><b>%{text}</b> per order<extra></extra>")
    fig.update_yaxes(autorange="reversed", showgrid=False, tickfont=dict(color=INK), ticks="")
    fig.update_xaxes(side="top", showline=False, tickfont=dict(color=INK), ticks="")
    return fig


def store_loads(df, needed):
    d = df.sort_values(["city_rank", "store_id"])
    fig = base(height=330, legend=False)
    enough = [v >= needed for v in d.orders_per_night]
    fig.add_bar(x=[d.city, "Store " + d.store_id.str[-2:]], y=d.orders_per_night, marker=dict(color=[NIGHT if e else "#c3c8ef" for e in enough], cornerradius=4),
                text=[f"{v:.0f}" for v in d.orders_per_night], textposition="inside", insidetextanchor="end", textangle=0, textfont=dict(color=["white" if e else INK for e in enough]),
                customdata=list(zip(d.store_id, [fmt(v, "rs2") for v in d.contribution_margin])),
                hovertemplate="%{customdata[0]}<br><b>%{y:.1f} orders a night</b><br>Margin per order %{customdata[1]}<extra></extra>")
    fig.add_hline(y=needed, line=dict(color=MUTED, width=1.5, dash="6px,4px"), annotation_text=f"Needed to break even: {needed:.0f}",
                  annotation_position="top right", annotation_font=dict(color=INK, size=13))
    fig.update_yaxes(title_text="Orders per store per night", range=[0, max(needed, d.orders_per_night.max()) * 1.2])
    return fig


def signed(v, digits=0):
    r = round(v, digits)
    return f"{'+' if r > 0 else '−' if r < 0 else ''}{abs(r):.{digits}f}%"


def lift_line(df, breakeven):
    fig = base(height=340, legend=False, hovermode="x unified")
    fig.add_scatter(x=df.week_no, y=df.lift_high, mode="lines", line=dict(width=0), hoverinfo="skip")
    fig.add_scatter(x=df.week_no, y=df.lift_low, mode="lines", line=dict(width=0), fill="tonexty", fillcolor="rgba(0,184,148,0.14)", hoverinfo="skip")
    fig.add_scatter(x=df.week_no, y=df.lift_pct, mode="lines+markers+text", line=dict(color=FREE, width=2), marker=dict(size=9, line=dict(color="white", width=2)),
                    text=[signed(v) if i in (0, len(df) - 1) else "" for i, v in enumerate(df.lift_pct)], textposition="top center", textfont=dict(color=INK),
                    customdata=[(signed(a, 1), signed(b, 1), signed(c, 1)) for a, b, c in zip(df.lift_pct, df.lift_low, df.lift_high)],
                    hovertemplate="<b>%{customdata[0]}</b> (95% range %{customdata[1]} to %{customdata[2]})<extra></extra>")
    if breakeven:
        fig.add_hline(y=breakeven, line=dict(color=MUTED, width=1.5, dash="6px,4px"), annotation_text=f"Lift needed to pay for the free fee: {breakeven:.0f}%",
                      annotation_position="top right", annotation_font=dict(color=INK, size=13))
    top = max(breakeven or 0, df.lift_high.max()) + 8
    fig.update_yaxes(ticksuffix="%", range=[min(-12, df.lift_low.min() - 3), top])
    fig.update_xaxes(title_text="Week (launch = 9)", dtick=1)
    return fig


def two_group_lines(df, y, suffix="%"):
    fig = base(height=300, hovermode="x unified")
    for g, name, c in [("free_delivery", "Free delivery", FREE), ("control", "Control", CONTROL)]:
        d = df[df.experiment_group == g]
        fig.add_scatter(x=d.week_no, y=d[y], name=name, mode="lines+markers", line=dict(color=c, width=2), marker=dict(size=8, line=dict(color="white", width=2)),
                        hovertemplate="<b>%{y:.1f}" + suffix + "</b>")
    fig.update_yaxes(ticksuffix=suffix, rangemode="tozero")
    fig.update_xaxes(title_text="Week (launch = 9)", dtick=1)
    return fig


def forecast_line(actual, fc):
    fig = base(height=340, hovermode="x unified")
    fig.add_scatter(x=actual.week_no, y=actual.night_orders, name="Actual", mode="lines+markers", line=dict(color=NIGHT, width=2),
                    marker=dict(size=8, line=dict(color="white", width=2)), hovertemplate="<b>%{y:,.0f}</b>")
    d = fc[fc.plan.str.startswith("Everyone")]
    fig.add_scatter(x=d.week_no, y=d.high, mode="lines", line=dict(width=0), hoverinfo="skip", showlegend=False)
    fig.add_scatter(x=d.week_no, y=d.low, mode="lines", line=dict(width=0), fill="tonexty", fillcolor="rgba(139,143,163,0.18)", hoverinfo="skip", name="95% range")
    fig.add_scatter(x=d.week_no, y=d.orders, name="Forecast, everyone pays ₹25", mode="lines+markers", line=dict(color=CONTROL, width=2),
                    marker=dict(size=8, line=dict(color="white", width=2)), hovertemplate="<b>%{y:,.0f}</b>")
    k = fc[fc.plan.str.startswith("Test")]
    fig.add_scatter(x=k.week_no, y=k.orders, name="Forecast, half still free", mode="lines+markers", line=dict(color=FREE, width=2),
                    marker=dict(size=8, line=dict(color="white", width=2)), hovertemplate="<b>%{y:,.0f}</b>")
    fig.update_yaxes(tickformat=",", range=[2500, 4500], title_text="Night orders per week")
    fig.update_xaxes(title_text="Week", dtick=1)
    return fig
