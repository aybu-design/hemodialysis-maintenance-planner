# -*- coding: utf-8 -*-
"""Maintenance tracking: overdue/upcoming list, 'completed' entry, active failure, visit grouping and hospital cycles.

Independent of the interface (Streamlit only calls these functions).

    python tracking.py      # test
"""
from __future__ import annotations

from datetime import date as Date, timedelta

import pandas as pd

import maintenance_planner as bp
import patient_routing as hy
import parts_model as pm


# ---------------------------------------------------------------- tracking list and completed entry
def _status_name(remaining: int, window: int) -> str:
    if remaining < 0:
        return "Overdue"
    if remaining <= 7:
        return "This week"
    if remaining <= window:
        return "Upcoming"
    return "Planned"


class Tracker:
    """Keeps the current state of the fleet; 'completed' entries change the state and recalculate the next maintenance."""

    def __init__(self, data: bp.Data, scenario: str = "S0"):
        self.data = data
        self.scenario = data.scenarios[scenario]
        self.status = {d.code: d for d in data.device_states()}
        self.completed: list[dict] = []
        self.failures: list[dict] = []

    def _ku(self, d: bp.DeviceState):
        return self.data.usage(self.scenario, d.center)

    def _forward(self, d: bp.DeviceState, today: Date) -> bp.DeviceState:
        k = d.copy()
        if today > k.now:
            k.c += self._ku(k).hours(k.now, today)
            k.now = today
        return k

    def listing(self, today: Date | None = None, window: int = 30) -> pd.DataFrame:
        today = today or self.data.reference
        row = []
        for code, d in self.status.items():
            k = self._forward(d, max(today, d.now))
            s = bp.next_due(k, self.data.tiers[k.kind], self._ku(k), bp.merge_day(self.data))
            remaining = (s["date"] - today).days
            row.append(dict(code=code, model=k.model, center=k.center, tier=s["tier"], date=s["date"],
                              remaining_day=remaining, status=_status_name(remaining, window), first=s["first"], hour_counter=round(k.c)))
        return pd.DataFrame(row).sort_values(["remaining_day", "code"]).reset_index(drop=True)

    def complete(self, code: str, tier: str, date: Date, hour_counter: float | None = None, today: Date | None = None) -> dict:
        """Records the maintenance; a higher tier covers the lower tiers. Returns a dict: the new next maintenance and the delay."""
        if code not in self.status:
            raise KeyError(f"Device not found: {code}")
        d = self.status[code]
        if tier not in self.data.tiers[d.kind]:
            raise ValueError(f"{code} for {tier} tier is not defined (profile {d.kind}).")
        if date < d.now:
            raise ValueError("The completion date cannot be earlier than the device's last record date.")
        planned = bp.next_due(self._forward(d, d.now), self.data.tiers[d.kind], self._ku(d), bp.merge_day(self.data))
        bp.apply_tier(d, tier, date, self._ku(d), self.data.tiers[d.kind])
        if hour_counter is not None:
            if hour_counter < d.record[-1][2] - 1e-6 and len(d.record) > 1 and hour_counter < d.record[-2][2]:
                raise ValueError("The hour counter cannot be smaller than in the previous record.")
            d.c = float(hour_counter)
            for k in d.last:
                if bp.ORDER[k] <= bp.ORDER[tier]:
                    d.last[k] = (date, float(hour_counter))
            t, tiers, _, mech, elec, cost = d.record[-1]
            d.record[-1] = (t, tiers, float(hour_counter), mech, elec, cost)
        new = bp.next_due(d, self.data.tiers[d.kind], self._ku(d), bp.merge_day(self.data))
        record = dict(code=code, tier=tier, date=date, planned_tier=planned["tier"], planned_date=planned["date"],
                     delay_day=(date - planned["date"]).days, new_tier=new["tier"], new_date=new["date"])
        self.completed.append(record)
        return record

    def report_failure(self, code: str, date: Date, part_code: str | None = None, fx_rate: float = pm.FX_RATE,
                     wage: float = pm.LABOR_WAGE, band: int | None = None) -> dict:
        """Active failure record: repair cost (part + labor) and its relation to the device's next planned maintenance."""
        if code not in self.status:
            raise KeyError(f"Device not found: {code}")
        pl = pm.part_list()
        if part_code is not None:
            row = pl[pl["code"].astype(str) == str(part_code)]
            if row.empty:
                raise KeyError(f"Part not found: {part_code}")
            eur, b = float(row.iloc[0]["price_eur"]), int(row.iloc[0]["band"])
            name = str(row.iloc[0]["name"])
        else:
            b = 0 if band is None else band
            eur, name = float(pl[pl["band"] == b]["price_eur"].mean()), f"band average ({pm.BANDS[b]})"
        m, a, dur = pm.on_failure_cost(eur, b, fx_rate, wage)
        d = self._forward(self.status[code], max(date, self.status[code].now))
        s = bp.next_due(d, self.data.tiers[d.kind], self._ku(d), bp.merge_day(self.data))
        record = dict(code=code, date=date, part=name, cost_tl=m, labor_hours=a, downtime_hours=dur,
                     next_due_tier=s["tier"], next_due_date=s["date"], next_due_remaining_day=(s["date"] - date).days)
        record["suggestion"] = ("Planned maintenance within 30 days: it can be done in the same visit as the repair."
                          if record["next_due_remaining_day"] <= 30 else "Planned maintenance is far away: the repair stays a separate job.")
        self.failures.append(record)
        return record


# ---------------------------------------------------------------- ziyaret gruplama
def group_visits(events: pd.DataFrame, window_day: int = 7) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Groups the maintenances at the same center into a single visit within `window_days`, starting from the first maintenance that falls due.

    Maintenances are only pulled forward (none is delayed). Returns: (visits, event-visit mapping).
    Expected columns: date, code, center, tier, mech_hours, elec_hours.
    """
    o = events.copy()
    o["date"] = pd.to_datetime(o["date"])
    o = o.sort_values(["center", "date", "code"]).reset_index(drop=True)
    visit, match = [], []
    for center, g in o.groupby("center"):
        start = None
        group = []
        for r in g.itertuples():
            if start is None or (r.date - start).days > window_day:
                if group:
                    visit.append(_visit(center, group))
                start, group = r.date, []
            group.append(r)
        if group:
            visit.append(_visit(center, group))
    z = pd.DataFrame(visit)
    for i, zz in enumerate(visit):
        for r in zz.pop("_events", []):
            match.append(dict(visit=i, code=r.code, tier=r.tier, plan_date=r.date, early_pull_days=(r.date - zz["date"]).days))
    return z, pd.DataFrame(match)


def _visit(center, group) -> dict:
    return dict(center=center, date=group[0].date, device=len(group), labor_hours=float(sum(r.mech_hours + r.elec_hours for r in group)),
                tiers="".join(sorted(r.tier for r in group)), _events=list(group))


def visit_summary(events: pd.DataFrame, window_day: int = 7) -> dict:
    z, e = group_visits(events, window_day)
    return dict(window_day=window_day, event=len(events), visit=len(z),
                savings=len(events) - len(z),
                avg_early_pull_days=float(e["early_pull_days"].abs().mean()) if len(e) else 0.0,
                max_early_pull_days=int(e["early_pull_days"].abs().max()) if len(e) else 0)


# ---------------------------------------------------------------- hospital cycles (as tasks)
# Technician statement (December 2026); not verified. The 'layer' column carries the routine / hospital / manufacturer distinction.
CYCLE = [
    dict(task="Post-session surface wiping and disinfection (R1)", layer="routine (operator)", period="every session", month="every month",
         duration_hours=0.58, performed_by="operator", basis="Technician statement: disinfection 30-35 min; Prokalite (2026); Fresenius Medical Care (2020)"),
    dict(task="Monthly periodic maintenance (R2)", layer="routine", period="monthly", month="every month",
         duration_hours=0.0, performed_by="contractor / hospital", basis="Pirim and Bulut (2023); no practice information for Gülhane"),
    dict(task="Calibration", layer="hospital", period="yearly", month="February",
         duration_hours=0.0, performed_by="calibration team", basis="Technician statement; if the device is busy the team returns after 15-20 days"),
    dict(task="Periodic inspection form", layer="hospital", period="yearly", month="April",
         duration_hours=0.0, performed_by="biomedical unit", basis="2026 annual maintenance form (April 2026) and technician statement"),
    dict(task="Annual in-house maintenance", layer="hospital", period="yearly", month="December",
         duration_hours=4.5, performed_by="hospital technician", basis="Technician statement: 4-5 hours per device; a detailed maintenance can take 2 days"),
    dict(task="Technical tier A", layer="manufacturer", period="3 months", month="calendar",
         duration_hours=2.0, performed_by="technician", basis="The intermediate tier interval for the 4008 S is an assumption"),
    dict(task="Technical tier B", layer="manufacturer", period="6 months", month="calendar",
         duration_hours=3.0, performed_by="technician", basis="The intermediate tier interval for the 4008 S is an assumption"),
    dict(task="Technical tier C", layer="manufacturer", period="12 months", month="calendar",
         duration_hours=5.0, performed_by="technician", basis="The intermediate tier interval for the 4008 S is an assumption"),
    dict(task="Technical tier D: safety check", layer="manufacturer", period="24 months", month="calendar",
         duration_hours=6.0, performed_by="authorized technician", basis="Fresenius Medical Care (2020)"),
]
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def cycle_calendar(device: int = hy.DEVICE) -> pd.DataFrame:
    """How many device-hours of load the hospital cycles bring in each month of the year (in-house maintenance: devices × duration)."""
    row = []
    for month in MONTHS:
        load = 0.0
        task = []
        for g in CYCLE:
            if g["month"] == month and g["duration_hours"] > 0:
                load += device * g["duration_hours"]
                task.append(g["task"])
            elif g["month"] == month:
                task.append(g["task"])
        row.append(dict(month=month, tasks="; ".join(task), hospital_labor_hours=round(load, 1)))
    return pd.DataFrame(row)


def session_load(device: int = 22, hours_month: float = 240.0, disinf_dk: float = 35.0, session_hours: float = 4.0) -> dict:
    """Routine load derived from the technician's statement: sessions per month per device and disinfection hours."""
    session = hours_month / session_hours
    return dict(session_device_month=session, disinf_hours_device_month=session * disinf_dk / 60, disinf_hours_unit_month=device * session * disinf_dk / 60,
                session_device_year=session * 12)


def test_et() -> bool:
    done = True

    def check(name, ok):
        nonlocal done
        done &= bool(ok)
        print(f"[{'OK ' if ok else 'ERROR'}] {name}")

    data = bp.Data()
    t = Tracker(data)
    L = t.listing()
    check("The list includes every device", len(L) == len(data.device))
    check("The list is sorted by remaining days", L["remaining_day"].is_monotonic_increasing)
    check("Status labels are valid", set(L["status"]) <= {"Overdue", "This week", "Upcoming", "Planned"})
    first = L.iloc[0]
    code = first["code"]
    previous = L[L["code"] == code].iloc[0]
    r = t.complete(code, previous["tier"], max(data.reference, previous["date"]) if previous["remaining_day"] > 0 else data.reference)
    L2 = t.listing()
    new = L2[L2["code"] == code].iloc[0]
    check("After a completed maintenance the next date moves forward", new["date"] > previous["date"] or new["tier"] != previous["tier"])
    check("The completed record is listed", len(t.completed) == 1 and t.completed[0]["code"] == code)
    try:
        t.complete("YOK-000", "A", data.reference)
        check("An unknown device raises an error", False)
    except KeyError:
        check("An unknown device raises an error", True)
    try:
        t.complete(code, "Z", data.reference)
        check("An invalid tier raises an error", False)
    except ValueError:
        check("An invalid tier raises an error", True)
    a = t.report_failure(code, data.reference, part_code="6700371")
    check("Failure cost = part + labor", a["cost_tl"] == round(0.48 * pm.FX_RATE + 0.5 * pm.LABOR_WAGE))
    a2 = t.report_failure(code, data.reference, band=3)
    check("An expensive band gives a higher cost", a2["cost_tl"] > a["cost_tl"])
    # ziyaret gruplama
    ol = pd.DataFrame(dict(date=["2027-01-01", "2027-01-04", "2027-01-20", "2027-01-05"], code=["a", "b", "c", "d"],
                           center=["M1", "M1", "M1", "M2"], tier=["A", "B", "C", "A"], mech_hours=[1, 1, 1, 1], elec_hours=[.5, .5, .5, .5]))
    z, e = group_visits(ol, 7)
    check("Two maintenances 3 days apart in a single visit", len(z[z["center"] == "M1"]) == 2 and z.iloc[0]["device"] == 2)
    check("Maintenances are only pulled forward (the visit is before the maintenance date or on the same day)", (e["early_pull_days"] >= 0).all())
    check("Different centers are not mixed", len(z) == 3)
    oz = visit_summary(ol, 7)
    check("The visit summary gives the savings", oz["savings"] == 1)
    check("The cycle calendar has 12 months", len(cycle_calendar()) == 12 and cycle_calendar().query("month=='December'")["hospital_labor_hours"].iloc[0] == 99.0)
    check("Session load: 60 sessions/device/month", abs(session_load()["session_device_month"] - 60) < 1e-9)
    print("ALL TESTS PASSED" if done else "SOME TESTS FAILED")
    return done


if __name__ == "__main__":
    raise SystemExit(0 if test_et() else 1)
