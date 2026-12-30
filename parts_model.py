# -*- coding: utf-8 -*-
"""Failure cost linked to part prices.

Data: the 'Spare_Part_Example' sheet of Maintenance_Parameters.xlsx (18 items from the ECE 4008 S Classic price list, EUR).
Which part is replaced in a failure is chosen at random according to the price band. The band weights, durations and the labor wage
are ASSUMPTIONS; following the technician's statement (most failed parts are cheap parts that the user touches and seals that wear over time)
the cheap bands get more weight. The price list is for the 4008 S; it is applied to the other models as a proxy.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from maintenance_planner import DATA_FILE

BANDS = ["< 10 €", "10 - 99,99 €", "100 - 499,99 €", "500 € and above"]
LIMITS = (10.0, 100.0, 500.0)
WEIGHT = (0.45, 0.30, 0.18, 0.07)              # assumption: which band of part a failure needs
LABOR_HOURS = (0.5, 1.5, 3.0, 6.0)             # assumption: repair labor hours
DOWNTIME_HOURS = (1.0, 3.0, 6.0, 12.0)              # assumption: time the device is out of service
FX_RATE = 55.03                                     # EUR/TL, CBRT indicative selling rate 24.12.2026 (can be changed)
LABOR_WAGE = 600.0                           # assumption: TL/labor hour


def band_no(eur: float) -> int:
    return int(np.searchsorted(LIMITS, eur, side="right"))


def part_list(file=DATA_FILE) -> pd.DataFrame:
    d = pd.read_excel(file, sheet_name="Spare_Part_Example", dtype={"code": str})
    d = d[d["code"].astype(str).str.fullmatch(r"\d{6,8}")].copy()      # skip the summary rows and notes
    d["price_eur"] = d["price_eur"].astype(float)
    d["band"] = d["price_eur"].map(band_no)
    return d.reset_index(drop=True)


def band_summary(p: pd.DataFrame, fx_rate: float = FX_RATE, weight=WEIGHT, labor_hours=LABOR_HOURS,
               wage: float = LABOR_WAGE) -> pd.DataFrame:
    """For each band: item count, average part price and expected failure cost."""
    row = []
    for b in range(4):
        g = p[p["band"] == b]
        avg = float(g["price_eur"].mean()) if len(g) else 0.0
        row.append({"Band": BANDS[b], "Item": len(g), "Avg. part (€)": round(avg, 2),
                      "Weight": weight[b], "Labor (labor hours)": labor_hours[b],
                      "Downtime (hours)": DOWNTIME_HOURS[b],
                      "Failure cost (TL)": round(avg * fx_rate + labor_hours[b] * wage)})
    return pd.DataFrame(row)


def expected_cost(p: pd.DataFrame, fx_rate: float = FX_RATE, weight=WEIGHT, wage: float = LABOR_WAGE) -> float:
    b = band_summary(p, fx_rate, weight, LABOR_HOURS, wage)
    return float((b["Failure cost (TL)"] * np.array(weight)).sum())


def part_sec(rng: np.random.Generator, p: pd.DataFrame, weight=WEIGHT):
    """Chooses a part for a failure (first the band, then one of the items in the band)."""
    suitable = [b for b in range(4) if (p["band"] == b).any()]
    w = np.array([weight[b] for b in suitable], float)
    b = int(rng.choice(suitable, p=w / w.sum()))
    g = p[p["band"] == b]
    return b, g.iloc[int(rng.integers(len(g)))]


def on_failure_cost(part_eur: float, band: int, fx_rate: float = FX_RATE, wage: float = LABOR_WAGE):
    """(cost TL, labor hours, downtime hours)"""
    return round(part_eur * fx_rate + LABOR_HOURS[band] * wage), float(LABOR_HOURS[band]), float(DOWNTIME_HOURS[band])
