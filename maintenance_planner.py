# -*- coding: utf-8 -*-
"""
Tiered maintenance planner for hemodialysis devices with hour and calendar thresholds.

What it does
  1) From a device code: kind, maintenance history, last tier, next tier + date, task list,
     labor hours, duration, cost, routine layer (R1/R2) and a replacement warning (lookup).
  2) Builds a month-by-month plan for the fleet; the monthly technician capacity is solved with integer
     linear programming (ILP) (run_plan).
  3) The data is read from the tables in Maintenance_Parameters.xlsx; adding a new kind/tier/device does not
     require changing the code.

Usage:
  python maintenance_planner.py 2008K-M1-001                 # single device lookup
  python maintenance_planner.py 2008K-M1-001 --date 2027-03-01 --scenario S3
  python maintenance_planner.py --list                       # example device codes
  python maintenance_planner.py --test                       # self-check

Notes:
  * Threshold values (calendar/hours) are taken from manufacturer documents; labor hours, duration and TL values
    are ASSUMPTIONS (marked in Maintenance_Parameters.xlsx > Parameters and Tier sheets).
  * Task lists are at summary level; the manufacturers' checklists are not copied.
"""
from __future__ import annotations

import argparse
import sys
import textwrap
from dataclasses import dataclass, field
from datetime import date as Date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp

FOLDER = Path(__file__).resolve().parent
DATA_FILE = FOLDER / "Maintenance_Parameters.xlsx"
ORDER = {"A": 1, "B": 2, "C": 3, "D": 4}          # tier order: a higher tier covers the lower tier
CUM_START, CUM_LAST = Date(2005, 1, 1), Date(2045, 12, 31)


def parse_date(x) -> Date:
    return pd.Timestamp(x).date()


# --------------------------------------------------------------------------------------
# 1. Usage intensity and hour counter
# --------------------------------------------------------------------------------------
class Usage:
    """Hour counter calculation from the daily usage hours u(t) = weeks·sessions·hours·r(t)/365.

    r_fn(date) -> patient/device ratio. Thanks to the cumulative array, the questions "how many hours between two dates" and
    "after how many days will this many hours be reached" are answered in constant time.
    """

    _cache: dict = {}

    def __init__(self, r_fn, par):
        factor = par["week_count"] * par["session_week"] * par["hours_session"] / 365.0
        n = (CUM_LAST - CUM_START).days + 1
        r = np.array([r_fn(CUM_START + timedelta(i)) for i in range(n)], dtype=float)
        self.cum = np.concatenate([[0.0], np.cumsum(r * factor)])   # cum[i]: hours accumulated before day i

    @classmethod
    def al(cls, key, r_fn, par):
        if key not in cls._cache:
            cls._cache[key] = cls(r_fn, par)
        return cls._cache[key]

    def _i(self, d: Date) -> int:
        return (d - CUM_START).days

    def hours(self, d0: Date, d1: Date) -> float:
        """Machine hours worked between d0 (included) and d1 (excluded)."""
        return float(self.cum[self._i(d1)] - self.cum[self._i(d0)])

    def date_find(self, d0: Date, hours: float) -> Date:
        """First day on which `hours` hours have accumulated since d0 (in the past if hours is negative)."""
        target = self.cum[self._i(d0)] + hours
        i = int(np.searchsorted(self.cum, target - 1e-9, side="left"))
        return CUM_START + timedelta(days=i)


def daily_usage(r: float, par) -> float:
    """u = 52·3·5·r/365 = 780r/365 hours/day."""
    return par["week_count"] * par["session_week"] * par["hours_session"] * r / 365.0


def r_function(scenario: dict, center_r: float):
    def f(d: Date) -> float:
        if scenario.get("season_months") and d.month in scenario["season_months"] and scenario.get("season_r"):
            return float(scenario["season_r"])
        return float(scenario["r"]) if scenario.get("r") else float(center_r)
    return f


# --------------------------------------------------------------------------------------
# 2. Veri
# --------------------------------------------------------------------------------------
@dataclass
class DeviceState:
    code: str
    kind: str
    center: str
    commissioning: Date
    now: Date
    c: float                                   # hour counter at time `now`
    last: dict                                  # tier -> (last done date, hour counter at that time)
    d_counter: int = 0
    record: list = field(default_factory=list)  # (tarih, kademe, saat, mek, elek, maliyet)
    model: str = ""                            # model code chosen by the user (e.g. DLG)
    variant: str = ""                          # variant that determines the software/serial/program condition

    # Note: the `kind` field carries the maintenance PROFILE (the key of the Tier sheet); model and family are separate from it.

    def copy(self):
        return DeviceState(self.code, self.kind, self.center, self.commissioning, self.now, self.c,
                     dict(self.last), self.d_counter, list(self.record), self.model, self.variant)


class Data:
    def __init__(self, file: Path = DATA_FILE):
        x = pd.read_excel(file, sheet_name=None)
        self.family_profile = x["Family_Profile"].set_index("profile")
        self.model_df = x["Model"].set_index("model_code")
        self.variant_df = x["Variant"].set_index("variant_id")
        self.tier_df = x["Tier"]
        self.center = x["Center"].set_index("center")
        self.device = x["Device"].set_index("device_code")
        self.record = x["Maintenance_Record"]
        self.scenario_df = x["Scenario"]
        self.source = x["Source"]
        p = x["Parameters"]
        self.par = {r.parameter: r.value for r in p.itertuples()}
        for k, v in list(self.par.items()):
            if k in ("reference_date", "contact_email"):
                continue
            self.par[k] = float(v)
        self.reference = parse_date(self.par["reference_date"])
        # kind -> tier -> properties
        self.tiers = {}
        for r in self.tier_df.itertuples():
            self.tiers.setdefault(r.profile, {})[r.tier] = dict(
                calendar=int(r.calendar_threshold_day),
                hours=None if pd.isna(r.hours_threshold) else float(r.hours_threshold),
                mech=float(r.mechanical_labor_hours), elec=float(r.electronic_labor_hours),
                duration=float(r.duration_hours), cost=float(r.cost_tl), task=r.task_list,
                source_category=r.source_category)
        self.scenarios = {r.name: dict(name=r.name, description=r.description,
                                      r=None if pd.isna(r.r) else float(r.r),
                                      season_months=[] if pd.isna(r.season_months) else
                                      [int(a) for a in str(r.season_months).split(",")],
                                      season_r=None if pd.isna(r.season_r) else float(r.season_r))
                          for r in self.scenario_df.itertuples()}

    # -- state of the devices at the reference date -----------------------------------------
    def device_states(self) -> list[DeviceState]:
        result = []
        record_group = {k: g.sort_values("date") for k, g in self.record.groupby("device_code")}
        for code, r in self.device.iterrows():
            commissioning = parse_date(r["commissioning_date"])
            g = record_group.get(code)
            records, last = [], {}
            profile = self.variant_df.loc[r["variant_id"], "profile"]
            for k in self.tiers[profile]:
                last[k] = (commissioning, 0.0)
            d_count = 0
            if g is not None:
                for q in g.itertuples():
                    t = parse_date(q.date)
                    records.append((t, q.tier, float(q.hour_counter), float(q.labor_hours_mech),
                                     float(q.labor_hours_elec), float(q.cost_tl)))
                    for k in last:
                        if ORDER[k] <= ORDER[q.tier]:
                            last[k] = (t, float(q.hour_counter))
                    d_count += q.tier == "D"
            result.append(DeviceState(code, profile, r["center"], commissioning, self.reference,
                               float(r["hour_counter"]), last, int(d_count), records,
                               r["model"], r["variant_id"]))
        return result

    def usage(self, scenario: dict, center: str) -> Usage:
        center_r = float(self.center.loc[center, "patient_device_ratio"])
        key = (scenario["name"], None if scenario.get("r") else center_r,
                   tuple(scenario.get("season_months") or []), scenario.get("season_r"))
        return Usage.al(key, r_function(scenario, center_r), self.par)


# --------------------------------------------------------------------------------------
# 3. Tier and date calculation (double threshold)
# --------------------------------------------------------------------------------------
def tier_dates(status: DeviceState, tiers_kind: dict, ku: Usage) -> list[dict]:
    """Calculates the dates when the calendar and hour thresholds of each tier fill."""
    result = []
    for k, custom in tiers_kind.items():
        t_last, h_last = status.last[k]
        d_cal = t_last + timedelta(days=custom["calendar"])
        if custom["hours"] is None:
            d_hours = None
        else:
            remaining = custom["hours"] - (status.c - h_last)
            d_hours = max(ku.date_find(status.now, remaining), t_last)
        d = d_cal if d_hours is None else min(d_cal, d_hours)
        if d_hours is None or d_cal < d_hours:
            first = "calendar"
        elif d_hours < d_cal:
            first = "hours"
        else:
            first = "both at once"
        result.append(dict(tier=k, calendar=d_cal, hours=d_hours, date=d, first=first))
    return result


def merge_day(data) -> int:
    """Merge window (days) used in planning; if the parameter is missing no merging is done."""
    return int(data.par.get("merge_day", 0))


def next_due(status: DeviceState, tiers_kind: dict, ku: Usage, merge: int = 0) -> dict:
    """The tier with the earliest date; on a tie the higher tier is chosen.

    If `merge` days are given: when a higher tier also fills within that many days after the earliest tier,
    the higher tier covers the lower one, so the maintenance is done once, on the lower tier's date and as the higher tier.
    The result carries `combined=True`, `merged` (the lower tier that triggered it) and `own_date` (the higher tier's own date)."""
    candidates = tier_dates(status, tiers_kind, ku)
    candidates.sort(key=lambda a: (a["date"], -ORDER[a["tier"]]))
    a = candidates[0]
    if merge > 0:
        near = [x for x in candidates[1:]
                 if ORDER[x["tier"]] > ORDER[a["tier"]] and x["date"] <= a["date"] + timedelta(days=merge)]
        if near:
            u = max(near, key=lambda x: ORDER[x["tier"]])
            return dict(u, date=a["date"], first=a["first"], combined=True, merged=a["tier"], own_date=u["date"])
    return a


def apply_tier(status: DeviceState, tier: str, t: Date, ku: Usage, tiers_kind: dict):
    """Does the maintenance on date t: the higher tier covers the lower tiers and resets their counters."""
    if t > status.now:
        status.c += ku.hours(status.now, t)
        status.now = t
    for k in tiers_kind:
        if ORDER[k] <= ORDER[tier]:
            status.last[k] = (t, status.c)
    if tier == "D":
        status.d_counter += 1
    o = tiers_kind[tier]
    status.record.append((t, tier, status.c, o["mech"], o["elec"], o["cost"]))


# --------------------------------------------------------------------------------------
# 4. Replacement (end of life) decision function
# --------------------------------------------------------------------------------------
def evaluate_replacement(status: DeviceState, today: Date, par: dict, repair_factor=1.0, price_factor=1.0):
    age = (today - status.commissioning).days / 365.25
    c = status.c
    trigger = []
    if status.d_counter >= par["d_counter_limit"]:
        trigger.append("D counter")
    if age >= par["age_limit"]:
        trigger.append("age")
    if c >= par["hours_limit"]:
        trigger.append("hours")
    if not trigger:
        return None
    son2y = [q for q in status.record if (today - q[0]).days <= 730]
    m_i = sum(q[5] for q in son2y) / 2.0                                   # annual planned maintenance
    extra_year = max(0.0, age - 5.0)
    o_i = par["repair_base_tl_year"] * repair_factor * (1 + par["repair_increase"]) ** extra_year
    z_i = par["downtime_base_tl_year"] * (1 + par["downtime_increase"]) ** extra_year
    E = m_i + o_i + z_i
    P = par["new_device_price"] * price_factor
    Y = (P - par["scrap_value"]) / par["planned_year"] + par["new_maintenance_tl_year"]
    return dict(code=status.code, model=status.model, kind=status.kind, age=round(age, 1), hours=round(c), d_counter=status.d_counter,
                trigger=", ".join(trigger), m=round(m_i), o=round(o_i), z=round(z_i), E=round(E), Y=round(Y),
                decision="Replacement recommended" if E > Y else "Keep maintaining")


# --------------------------------------------------------------------------------------
# 5. Monthly capacity model (ILP)
# --------------------------------------------------------------------------------------
def solve_capacity(combinations, AS, US, a, b, e):
    """max Σ x_j  |  Σ_j a_ij x_j ≤ e·b_i (i=1,2)  |  LB_j ≤ x_j ≤ UB_j,  x_j ∈ Z≥0.

    If the sum of LB exceeds the capacity the model is infeasible: a capacity gap warning is given and the mandatory lower
    bounds are relaxed (0 ≤ x_j ≤ LB_j) to choose the largest feasible number of maintenances.
    """
    J = list(combinations)
    A = np.array([[a[j][0] for j in J], [a[j][1] for j in J]], dtype=float)
    upper = e * np.array(b, dtype=float)
    constraint = LinearConstraint(A, -np.inf, upper)
    c = -np.ones(len(J))
    lb = np.array([AS[j] for j in J], dtype=float)
    ub = np.array([US[j] for j in J], dtype=float)
    res = milp(c, constraints=constraint, integrality=np.ones(len(J)), bounds=Bounds(lb, ub))
    open = False
    if res.status != 0:
        open = True
        res = milp(c, constraints=constraint, integrality=np.ones(len(J)), bounds=Bounds(np.zeros(len(J)), lb))
    x = {j: int(round(v)) for j, v in zip(J, res.x)}
    return x, open


def run_plan(data: Data, scenario: dict, year: int = 2027, month_count: int = 12, capacity_var=True):
    """Month-by-month plan for the fleet: returns the (events, monthly) DataFrames."""
    par = data.par
    device_states = data.device_states()
    a_table = {(kind, k): (o["mech"], o["elec"]) for kind, d in data.tiers.items() for k, o in d.items()}
    combinations = list(a_table)
    b = [par["capacity_mechanical_hours_month"], par["capacity_electronic_hours_month"]]
    e, w = par["efficiency_e"], int(par["tolerance_day_w"])
    bl = merge_day(data)
    events, monthly = [], []
    for m in range(month_count):
        month_start = Date(year + (m // 12), m % 12 + 1, 1) if m < 12 else Date(year + (m // 12), m % 12 + 1, 1)
        month_last = (pd.Timestamp(month_start) + pd.offsets.MonthEnd(0)).date()
        pending = {}
        AS = {j: 0 for j in combinations}
        US = {j: 0 for j in combinations}
        for d in device_states:
            ku = data.usage(scenario, d.center)
            if month_start > d.now:
                d.c += ku.hours(d.now, month_start)
                d.now = month_start
            s = next_due(d, data.tiers[d.kind], ku, bl)
            pending[d.code] = s
            j = (d.kind, s["tier"])
            if s["date"] <= month_last:
                AS[j] += 1
                US[j] += 1
            elif s["date"] <= month_last + timedelta(days=w):
                US[j] += 1
        if capacity_var:
            x, open = solve_capacity(combinations, AS, US, a_table, b, e)
        else:
            x, open = {j: AS[j] for j in combinations}, False
        load = [0.0, 0.0]
        counter = 0
        for j in combinations:
            candidates = sorted([d for d in device_states if (d.kind, pending[d.code]["tier"]) == j],
                             key=lambda d: pending[d.code]["date"])
            for d in candidates[:x[j]]:
                s = pending[d.code]
                mandatory = s["date"] <= month_last
                t = min(max(s["date"], month_start), month_last) if mandatory else month_last
                ku = data.usage(scenario, d.center)
                custom = data.tiers[d.kind][s["tier"]]
                # Efficiency: hours used until the maintenance / hour threshold (empty for a tier without an hour threshold)
                c_maintenance = d.c + (ku.hours(d.now, t) if t > d.now else 0.0)
                used = c_maintenance - d.last[s["tier"]][1]
                efficiency = None if custom["hours"] is None else used / custom["hours"]
                events.append(dict(month=month_start.strftime("%Y-%m"), code=d.code, model=d.model, kind=d.kind,
                                    family=data.family_profile.loc[d.kind, "family_id"], center=d.center,
                                    tier=s["tier"], planned=t, target_date=s["date"],
                                    first_filling=s["first"], combined=bool(s.get("combined")), merged=s.get("merged"),
                                    category="mandatory" if mandatory else "pulled forward",
                                    mech_hours=custom["mech"], elec_hours=custom["elec"], duration_hours=custom["duration"],
                                    cost_tl=custom["cost"], used_hours=round(used, 1),
                                    efficiency=None if efficiency is None else round(efficiency, 4)))
                apply_tier(d, s["tier"], t, ku, data.tiers[d.kind])
                load[0] += custom["mech"]
                load[1] += custom["elec"]
                counter += 1
        mandatory_total = sum(AS.values())
        monthly.append(dict(month=month_start.strftime("%Y-%m"), mandatory=mandatory_total, done=counter,
                          deferred=max(0, mandatory_total - sum(min(x[j], AS[j]) for j in combinations)),
                          mech_load=load[0], elec_load=load[1],
                          mech_utilization=load[0] / (e * b[0]), elec_utilization=load[1] / (e * b[1]),
                          capacity_gap="YES" if open else "", **{f"x_{t}-{k}": x[(t, k)] for t, k in combinations}))
    return pd.DataFrame(events), pd.DataFrame(monthly)


# --------------------------------------------------------------------------------------
# 6a. Model, variant and general schedule (kind -> software/serial -> maintenance schedule)
# --------------------------------------------------------------------------------------
def _full(x):
    return None if (x is None or (isinstance(x, float) and pd.isna(x)) or str(x).strip() == "") else str(x)


def modeller(data: Data) -> list[dict]:
    """List for the kind box: all selectable models."""
    return [dict(code=k, name=r.model_name, manufacturer=r.manufacturer) for k, r in data.model_df.iterrows()]


def condition_options(data: Data, model_code: str) -> dict:
    """Condition lists specific to the chosen model: {'program': [...], 'software': [...], 'serial': [...]}.
    An empty list means the condition is not needed for this model (the field stays locked in the interface)."""
    if model_code not in data.model_df.index:
        raise KeyError(f"Model not found: {model_code}")
    v = data.variant_df[data.variant_df.model_code == model_code]
    sec = {}
    for name, col in (("program", "program_condition"), ("software", "software_condition"), ("serial", "serial_condition")):
        values = []
        for x in v[col]:
            x = _full(x)
            if x and x not in values:
                values.append(x)
        sec[name] = values
    return sec


def resolve_variant(data: Data, model_code: str, program=None, software=None, serial=None) -> str:
    """Finds the variant id from the model and condition choices. Raises ValueError if a required condition is not chosen
    (the program makes no assumption: the user has to pick an option even if unsure)."""
    sec = condition_options(data, model_code)
    v = data.variant_df[data.variant_df.model_code == model_code]
    missing = []
    for name, value, col in (("program", program, "program_condition"), ("software", software, "software_condition"),
                           ("serial", serial, "serial_condition")):
        if not sec[name]:
            continue
        if value is None:
            missing.append({"program": "maintenance program", "software": "software version", "serial": "serial number"}[name])
        elif value not in sec[name]:
            raise ValueError(f"Invalid choice ({name}): {value}")
        else:
            v = v[v[col].map(_full) == value]
    if missing:
        raise ValueError("Condition that must be chosen: " + ", ".join(missing))
    return str(v.index[0])


def condition_text(data: Data, variant_id: str) -> str:
    vr = data.variant_df.loc[variant_id]
    return "; ".join(x for x in (_full(vr.program_condition), _full(vr.software_condition), _full(vr.serial_condition)) if x)


def general_schedule(data: Data, variant_id: str, r: float | None = None) -> dict:
    """General maintenance schedule of the model/variant for a device that has no record.
    If r is given, the number of days in which the hour thresholds fill is also calculated (u = 780r/365 hours/day)."""
    vr = data.variant_df.loc[variant_id]
    profile = vr.profile
    tiers = data.tiers[profile]
    row = []
    for k, o in sorted(tiers.items(), key=lambda kv: ORDER[kv[0]]):
        hours_day = round(o["hours"] / daily_usage(r, data.par)) if (o["hours"] is not None and r) else None
        valid = o["calendar"] if hours_day is None else min(o["calendar"], hours_day)
        row.append(dict(tier=k, calendar_day=o["calendar"], hours_threshold=o["hours"], hours_fill_day=hours_day,
                          valid_day=valid if (hours_day is not None or o["hours"] is None) else None,
                          mech=o["mech"], elec=o["elec"], duration=o["duration"], cost=o["cost"], task=o["task"]))
    kd = data.tier_df[data.tier_df.profile == profile]
    return dict(model_code=vr.model_code, model_name=data.model_df.loc[vr.model_code, "model_name"],
                variant_id=variant_id, condition=condition_text(data, variant_id), description=_full(vr.description),
                profile=profile, family_id=data.family_profile.loc[profile, "family_id"],
                family_name=data.family_profile.loc[profile, "family_name"], tiers=row,
                source=str(kd.threshold_source.iloc[0]), r=r)


def center_devices(data: Data, center: str) -> list[dict]:
    """Device list when a center is chosen: code, model, condition, age."""
    c = data.device[data.device.center == center]
    return [dict(code=code, model_name=data.model_df.loc[r["model"], "model_name"], condition=condition_text(data, r["variant_id"]),
                 age=(data.reference - parse_date(r["commissioning_date"])).days / 365.25) for code, r in c.iterrows()]


def center_name(data: Data, center: str) -> str:
    return str(data.center.loc[center, "name"]) if "name" in data.center.columns else center


def record_counts(data: Data) -> dict:
    """Counter in the interface: number of registered models, variants and maintenance profiles (the family count is used in the report)."""
    return dict(model=len(data.model_df), variant=len(data.variant_df), profile=len(data.tiers),
                family=int(data.family_profile.family_id.nunique()))


# --------------------------------------------------------------------------------------
# 6. Cihaz sorgusu (cihaz kodu -> kart)
# --------------------------------------------------------------------------------------
def lookup(data: Data, code: str, today: Date | None = None, scenario_name: str = "S0"):
    today = today or data.reference
    if today < data.reference:
        raise ValueError(f"The date is earlier than the reference date ({data.reference}) cannot be earlier.")
    d = next((x for x in data.device_states() if x.code == code), None)
    if d is None:
        raise KeyError(f"Device not found: {code}")
    scenario = data.scenarios[scenario_name]
    ku = data.usage(scenario, d.center)
    if today > d.now:
        d.c += ku.hours(d.now, today)
        d.now = today
    tiers_kind = data.tiers[d.kind]
    whole = tier_dates(d, tiers_kind, ku)
    s = next_due(d, tiers_kind, ku, merge_day(data))
    custom = tiers_kind[s["tier"]]
    r = float(data.center.loc[d.center, "patient_device_ratio"]) if not scenario.get("r") else scenario["r"]
    age = (today - d.commissioning).days / 365.25
    past = sorted(d.record)[-5:]
    last_record = sorted(d.record)[-1] if d.record else None
    # R1/R2 rutin katman
    r2_last = parse_date(data.device.loc[code, "last_r2_date"]) if "last_r2_date" in data.device.columns else None
    yen = evaluate_replacement(d, today, data.par)
    vnot = _full(data.center.loc[d.center, "data_note"]) if "data_note" in data.center.columns else None
    return dict(code=code, kind=d.kind, model=d.model, model_name=data.model_df.loc[d.model, "model_name"],
                condition=condition_text(data, d.variant), center=d.center, center_name=center_name(data, d.center),
                data_note=vnot, r=r, age=age, hours=d.c, today=today, d_counter=d.d_counter,
                past=past, last=last_record, whole=whole, next_due=s, custom=custom, r2_last=r2_last, replacement=yen)


def card_text(result: dict, data: Data) -> str:
    s, o = result["next_due"], result["custom"]
    sat = []
    add = sat.append
    add(f"DEVICE {result['code']}   |   query date: {result['today']:%d.%m.%Y}")
    add("=" * 78)
    add(f"Model: {result['model_name']}   Center: {result['center_name']}   Patient/device ratio r = {result['r']:g}")
    if result["condition"]:
        add(f"Condition: {result['condition']}")
    add(f"Age: {result['age']:.1f} years   Hour counter: {result['hours']:,.0f} hours   D counter: {result['d_counter']}".replace(",", "."))
    add("-" * 78)
    add("MAINTENANCE HISTORY (last 5 records)")
    for t, k, h, mk, el, tl in result["past"]:
        add(f"  {t:%d.%m.%Y}   Tier {k}   hour counter {h:>8,.0f}".replace(",", "."))
    if result["last"]:
        add(f"Last tier: {result['last'][1]} ({result['last'][0]:%d.%m.%Y})")
    add("-" * 78)
    add(f"NEXT MAINTENANCE: Tier {s['tier']}   estimated date: {s['date']:%d.%m.%Y}   "
         f"({(s['date'] - result['today']).days:+d} days)")
    first = {"calendar": "the calendar threshold fills first", "hours": "the hour threshold fills first",
           "both at once": "the calendar and hour thresholds fill on the same day"}[s["first"]]
    add(f"  First threshold to fill: {first}")
    others = [a for a in result["whole"] if a["tier"] != s["tier"]]
    if others:
        add("  Other tiers: " + "; ".join(f"{a['tier']} {a['date']:%d.%m.%Y}" for a in others))
    add(f"  Tasks: {o['task']}")
    add(f"  Labor hours: mechanical {o['mech']:g} + electronic/calibration {o['elec']:g}   Duration: {o['duration']:g} hours   Cost: {o['cost']:,.0f} TL (assumption)".replace(",", "."))
    add("-" * 78)
    add("ROUTINE LAYER: R1 every session (wiping, disinfection, device program)")
    if result["r2_last"]:
        r2_following = (pd.Timestamp(result["r2_last"]) + pd.DateOffset(months=1)).date()
        add(f"                R2 monthly: last {result['r2_last']:%d.%m.%Y}, next {r2_following:%d.%m.%Y}")
    add("-" * 78)
    y = result["replacement"]
    if y:
        E, Y = f"{y['E']:,}".replace(",", "."), f"{y['Y']:,}".replace(",", ".")
        add(f"REPLACEMENT WARNING ({y['trigger']}):  E = {E} TL/year   Y = {Y} TL/year   -> {y['decision']}")
    else:
        add("Replacement warning: none (the D counter, age and hour limits are not exceeded)")
    if result.get("data_note"):
        add("-" * 78)
        for part in textwrap.wrap("DATA NOTE: " + result["data_note"], 76):
            add(part)
    return "\n".join(sat)


# --------------------------------------------------------------------------------------
# 7. Self-check
# --------------------------------------------------------------------------------------
def test_et():
    par = dict(week_count=52.0, session_week=3.0, hours_session=5.0)
    error = 0

    def check(name, found, expected):
        nonlocal error
        done = found == expected
        error += (not done)
        print(f"  [{'OK ' if done else 'ERROR'}] {name}: {found}  (expected {expected})")

    print("Table 5 (time for the hour threshold to fill, days):")
    expected = {(1000, 3): 156, (1000, 4): 117, (1000, 6): 78, (4000, 3): 624, (4000, 4): 468, (4000, 6): 312,
                (8000, 3): 1248, (8000, 4): 936, (8000, 6): 624}
    for (h, r), day in expected.items():
        ku = Usage(lambda d, r=r: r, par)
        d0 = Date(2027, 1, 1)
        check(f"H={h} r={r}", (ku.date_find(d0, h) - d0).days, day)
    print("Worked example (tier A on 1 January, r=4, today 1 March):")
    ku = Usage(lambda d: 4.0, par)
    d = DeviceState("TEST", "2008K", "M", Date(2027, 1, 1), Date(2027, 3, 1), ku.hours(Date(2027, 1, 1), Date(2027, 3, 1)),
              {k: (Date(2027, 1, 1), 0.0) for k in "ACD"})
    tiers = {"A": dict(calendar=91, hours=1000.0), "C": dict(calendar=365, hours=4000.0), "D": dict(calendar=730, hours=8000.0)}
    A = [x for x in tier_dates(d, tiers, ku) if x["tier"] == "A"][0]
    check("calendar threshold", A["calendar"], Date(2027, 4, 2))
    check("hour threshold", A["hours"], Date(2027, 4, 28))
    check("first to fill", A["first"], "calendar")
    print("Higher tier on a tie:")
    d2 = DeviceState("T2", "2008K", "M", Date(2027, 1, 1), Date(2027, 1, 1), 0.0, {k: (Date(2027, 1, 1), 0.0) for k in "AC"})
    tiers2 = {"A": dict(calendar=365, hours=None), "C": dict(calendar=365, hours=None)}
    check("chosen tier", next_due(d2, tiers2, ku)["tier"], "C")
    print("Capacity ILP:")
    x, open = solve_capacity(["a", "b"], {"a": 1, "b": 0}, {"a": 3, "b": 2}, {"a": (2, 1), "b": (3, 1)}, [10, 10], 1.0)
    check("x_a, x_b", (x["a"], x["b"], open), (3, 1, False))
    x, open = solve_capacity(["a"], {"a": 6}, {"a": 6}, {"a": (2, 1)}, [10, 10], 1.0)
    check("capacity gap flag", (open, x["a"]), (True, 5))
    # ---- model / variant / example case tests (from Maintenance_Parameters.xlsx)
    print("Model, variant and example case:")
    v = Data()
    check("record counts (model, variant, profile, family)", tuple(record_counts(v).values()), (8, 15, 7, 6))
    check("device count", len(v.device), 70)
    check("device count per center", tuple(int((v.device.center == m).sum()) for m in ("M1", "M2", "M3")), (25, 25, 20))
    check("every device is linked to a profile", all(d.kind in v.tiers for d in v.device_states()), True)
    check("a kind that needs no model condition (Surdial X)", condition_options(v, "SRDX"), dict(program=[], software=[], serial=[]))
    sec = condition_options(v, "DLG")
    check("Dialog+ conditions (software, serial)", (len(sec["software"]), len(sec["serial"])), (2, 2))
    ok = lambda y, sr: v.variant_df.loc[resolve_variant(v, "DLG", None, sec["software"][y], sec["serial"][sr]), "profile"]
    check("Dialog+ old software + before threshold", ok(0, 0), "DLG-12")
    check("Dialog+ new software + before threshold", ok(1, 0), "DLG-12")
    check("Dialog+ old software + after threshold", ok(0, 1), "DLG-12")
    check("Dialog+ new software + after threshold", ok(1, 1), "DLG-24")
    try:
        resolve_variant(v, "DLG", None, sec["software"][1], None)
        missing_error = False
    except ValueError:
        missing_error = True
    check("warns when no serial is chosen", missing_error, True)
    k2 = v.variant_df.loc[resolve_variant(v, "2008K", condition_options(v, "2008K")["program"][1]), "profile"]
    check("2008K semi-annual program -> 6-month profile", k2, "2008-6A")
    check("K2 and K@home share a profile", (v.variant_df.loc["V-2008K2", "profile"], v.variant_df.loc["V-2008KH", "profile"]),
            ("2008-6A", "2008-6A"))
    g = general_schedule(v, "V-2008T", 4.0)
    check("2008T tier C r=4 hour threshold (days)", [x["hours_fill_day"] for x in g["tiers"] if x["tier"] == "C"][0], 468)
    check("example case note on the M1 card", "real data" in (lookup(v, [k for k in v.device.index if "-M1-" in k][0])["data_note"] or ""), True)
    print("ALL TESTS PASSED" if error == 0 else f"{error} TEST FAILED")
    return error == 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Hemodialysis device maintenance planner")
    ap.add_argument("code", nargs="?", help="device code (e.g. 2008T-M1-001; use --list for the codes)")
    ap.add_argument("--date", help="query date (YYYY-MM-DD); default: reference date")
    ap.add_argument("--scenario", default="S0", help="S0 (base), S1..S4")
    ap.add_argument("--listing", action="store_true", help="list example device codes")
    ap.add_argument("--test", action="store_true", help="run the validation tests")
    a = ap.parse_args(argv)
    if a.test:
        return 0 if test_et() else 1
    data = Data()
    if a.listing or not a.code:
        print("Modeller:", ", ".join(f"{m['code']} ({m['name']})" for m in modeller(data)))
        print("Example device codes:", ", ".join(list(data.device.index)[::6]))
        return 0
    code = a.code.strip().upper()
    if code not in data.device.index:
        near = [k for k in data.device.index if code.split("-")[-1] in k][:5]
        print(f"Device not found: {a.code}. Similar codes: {', '.join(near) or '-'}  (use --list for all)")
        return 1
    result = lookup(data, code, parse_date(a.date) if a.date else None, a.scenario)
    print(card_text(result, data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
