# -*- coding: utf-8 -*-
"""Builds a separate Data object for the Gülhane case: real device list + synthetic maintenance history.

Real (hospital list and technician statement): the models of the 22 devices, estimated arrival year, daily patient count,
two shifts, annual in-house maintenance. Synthetic: the maintenance history from the arrival date to today (with the program's rule and
the delay distribution of maintenance_planner, fixed seed), hour counters (from age and usage), failures.
The next two years are a simulation.
"""
import copy
from datetime import date as Date, timedelta

import numpy as np
import pandas as pd

import maintenance_planner as bp
import gulhane_case as gv

SEED = 22
R_GULHANE = 4.0            # usually 2 patients per device per day, 3 sessions per week, 6 working days
CENTER = "G1"
SPARE_ORDER = 15            # the "15 YEDEK" (spare) label on the device
EN_FREQUENT_YEAR = 2013          # most frequent year for a device with an unknown arrival year


def patient_device_ratio(device_count: int) -> float:
    """r = patients / device. Technician statement: usually 2 patients per device per day (occasionally 3), 2 shifts.
    With 3 sessions per week and 6 working days, 2 patients per day gives r = 4 (6 if it were 3 patients, the upper bound)."""
    return R_GULHANE


def fx_rate(base: bp.Data) -> bp.Data:
    """base: the Data object of the example fleet (for the tier, variant and parameter tables)."""
    d = gv.load()
    n = len(d)
    r = patient_device_ratio(n)
    ref = base.reference
    v = copy.copy(base)
    v.center = pd.DataFrame([dict(
        center=CENTER, name="Gülhane Training Hospital", category="State", region="Central", shift=2.0, patient_device_ratio=r,
        description="Real device list and usage; synthetic maintenance history",
        data_note="Real devices; past maintenance, hour counters and failures are synthetic")]).set_index("center")
    rng = np.random.default_rng(SEED)
    ku = bp.Usage(lambda t: r, base.par)
    devices, records = [], []
    for i, row in d.iterrows():
        profile = gv.profile_find(row["brand_model"])
        if profile == "4008S":
            model, var = "4008S", "V-4008S"
        else:
            model, var = "DLG", "V-DLG-1"          # software and serial unknown: the short-interval (cautious) variant
        year = row["arrival_year_estimate"]
        year = EN_FREQUENT_YEAR if pd.isna(year) else int(year)
        commissioning = Date(year, 7, 1)
        tiers_kind = base.tiers[profile]
        code = f"{model}-{CENTER}-{int(row['order']):03d}"
        dur = bp.DeviceState(code, profile, CENTER, commissioning, commissioning, 0.0, {k: (commissioning, 0.0) for k in tiers_kind})
        while True:
            s = bp.next_due(dur, tiers_kind, ku)
            u = rng.random()
            delay = int(rng.integers(0, 11)) if u < 0.75 else int(rng.integers(11, 31)) if u < 0.95 else int(rng.integers(31, 76))
            t = max(s["date"], dur.now) + timedelta(days=delay)
            if t > ref:
                break
            bp.apply_tier(dur, s["tier"], t, ku, tiers_kind)
        hours = dur.c + ku.hours(dur.now, ref)
        for t, k2, h, mech, elec, cost in dur.record:
            records.append((code, t, k2, round(h, 1), mech, elec, cost))
        note = "real device"
        if int(row["order"]) == SPARE_ORDER:
            note = "real device, standby (labelled 15 YEDEK)"
        devices.append((code, model, var, CENTER, commissioning, round(hours, 1), ref - timedelta(days=int(rng.integers(2, 28))), "", note))
    v.device = pd.DataFrame(devices, columns=["device_code", "model", "variant_id", "center", "commissioning_date", "hour_counter",
                                              "last_r2_date", "serial_no", "data_note"]).set_index("device_code")
    v.record = pd.DataFrame(records, columns=["device_code", "date", "tier", "hour_counter", "labor_hours_mech",
                                              "labor_hours_elec", "cost_tl"])
    return v


def device_table(v: bp.Data) -> pd.DataFrame:
    """Matches the real list with the program code (for the device list view on screen)."""
    d = gv.load()
    codes = list(v.device.index)
    d = d.assign(code=codes[: len(d)])
    return d
