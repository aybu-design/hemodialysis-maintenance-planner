# -*- coding: utf-8 -*-
"""Charts that animate inside the browser (Plotly frames), so the slider moves them while it is dragged.

Nothing here talks to the server after the chart is drawn: Play, Stop, Restart and the date slider are part of the chart.
Each builder returns a plain dict that plotly.graph_objects.Figure accepts, so the module can be tested without plotly:

    python animated_charts.py --test
"""
import pandas as pd

TIER_COLOR = {"A": "#2E9E6B", "B": "#2F6FD0", "C": "#F08C00", "D": "#7B2CBF"}
BAND = "rgba(90,150,230,0.10)"


def iso(v):
    """Date text for the chart; None stays None (a gap in a line)."""
    if v is None or pd.isna(v):
        return None
    return pd.Timestamp(v).strftime("%Y-%m-%d")


def n0(x):
    return f"{x:,.0f}"


def controls(labels, delay_ms, top_px, plot_px, every=6):
    """Play, Restart and Stop buttons and a date slider, placed in the margin above the plot."""
    def anim(names, **kw):
        return [names, dict(mode="immediate", transition=dict(duration=0), **kw)]

    steps = [dict(method="animate", label=(lab if i % every == 0 else ""),
                  args=anim([lab], frame=dict(duration=0, redraw=True))) for i, lab in enumerate(labels)]
    slider = dict(active=len(labels) - 1, steps=steps, x=0, xanchor="left", len=1, y=1 + (top_px - 40) / plot_px,
                  yanchor="top", currentvalue=dict(visible=False), pad=dict(t=0, b=0, l=0, r=0),
                  ticklen=3, font=dict(size=10), transition=dict(duration=0))
    buttons = [
        dict(label="▶ Play", method="animate", args=anim(None, frame=dict(duration=delay_ms, redraw=True), fromcurrent=True)),
        dict(label="↺ Restart", method="animate", args=anim(None, frame=dict(duration=delay_ms, redraw=True), fromcurrent=False)),
        dict(label="■ Stop", method="animate", args=anim([None], frame=dict(duration=0, redraw=False))),
    ]
    menu = dict(type="buttons", direction="left", x=0, xanchor="left", y=1 + (top_px - 4) / plot_px, yanchor="top",
                showactive=False, pad=dict(t=0, b=0, l=0, r=0), buttons=buttons)
    return slider, menu


def assemble(build, cuts, labels, layout, delay_ms, top_px, plot_px):
    """Figure dict: the last state is shown first, every cut is one frame."""
    data0, lay0 = build(cuts[-1])
    frames = []
    for c, lab in zip(cuts, labels):
        d, lay = build(c)
        frames.append(dict(name=lab, data=d, traces=list(range(len(d))), layout=lay))
    slider, menu = controls(labels, delay_ms, top_px, plot_px)
    lay = dict(layout)
    lay.update(lay0)
    lay["sliders"] = [slider]
    lay["updatemenus"] = [menu]
    return dict(data=data0, layout=lay, frames=frames)


def info_note(text, plot_px):
    return dict(xref="paper", yref="paper", x=1.0, xanchor="right", y=1 + 6 / plot_px, yanchor="bottom", showarrow=False,
                text=text, font=dict(size=12, color="#123F78"), align="right")


def band_shapes(ref, end, xref="x", yref="paper"):
    return [dict(type="rect", xref=xref, yref=yref, x0=iso(ref), x1=iso(end), y0=0, y1=1, fillcolor=BAND, line=dict(width=0),
                 layer="below"),
            dict(type="line", xref=xref, yref=yref, x0=iso(ref), x1=iso(ref), y0=0, y1=1,
                 line=dict(color="#123F78", width=1.5, dash="dash"))]


def cut_shapes(cut, xrefs, yrefs):
    return [dict(type="line", xref=x, yref=y, x0=iso(cut), x1=iso(cut), y0=0, y1=1, line=dict(color="#E8590C", width=2))
            for x, y in zip(xrefs, yrefs)]


# ------------------------------------------------------------------------------------------------ single machine
def single_machine(sm, split_by_limit, start, ref, end, months, delay_ms, fails=(), height=470):
    """The 'days (or hours) since the last maintenance' sawtooth of one device. fails: dicts with x, y, man, cost."""
    top_px, bottom_px = 130, 50
    plot_px = height - top_px - bottom_px
    limit, unit = sm["limit"], ("h" if sm["use_hours"] else "days")
    top = max([limit * 1.25] + [m["y"] * 1.1 for m in sm["marks"]])
    cuts = [pd.Timestamp(m + "-01") + pd.offsets.MonthEnd(0) for m in months]
    labels = [pd.Timestamp(m + "-01").strftime("%b %Y") for m in months]

    def build(cut):
        final = cut >= end
        keep = [i for i, x in enumerate(sm["x"]) if x <= cut]
        xs, ys = [sm["x"][i] for i in keep], [sm["y"][i] for i in keep]
        ok_x, ok_y, hi_x, hi_y = split_by_limit(xs, ys, limit) if xs else ([], [], [], [])
        data = [dict(type="scatter", mode="lines", x=[iso(x) for x in ok_x], y=ok_y, line=dict(color="#51607A", width=1.6),
                     hoverinfo="skip", showlegend=False),
                dict(type="scatter", mode="lines", x=[iso(x) for x in hi_x], y=hi_y, line=dict(color="#D6336C", width=2.6),
                     hoverinfo="skip", showlegend=False)]
        marks = [m for m in sm["marks"] if m["x"] <= cut]
        for k in "ABCD":
            for filled in (True, False):
                mm = [m for m in marks if m["tier"] == k and m["filled"] == filled]
                data.append(dict(
                    type="scatter", mode="markers", x=[iso(m["x"]) for m in mm], y=[m["y"] for m in mm], showlegend=False,
                    marker=dict(size=11, symbol="circle", color=TIER_COLOR[k] if filled else "#FFFFFF",
                                line=dict(width=2, color=TIER_COLOR[k])),
                    text=[f'<b>Tier {m["label"]}</b> · {m["x"]:%d %b %Y} ({"Plan" if m["plan"] else "Record"})<br>'
                          f'{m["man"]:g} man-hours · {n0(m["cost"])} TL<br>{m["why"]}' for m in mm],
                    hovertemplate="%{text}<extra></extra>"))
        ff = [f for f in fails if f["x"] <= cut]
        data.append(dict(type="scatter", mode="markers", x=[iso(f["x"]) for f in ff], y=[f["y"] for f in ff], showlegend=False,
                         marker=dict(size=13, symbol="circle", color="#111111", line=dict(width=1.2, color="#FFFFFF")),
                         text=[f'<b>Failure</b> · {f["x"]:%d %b %Y}<br>{f["man"]:.1f} man-hours · {n0(f["cost"])} TL' for f in ff],
                         hovertemplate="%{text}<extra></extra>"))
        last = marks[-1] if marks else None
        info = (f'<b>{cut:%d %b %Y}</b> ({"plan" if cut > ref else "records"}) · maintenance so far: {len(marks)}'
                f' · last: {last["label"] + " " + format(last["x"], "%d %b %Y") if last else "-"}'
                f' · cost so far: {n0(sum(m["cost"] for m in marks))} TL · failures: {len(ff)}')
        shapes = band_shapes(ref, end) + [dict(type="line", xref="paper", yref="y", x0=0, x1=1, y0=limit, y1=limit,
                                               line=dict(color="#D6336C", width=1.2, dash="dot"))]
        if not final:
            shapes += cut_shapes(cut, ["x"], ["paper"])
        notes = [dict(xref="paper", yref="y", x=0.003, y=limit, text=f'Due: tier {sm["base"]} limit ({n0(limit)} {unit})',
                      showarrow=False, xanchor="left", yanchor="bottom", font=dict(size=10, color="#D6336C")),
                 info_note(info, plot_px)]
        return data, dict(shapes=shapes, annotations=notes)

    layout = dict(height=height, margin=dict(l=10, r=10, t=top_px, b=bottom_px), plot_bgcolor="white", hovermode="closest",
                  showlegend=False,
                  xaxis=dict(range=[iso(start), iso(end)], type="date", dtick="M3", tickformat="%b<br>%Y", gridcolor="#E5E9F0"),
                  yaxis=dict(range=[-top * 0.04, top], gridcolor="#EEF1F6",
                             title=("Hours" if sm["use_hours"] else "Days") + " since last maintenance"))
    return assemble(build, cuts, labels, layout, delay_ms, top_px, plot_px)


# ------------------------------------------------------------------------------------------------ whole fleet
def fleet(ev, ar, codes, months, start, ref, end, delay_ms, plan_h, fail_h, cost_m):
    """Two cumulative curves on top, one timeline row per device below. ev needs: date, code, tier, label, hours, cost_tl;
    ar needs: date, code, hours, cost_tl, downtime_hours."""
    n = len(codes)
    pos = {c: i for i, c in enumerate(codes)}
    top_px, bottom_px = 130, 20
    h1, gap1, h2, gap2, h3 = 120, 40, 120, 60, 22 * n + 20
    plot_px = h1 + gap1 + h2 + gap2 + h3
    height = top_px + plot_px + bottom_px

    def dom(off, h):
        return [1 - (off + h) / plot_px, 1 - off / plot_px]

    d1, d2, d3 = dom(0, h1), dom(h1 + gap1, h2), dom(h1 + gap1 + h2 + gap2, h3)
    msize = 7 if n > 30 else 9
    cuts = [pd.Timestamp(m + "-01") + pd.offsets.MonthEnd(0) for m in months]
    labels = [pd.Timestamp(m + "-01").strftime("%b %Y") for m in months]
    cum_h = (plan_h + fail_h).cumsum()
    cum_c = cost_m.cumsum()
    month_x = [iso(c) for c in cuts]

    def build(cut):
        final = cut >= end
        e, f = ev[ev["date"] <= cut], ar[ar["date"] <= cut]
        k = sum(1 for c in cuts if c <= cut)
        data = [dict(type="scatter", mode="lines", x=month_x[:k], y=list(cum_h.values[:k]), xaxis="x", yaxis="y",
                     line=dict(color="#257DE0", width=2), hoverinfo="skip", showlegend=False),
                dict(type="scatter", mode="lines", x=month_x[:k], y=list(cum_c.values[:k]), xaxis="x2", yaxis="y2",
                     line=dict(color="#123F78", width=2), hoverinfo="skip", showlegend=False)]
        for t in "DCBA":
            d = e[e["tier"] == t]
            data.append(dict(type="scatter", mode="markers", x=[iso(x) for x in d["date"]], y=[pos[c] for c in d["code"]],
                             xaxis="x3", yaxis="y3", showlegend=False,
                             marker=dict(size=msize, symbol="circle", color=TIER_COLOR[t], opacity=0.95,
                                         line=dict(width=0.8, color="#FFFFFF")),
                             text=[f'<b>{c}</b><br>{x:%d %b %Y}<br>Tier {t} ({lab}) · {h:.1f} man-hours · {n0(co)} TL'
                                   for c, x, lab, h, co in zip(d["code"], d["date"], d["label"], d["hours"], d["cost_tl"])],
                             hovertemplate="%{text}<extra></extra>"))
        data.append(dict(type="scatter", mode="markers", x=[iso(x) for x in f["date"]], y=[pos[c] for c in f["code"]],
                         xaxis="x3", yaxis="y3", showlegend=False,
                         marker=dict(size=msize + 3, symbol="circle", color="#111111", line=dict(width=0.8, color="#FFFFFF")),
                         text=[f'<b>{c}</b><br>{x:%d %b %Y}<br>Failure · {h:.1f} man-hours · {n0(co)} TL · {dw:.0f} h down'
                               for c, x, h, co, dw in zip(f["code"], f["date"], f["hours"], f["cost_tl"], f["downtime_hours"])],
                         hovertemplate="%{text}<extra></extra>"))
        shapes = []
        for xr, yr in (("x", "y domain"), ("x2", "y2 domain"), ("x3", "y3 domain")):
            shapes += band_shapes(ref, end, xr, yr)
        if not final:
            shapes += cut_shapes(cut, ["x", "x2", "x3"], ["y domain", "y2 domain", "y3 domain"])
        info = (f'<b>{cut:%d %b %Y}</b> ({"plan" if cut > ref else "records"}) · maintenance done (records): '
                f'{int((e["date"] <= ref).sum())} · planned: {int((e["date"] > ref).sum())} · failures: {len(f)}'
                f' · man-hours: {n0(float(e["hours"].sum() + f["hours"].sum()))} · cost: {n0(float(e["cost_tl"].sum() + f["cost_tl"].sum()))} TL')
        notes = [info_note(info, plot_px),
                 dict(xref="paper", yref="paper", x=0.003, y=d1[1], text="<b>Cumulative man-hours</b>", showarrow=False,
                      xanchor="left", yanchor="top", font=dict(size=11, color="#51607A")),
                 dict(xref="paper", yref="paper", x=0.003, y=d2[1], text="<b>Cumulative cost (TL)</b>", showarrow=False,
                      xanchor="left", yanchor="top", font=dict(size=11, color="#51607A"))]
        return data, dict(shapes=shapes, annotations=notes)

    rng = [iso(start), iso(end)]
    ax = dict(range=rng, type="date", gridcolor="#E5E9F0")
    layout = dict(
        height=height, margin=dict(l=10, r=10, t=top_px, b=bottom_px), plot_bgcolor="white", hovermode="closest", showlegend=False,
        xaxis=dict(ax, anchor="y", showticklabels=False),
        xaxis2=dict(ax, anchor="y2", showticklabels=False),
        xaxis3=dict(ax, anchor="y3", side="top", dtick="M3", tickformat="%b<br>%Y"),
        yaxis=dict(domain=d1, anchor="x", range=[0, float(cum_h.max()) * 1.05 + 1], gridcolor="#EEF1F6"),
        yaxis2=dict(domain=d2, anchor="x2", range=[0, float(cum_c.max()) * 1.05 + 1], gridcolor="#EEF1F6"),
        yaxis3=dict(domain=d3, anchor="x3", range=[n - 0.5, -0.5], tickmode="array", tickvals=list(range(n)),
                    ticktext=list(codes), gridcolor="#EEF1F6", automargin=True))
    return assemble(build, cuts, labels, layout, delay_ms, top_px, plot_px)


# ------------------------------------------------------------------------------------------------ due-date calculator
def fill_chart(chart, events, tier_names, ref_start, months_cuts, labels, delay_ms, height=430):
    """Threshold fill per tier (percent) with a dot on every maintenance. chart: DataFrame (date index, 'Tier X' columns);
    events: list of dicts with date, tier, cost."""
    top_px, bottom_px = 130, 40
    plot_px = height - top_px - bottom_px
    ev = pd.DataFrame(events) if events else pd.DataFrame(columns=["date", "tier", "cost"])
    if len(ev):
        ev["date"] = pd.to_datetime(ev["date"])
    top = max(110.0, float(chart.max().max()) * 1.05 if chart.size else 110.0)

    def build(cut):
        shown = chart[chart.index <= cut]
        data = []
        for k in tier_names:
            col = f"Tier {k}"
            data.append(dict(type="scatter", mode="lines", x=[iso(x) for x in shown.index],
                             y=[None if pd.isna(v) else float(v) for v in shown[col]], name=f"Tier {k}", showlegend=True,
                             line=dict(color=TIER_COLOR.get(k, "#555"), width=2), hovertemplate="%{y:.0f} %<extra>Tier " + k + "</extra>"))
        done = ev[ev["date"] <= cut] if len(ev) else ev
        for k in tier_names:
            d = done[done["tier"] == k] if len(done) else done
            data.append(dict(type="scatter", mode="markers", x=[iso(x) for x in d["date"]] if len(d) else [],
                             y=[100] * len(d), showlegend=False,
                             marker=dict(size=12, color=TIER_COLOR.get(k, "#555"), line=dict(width=2, color="#FFFFFF")),
                             text=[f'<b>Maintenance: tier {k}</b><br>{x:%d %b %Y} · {n0(c)} TL' for x, c in zip(d["date"], d["cost"])] if len(d) else [],
                             hovertemplate="%{text}<extra></extra>"))
        info = (f'<b>{cut:%d %b %Y}</b> · maintenance done so far: {len(done)}'
                f' · cost so far: {n0(float(done["cost"].sum())) if len(done) else "0"} TL')
        shapes = [dict(type="line", xref="paper", yref="y", x0=0, x1=1, y0=100, y1=100, line=dict(color="#D6336C", width=1.2, dash="dot"))]
        if cut < chart.index.max():
            shapes += cut_shapes(cut, ["x"], ["paper"])
        return data, dict(shapes=shapes, annotations=[info_note(info, plot_px)])

    layout = dict(height=height, margin=dict(l=10, r=10, t=top_px, b=bottom_px), plot_bgcolor="white", hovermode="closest",
                  showlegend=True, legend=dict(orientation="h", y=-0.12),
                  xaxis=dict(range=[iso(chart.index.min()), iso(chart.index.max())], type="date", gridcolor="#E5E9F0"),
                  yaxis=dict(range=[0, top], gridcolor="#EEF1F6", title="Share of the limit used (%)"))
    return assemble(build, months_cuts, labels, layout, delay_ms, top_px, plot_px)


if __name__ == "__main__":
    import json
    import sys
    if "--test" in sys.argv:
        s, l = controls(["a", "b", "c"], 200, 130, 300)
        assert len(s["steps"]) == 3 and s["active"] == 2
        assert iso(pd.NaT) is None and iso("2026-12-31 05:00") == "2026-12-31"
        print("ALL TESTS PASSED")
