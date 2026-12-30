# -*- coding: utf-8 -*-
"""Date + operating hours entry: which maintenance tier applies on this date with this hour counter?

The user enters a device kind (profile), the evaluation date, the last maintenance records (date and the hour
counter at that time), the current hour counter and the daily usage. The engine uses the double-threshold rule in
maintenance_planner.py (calendar or hours, whichever fills first) unchanged; this file only has the input-output layer.

This file does not draw the screen. app.py (Streamlit) and the command line call the same functions.

Command line trial:
    python date_hours.py            # prints an example calculation and runs the tests
"""
from __future__ import annotations

import io
from datetime import date as Date, timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

import maintenance_planner as bp

ORDER = bp.ORDER
COLOR = {"A": "#a9cdf2", "B": "#6aa7e8", "C": "#257de0", "D": "#123f78"}
TEXT, SECONDARY, GRID, PAST_BASE = "#191919", "#666666", "#e3e3e3", "#f2f2f2"
STATUS_COLOR = {"Overdue": "#b00020", "Today": "#c2410c", "Approaching": "#92400e", "Planned": "#166534"}
APPROACH_DAY = 30


def hours_from_ratio_r(data: bp.Data, hours_day: float) -> float:
    """Converts the daily machine hours into the planner's r (patient/device ratio)."""
    return hours_day / bp.daily_usage(1.0, data.par)


def usage_create(data: bp.Data, hours_day: float) -> bp.Usage:
    """Hour counter series for a constant daily usage (same class as the planner)."""
    r = hours_from_ratio_r(data, hours_day)
    return bp.Usage.al(("entry", round(r, 6)), lambda d: r, data.par)


def profile_list(data: bp.Data) -> dict[str, str]:
    """profile code -> display name (family name)."""
    return {p: f"{p}: {data.family_profile.loc[p, 'family_name']}" for p in data.family_profile.index}


def _status_label(remaining_day: int) -> str:
    if remaining_day < 0:
        return "Overdue"
    if remaining_day == 0:
        return "Today"
    if remaining_day <= APPROACH_DAY:
        return "Approaching"
    return "Planned"


def valid_records(data: bp.Data, profile: str, last_date: Date, last_hours: float,
                     separate: dict | None = None) -> dict:
    """Last done (date, hours) for each tier. If `separate` is given those tiers were entered separately.

    Default: the last maintenance is assumed to cover all tiers (example scenario)."""
    last = {k: (last_date, float(last_hours)) for k in data.tiers[profile]}
    for k, (t, h) in (separate or {}).items():
        if k in last and t is not None:
            last[k] = (t, float(h))
    return last


def calculate(data: bp.Data, profile: str, evaluation: Date, last: dict, current_hours: float,
            hours_day: float) -> dict:
    """Date + hours lookup for a device.

    Returns: rows (per tier), valid (the highest tier that is due now, or None), next_due (the nearest tier).
    """
    tiers = data.tiers[profile]
    for k, (t, h) in last.items():
        if t > evaluation:
            raise ValueError(f"{k} tier: the last maintenance date cannot be after the evaluation date.")
        if h > current_hours:
            raise ValueError(f"{k} tier: the hour counter at the last maintenance cannot be larger than the current counter.")
    if hours_day <= 0:
        raise ValueError("The daily usage hours must be greater than zero.")
    ku = usage_create(data, hours_day)
    status = bp.DeviceState("ENTRY", profile, "-", min(t for t, _ in last.values()), evaluation, float(current_hours),
                     dict(last), 0, [], "", "")
    rows = []
    for a in bp.tier_dates(status, tiers, ku):
        k = a["tier"]
        t_last, h_last = last[k]
        o = tiers[k]
        elapsed_day = (evaluation - t_last).days
        elapsed_hours = current_hours - h_last
        remaining_day = (a["date"] - evaluation).days
        rows.append(dict(
            tier=k, calendar_threshold_day=o["calendar"], hours_threshold=o["hours"], elapsed_day=elapsed_day,
            elapsed_hours=round(elapsed_hours), calendar_utilization=elapsed_day / o["calendar"],
            hours_utilization=None if o["hours"] is None else elapsed_hours / o["hours"],
            calendar_date=a["calendar"], hours_date=a["hours"], valid_date=a["date"], first=a["first"],
            remaining_day=remaining_day,
            remaining_hours=None if o["hours"] is None else round(o["hours"] - elapsed_hours),
            status=_status_label(remaining_day), mech=o["mech"], elec=o["elec"], duration=o["duration"],
            cost=o["cost"], task=o["task"]))
    due = [s for s in rows if s["remaining_day"] <= 0]
    valid = max(due, key=lambda s: ORDER[s["tier"]]) if due else None
    next_due = bp.next_due(status, tiers, ku, bp.merge_day(data))
    return dict(rows=rows, valid=valid, next_due=next_due, ku=ku, status=status, tiers=tiers,
                hours_day=hours_day, evaluation=evaluation, current_hours=float(current_hours), last=dict(last))


def forward_sar(data: bp.Data, result: dict, month: int = 24) -> list[dict]:
    """Applies the tiers in order from the evaluation date up to `month` months later (assuming they are done on time).

    An overdue maintenance counts as done on the evaluation date."""
    d = result["status"].copy()
    ku, tiers = result["ku"], result["tiers"]
    last_date = result["evaluation"] + timedelta(days=round(month * 30.4375))
    events = []
    for _ in range(500):
        s = bp.next_due(d, tiers, ku, bp.merge_day(data))
        t = max(s["date"], d.now)
        if t > last_date:
            break
        # if several tiers are due on day t, the higher tier covers the lower ones: only the highest is applied
        full = [a for a in bp.tier_dates(d, tiers, ku) if a["date"] <= t]
        if full and not s.get("combined"):
            s = max(full, key=lambda a: ORDER[a["tier"]])
        bp.apply_tier(d, s["tier"], t, ku, tiers)
        o = tiers[s["tier"]]
        events.append(dict(date=t, tier=s["tier"], hour_counter=round(d.c), first=s["first"],
                            mech=o["mech"], elec=o["elec"], duration=o["duration"], cost=o["cost"]))
    return events


def utilization_series(result: dict, events: list[dict], day_before: int | None = None, month: int = 24):
    """Daily 'threshold fill' per tier (1.0 = maintenance time). The past part starts from the last entered maintenance.

    Fill = max(calendar fill, hour fill); whichever fills first decides. It resets on the maintenance day."""
    ev, u, c0 = result["evaluation"], result["hours_day"], result["current_hours"]
    first = min(t for t, _ in result["last"].values())
    if day_before is not None:
        first = max(first, ev - timedelta(days=day_before))
    end = ev + timedelta(days=round(month * 30.4375))
    days = [first + timedelta(days=i) for i in range((end - first).days + 1)]

    def hours(d):
        return c0 + u * (d - ev).days

    serial = {}
    for k, o in result["tiers"].items():
        zero = [result["last"][k]]
        zero += [(e["date"], hours(e["date"])) for e in events if ORDER[e["tier"]] >= ORDER[k]]
        y, j = [], 0
        for d in days:
            while j + 1 < len(zero) and zero[j + 1][0] <= d:
                j += 1
            t0, h0 = zero[j]
            if d < t0:
                y.append(np.nan)
                continue
            cal = (d - t0).days / o["calendar"]
            sa = 0.0 if o["hours"] is None else (hours(d) - h0) / o["hours"]
            y.append(max(cal, sa))
        serial[k] = np.array(y, dtype=float)
    return days, serial


def _axis_date(ax, days):
    n = len(days)
    step = max(1, n // 8)
    idx = list(range(0, n, step))
    ax.set_xticks(idx)
    ax.set_xticklabels([days[i].strftime("%m/%y") for i in idx], fontsize=8)


def frame(result: dict, events: list[dict], days, serial, i: int, title: str = "") -> bytes:
    """A single frame showing day i (PNG bytes). When i = len(days)-1 the whole chart is visible."""
    ev = result["evaluation"]
    ev_i = (ev - days[0]).days
    i = max(0, min(i, len(days) - 1))
    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=100)
    ax.axvspan(0, ev_i, color=PAST_BASE, zorder=0)
    ax.axvline(ev_i, color="#555555", lw=1, ls=(0, (4, 3)), zorder=1)
    ax.axhline(1.0, color="#b00020", lw=1, ls=(0, (2, 2)), zorder=1)
    ax.text(len(days) - 1, 1.02, "maintenance time", ha="right", va="bottom", fontsize=8, color="#b00020")
    peak = 1.15
    for k, y in serial.items():
        yy = np.where(np.arange(len(y)) <= i, y, np.nan)
        peak = max(peak, float(np.nanmax(yy)) * 1.05 if not np.all(np.isnan(yy)) else peak)
        ax.plot(np.arange(len(y)), yy, color=COLOR[k], lw=2, label=f"Tier {k}", zorder=3)
    for e in events:
        j = (e["date"] - days[0]).days
        if j <= i:
            ax.scatter([j], [1.0], marker="o", s=42, color=COLOR[e["tier"]], edgecolor="white", linewidth=1.2, zorder=5)
    ax.set_xlim(0, len(days) - 1)
    ax.set_ylim(0, min(peak, 3.0))
    upper = min(peak, 3.0)
    ax.set_yticks([0, 0.25, 0.5, 0.75, 1.0] + [v for v in (1.5, 2.0, 2.5, 3.0) if v <= upper])
    ax.set_yticklabels([f"%{int(round(v * 100))}" for v in ax.get_yticks()])
    _axis_date(ax, days)
    ax.grid(axis="y", color=GRID, lw=0.7)
    ax.set_ylabel("Threshold fill (calendar or hours, whichever first)")
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(ncol=len(serial), frameon=False, loc="upper left", fontsize=8)
    ax.set_title((title + "  |  " if title else "") + days[i].strftime("%d.%m.%Y") +
                 ("  (past)" if i <= ev_i else "  (estimate)"), fontsize=10, loc="left")
    exact = io.BytesIO()
    fig.savefig(exact, format="png", bbox_inches="tight")
    plt.close(fig)
    return exact.getvalue()


def summary_sentence(result: dict) -> str:
    g, s = result["valid"], result["next_due"]
    if g is not None:
        first = {"calendar": "calendar threshold", "hours": "hour threshold", "both at once": "both thresholds on the same day"}[g["first"]]
        return (f"Bu tarihte {g['tier']} tier maintenance is due ({first} filled first). A higher tier also covers the lower tiers.")
    return (f"No tier is due on this date. Next: {s['tier']} kademesi, "
            f"{s['date'].strftime('%d.%m.%Y')} ({(s['date'] - result['evaluation']).days} days later).")


# --------------------------------------------------------------------------------------
def test_et() -> bool:
    data = bp.Data()
    done = True

    def check(name, ok):
        nonlocal done
        done &= bool(ok)
        print(f"[{'OK ' if ok else 'ERROR'}] {name}")

    ev = Date(2027, 3, 1)
    # 2008K: A 91 days/1000 hours, C 365/4000, D 730/8000. Last maintenance 2027-01-01, counter 10000.
    last = valid_records(data, "2008K", Date(2027, 1, 1), 10000)
    # 20 hours per day: 1180 hours in 59 days -> the hour threshold of A (1000) fills before the calendar (91 days).
    s = calculate(data, "2008K", ev, last, 10000 + 59 * 20, 20)
    a = next(x for x in s["rows"] if x["tier"] == "A")
    check("The hour threshold filled first in tier A", a["first"] == "hours" and a["remaining_day"] <= 0)
    check("Valid tier A", s["valid"]["tier"] == "A")
    # 5 hours per day: 295 hours in 59 days; the calendar fills first at 91 days (A: 2027-04-02).
    s2 = calculate(data, "2008K", ev, last, 10000 + 59 * 5, 5)
    a2 = next(x for x in s2["rows"] if x["tier"] == "A")
    check("The calendar threshold filled first in tier A", a2["first"] == "calendar" and a2["calendar_date"] == Date(2027, 4, 2))
    check("No tier is due", s2["valid"] is None)
    # 4008S: calendar only; A 91, B 182, C 365, D 730 days (A-C assumption).
    sonS = valid_records(data, "4008S", Date(2025, 1, 1), 0)
    sS = calculate(data, "4008S", Date(2027, 1, 1), sonS, 6000, 8)
    check("4008S tier D is due on 2027-01-01 (730 days)", sS["valid"] and sS["valid"]["tier"] == "D"
            and sS["rows"][0]["hours_threshold"] is None)
    # fast-forward: an overdue maintenance is done on the evaluation date; consecutive events are sorted by date.
    ol = forward_sar(data, sS, 48)
    check("4008S has at least 1 event in 48 months and is sorted by date", len(ol) >= 1 and all(
        ol[i]["date"] <= ol[i + 1]["date"] for i in range(len(ol) - 1)))
    check("The first event is on the evaluation date and is the highest due tier (D)", ol[0]["date"] == Date(2027, 1, 1) and ol[0]["tier"] == "D")
    check("A single event on the same day", len({e["date"] for e in ol[:1]}) == 1 and (len(ol) < 2 or ol[1]["date"] > ol[0]["date"]))
    # fill series length and drawing
    days, serial = utilization_series(sS, ol)
    check("The series length equals the number of days", all(len(v) == len(days) for v in serial.values()))
    png = frame(sS, ol, days, serial, len(days) - 1, "trial")
    check("The chart PNG is produced", png[:4] == b"\x89PNG")
    # hata kontrolleri
    try:
        calculate(data, "2008K", Date(2026, 1, 1), last, 10000, 10)
        check("An error if the last maintenance is in the future", False)
    except ValueError:
        check("An error if the last maintenance is in the future", True)
    try:
        calculate(data, "2008K", ev, last, 9000, 10)
        check("An error if the hour counter goes backwards", False)
    except ValueError:
        check("An error if the hour counter goes backwards", True)
    print("ALL TESTS PASSED" if done else "SOME TESTS FAILED")
    return done


if __name__ == "__main__":
    raise SystemExit(0 if test_et() else 1)
