# -*- coding: utf-8 -*-
"""Extra charts and indicators for the Simulation tab.

  frame_summary : monthly labor hours (planned + failure) and cumulative cost (planned blue, failure black)
  frame_device  : single device, operating hours since the last maintenance (sawtooth), thresholds and maintenance/failure markers
  indicators    : maintenance, failures, labor hours, cost, availability for the past 2 years and the next 2 years

Does not draw the screen; app.py calls it. The failure data is the output of failure_sim.simulate (simulated).
"""
from __future__ import annotations

import io
from datetime import date as Date, timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

import maintenance_planner as bp
import simulation as sim
import simulation_figures as sim_figures

COLOR = sim_figures.COLOR_TIER
TEXT, SECONDARY, GRID, PAST_BASE = sim_figures.TEXT, sim_figures.SECONDARY, sim_figures.GRID, sim_figures.PAST_BASE
PLAN_BLUE, FAILURE_BLACK = "#257de0", "#191919"


def _profile(data: bp.Data, code: str) -> str:
    return data.variant_df.loc[data.device.loc[code, "variant_id"], "profile"]


def _plan_ol(data: bp.Data, ol: pd.DataFrame) -> pd.DataFrame:
    """Adds the profile and tier duration to the planned events."""
    o = ol.copy()
    prof = o["code"].map(lambda k: _profile(data, k))
    o["duration_hours"] = [data.tiers[p][k]["duration"] for p, k in zip(prof, o["tier"])]
    return o


def indicators(data: bp.Data, s: dict, ar: pd.DataFrame) -> pd.DataFrame:
    """KPI table for two periods. Availability = 1 - (planned duration + failure downtime) / (devices × days × 24)."""
    o = _plan_ol(data, s["events"])
    n = len(data.device)
    row = []
    for period_o, period_a in (("Past (record)", "Past (simulated)"), ("Future (plan)", "Future (simulated)")):
        p, a = o[o["period"] == period_o], ar[ar["period"] == period_a]
        day = 730
        downtime = p["duration_hours"].sum() + a["downtime_hours"].sum()
        row.append(dict(
            period="Past 2 years" if period_o.startswith("Past") else "Next 2 years",
            planned_maintenance=len(p), failure=len(a),
            labor_hours=round(p["mech_hours"].sum() + p["elec_hours"].sum() + a["labor_hours"].sum()),
            cost_tl=round(p["cost_tl"].sum() + a["cost_tl"].sum()),
            planned_cost_tl=round(p["cost_tl"].sum()), failure_cost_tl=round(a["cost_tl"].sum()),
            availability=1 - downtime / (n * day * 24)))
    return pd.DataFrame(row)


def _png(fig) -> bytes:
    b = io.BytesIO()
    fig.savefig(b, format="png", bbox_inches="tight")
    plt.close(fig)
    return b.getvalue()


def _month_end(month: str) -> Date:
    p = pd.Period(month, "M")
    return p.end_time.date()


def frame_summary(data: bp.Data, s: dict, ar: pd.DataFrame, n_past: int, i: int) -> bytes:
    """Up to month i: monthly labor hours (planned mechanical, planned electronic, failure) and cumulative cost."""
    a = s["monthly"]
    month_listing = list(a["month"])
    n = len(month_listing)
    mid = ar.groupby("month").agg(labor=("labor_hours", "sum"), cost=("cost_tl", "sum")).reindex(month_listing).fillna(0)
    x = np.arange(n)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.8, 3.8), dpi=100, gridspec_kw=dict(wspace=0.18))
    for ax in (ax1, ax2):
        ax.axvspan(-0.5, n_past - 0.5, color=PAST_BASE, zorder=0)
        ax.axvline(n_past - 0.5, color="#999999", lw=1, ls=(0, (4, 3)), zorder=1)
        ax.axvline(i, color="#b00020", lw=1.2, zorder=4)
        ax.set_xlim(-0.5, n - 0.5)
        sim_figures._axis_month(ax, month_listing, 6)
        ax.yaxis.grid(True, color=GRID, zorder=0)
        ax.spines[["top", "right"]].set_visible(False)

    def trim(v):
        v = np.asarray(v, dtype=float).copy()
        v[i + 1:] = 0
        return v

    mech, elec, arz = trim(a["mech_load"]), trim(a["elec_load"]), trim(mid["labor"])
    ax1.bar(x, mech, color=sim_figures.COLOR_MECH, width=0.82, edgecolor="white", linewidth=0.5, label="Planned mechanical", zorder=2)
    ax1.bar(x, elec, bottom=mech, color=sim_figures.COLOR_ELEC, width=0.82, edgecolor="white", linewidth=0.5,
            label="Planned electronic", zorder=2)
    ax1.bar(x, arz, bottom=mech + elec, color=FAILURE_BLACK, width=0.82, edgecolor="white", linewidth=0.5,
            label="Failure (simulated)", zorder=2)
    upper = float((a["mech_load"].to_numpy() + a["elec_load"].to_numpy() + mid["labor"].to_numpy()).max())
    ax1.set_ylim(0, upper * 1.2 if upper else 1)
    ax1.set_ylabel("Labor hours", fontsize=9)
    ax1.set_title("Monthly labor hours", fontsize=10, loc="left")
    ax1.legend(frameon=False, fontsize=8, ncol=3, loc="upper left")

    planned = np.cumsum(a["cost_tl"].to_numpy(dtype=float)) / 1e6
    fail = np.cumsum(mid["cost"].to_numpy(dtype=float)) / 1e6
    ax2.plot(x[: i + 1], planned[: i + 1], color=PLAN_BLUE, lw=2.2, label="Planned maintenance", zorder=3)
    ax2.plot(x[: i + 1], fail[: i + 1], color=FAILURE_BLACK, lw=2.2, label="Failure (simulated)", zorder=3)
    ax2.set_ylim(0, max(planned.max(), fail.max()) * 1.1)
    ax2.set_ylabel("Milyon TL", fontsize=9)
    ax2.set_title("Cumulative cost (planned blue, failure black)", fontsize=10, loc="left")
    ax2.legend(frameon=False, fontsize=8, loc="upper left")
    return _png(fig)


def _past_record(data: bp.Data, code: str):
    """Last maintenance before the window (date): records before 2025 or the commissioning."""
    g = data.record[data.record["device_code"] == code].copy()
    g["date"] = pd.to_datetime(g["date"])
    onc = g[g["date"] < pd.Timestamp(sim.PAST_START)]
    if len(onc):
        return onc["date"].max().date()
    return bp.parse_date(data.device.loc[code, "commissioning_date"])


def device_series(data: bp.Data, s: dict, code: str, scenario: str = "S0"):
    """Daily series for a single device: (days, y, mode, events). mode is 'hours' or 'day'."""
    profile = _profile(data, code)
    tiers = data.tiers[profile]
    hourly = any(o["hours"] is not None for o in tiers.values())
    ku = data.usage(data.scenarios[scenario], data.device.loc[code, "center"])
    ol = s["events"][s["events"]["code"] == code].sort_values("date")
    ev = [(r.date.date(), r.tier) for r in ol.itertuples()]
    first = sim.PAST_START
    last = Date(2028, 12, 31)
    previous = _past_record(data, code)
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    y, j, t0 = [], 0, previous
    for d in days:
        while j < len(ev) and ev[j][0] <= d:
            t0 = ev[j][0]
            j += 1
        y.append(ku.hours(t0, d) if hourly else (d - t0).days)
    return days, np.array(y, dtype=float), ("hours" if hourly else "day"), ev, tiers, profile


def frame_device(data: bp.Data, s: dict, ar: pd.DataFrame, code: str, i: int, n_past: int, scenario: str = "S0") -> bytes:
    """Up to month i, the operating hours (or days) of a single device since the last maintenance, thresholds, maintenance and failure markers."""
    days, y, mod, ev, tiers, profile = device_series(data, s, code, scenario)
    month_listing = list(s["monthly"]["month"])
    cut = _month_end(month_listing[i])
    ik = max(0, min((cut - days[0]).days, len(days) - 1))
    ref_i = (data.reference - days[0]).days
    fig, ax = plt.subplots(figsize=(12.8, 3.8), dpi=100)
    ax.axvspan(0, ref_i, color=PAST_BASE, zorder=0)
    ax.axvline(ref_i, color="#999999", lw=1, ls=(0, (4, 3)), zorder=1)
    ax.plot(np.arange(ik + 1), y[: ik + 1], color=PLAN_BLUE, lw=1.8, zorder=3)
    for k, o in sorted(tiers.items(), key=lambda kv: bp.ORDER[kv[0]]):
        threshold = o["hours"] if mod == "hours" else o["calendar"]
        if threshold is None:
            continue
        ax.axhline(threshold, color=COLOR[k], lw=1, ls=(0, (3, 3)), zorder=2)
        ax.text(len(days) - 1, threshold, f" {k}", color=COLOR[k], fontsize=8, va="center", ha="left", fontweight="bold")
    for t, k in ev:
        j = (t - days[0]).days
        if j <= ik:
            ax.scatter([j], [0], marker="o", s=46, color=COLOR[k], edgecolor="white", linewidth=1.2, zorder=5)
    a = ar[ar["code"] == code]
    for r in a.itertuples():
        j = (r.date.date() - days[0]).days
        if 0 <= j <= ik:
            ax.scatter([j], [y[j]], marker="x", s=60, color=FAILURE_BLACK, linewidths=2, zorder=6)
    ax.set_xlim(0, len(days) - 1)
    peak = max(float(np.nanmax(y)), max((o["hours"] if mod == "hours" else o["calendar"]) or 0 for o in tiers.values()))
    ax.set_ylim(0, peak * 1.08)
    step = max(1, len(days) // 8)
    idx = list(range(0, len(days), step))
    ax.set_xticks(idx)
    ax.set_xticklabels([days[j].strftime("%m/%y") for j in idx], fontsize=8)
    ax.yaxis.grid(True, color=GRID, zorder=0)
    ax.set_ylabel("Operating hours since the last maintenance" if mod == "hours" else "Days since the last maintenance", fontsize=9)
    ax.spines[["top", "right"]].set_visible(False)
    name = data.model_df.loc[data.device.loc[code, "model"], "model_name"]
    ax.set_title(f"{code}  ({name})  |  {days[ik].strftime('%d.%m.%Y')}  |  circle: planned maintenance, cross: simulated failure"
                 + ("  |  this profile has no hour threshold, days are shown" if mod == "day" else ""), fontsize=9.5, loc="left")
    return _png(fig)


def test_et() -> bool:
    import failure_sim
    data = bp.Data()
    s = sim.simule_et(data, "S0")
    ar = failure_sim.simulate(data)
    n_g = int(s["monthly"]["period"].str.startswith("Past").sum())
    done = True

    def check(name, ok):
        nonlocal done
        done &= bool(ok)
        print(f"[{'OK ' if ok else 'ERROR'}] {name}")

    g = indicators(data, s, ar)
    print(g.to_string(index=False))
    check("There are two periods", list(g["period"]) == ["Past 2 years", "Next 2 years"])
    check("Availability is between 0 and 1", g["availability"].between(0.9, 1).all())
    check("Summary frame PNG", frame_summary(data, s, ar, n_g, 30)[:4] == b"\x89PNG")
    for m in ("2008K", "4008S", "DLG", "SRDX"):
        code = next(k for k in data.device.index if data.device.loc[k, "model"] == m)
        check(f"Device frame {code}", frame_device(data, s, ar, code, 40, n_g)[:4] == b"\x89PNG")
    print("ALL TESTS PASSED" if done else "SOME TESTS FAILED")
    return done


if __name__ == "__main__":
    raise SystemExit(0 if test_et() else 1)
