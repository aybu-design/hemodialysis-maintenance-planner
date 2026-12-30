# -*- coding: utf-8 -*-
"""Four-year maintenance simulation: past 2 years (2025-2026) + next 2 years (2027-2028).

Past half: the realized (example case) records in Maintenance_Parameters.xlsx > Maintenance_Record sheet.
Future half: the plan built month by month with maintenance_planner.run_plan (double threshold + ILP capacity).
This file does not draw the screen; both the Streamlit interface (app.py) and the report figures (simulation_figures.py)
use the same functions.

Command line:
    python simulation.py            # writes the Excel output (Maintenance_Simulation_Results.xlsx)
"""
from __future__ import annotations

from datetime import date as Date
from pathlib import Path

import pandas as pd

import maintenance_planner as bp

FOLDER = Path(__file__).resolve().parent
OUTPUT = FOLDER / "Maintenance_Simulation_Results.xlsx"
PAST_START = Date(2025, 1, 1)
FUTURE_MONTH = 24
TIERS = ["A", "B", "C", "D"]


def months(past_start: Date = PAST_START, future_month: int = FUTURE_MONTH) -> list[str]:
    first = pd.Period(past_start, "M")
    last = pd.Period(Date(2027, 1, 1), "M") + future_month - 1
    return [str(p) for p in pd.period_range(first, last, freq="M")]


def event_table(data: bp.Data, scenario_name: str = "S0", future_month: int = FUTURE_MONTH):
    """Past records + planned events in one table. The plan's monthly ILP summary is also returned."""
    past = data.record.copy()
    past["date"] = pd.to_datetime(past["date"])
    past = past[(past["date"] >= pd.Timestamp(PAST_START)) & (past["date"] <= pd.Timestamp(data.reference))]
    g = pd.DataFrame({
        "date": past["date"], "code": past["device_code"], "tier": past["tier"],
        "mech_hours": past["labor_hours_mech"], "elec_hours": past["labor_hours_elec"],
        "cost_tl": past["cost_tl"], "period": "Past (record)", "combined": False, "merged": None})
    ol, plan_month = bp.run_plan(data, data.scenarios[scenario_name], 2027, future_month)
    f = pd.DataFrame({
        "date": pd.to_datetime(ol["planned"]), "code": ol["code"], "tier": ol["tier"],
        "mech_hours": ol["mech_hours"], "elec_hours": ol["elec_hours"],
        "cost_tl": ol["cost_tl"], "period": "Future (plan)", "combined": ol["combined"], "merged": ol["merged"]})
    whole = pd.concat([g, f], ignore_index=True)
    whole["month"] = whole["date"].dt.strftime("%Y-%m")
    whole["model"] = whole["code"].map(data.device["model"])
    whole["center"] = whole["code"].map(data.device["center"])
    return whole.sort_values(["date", "code"]).reset_index(drop=True), plan_month


def monthly_table(data: bp.Data, events: pd.DataFrame, plan_month: pd.DataFrame) -> pd.DataFrame:
    """Maintenance count per month (by tier), load, utilization, cost, cumulative cost."""
    b_mech, b_elec = data.par["capacity_mechanical_hours_month"], data.par["capacity_electronic_hours_month"]
    e = data.par["efficiency_e"]
    month_listing = months()
    count = events.pivot_table(index="month", columns="tier", values="code", aggfunc="count", fill_value=0)
    count = count.reindex(index=month_listing, columns=TIERS, fill_value=0)
    load = events.groupby("month").agg(mech_load=("mech_hours", "sum"), elec_load=("elec_hours", "sum"),
                                    cost_tl=("cost_tl", "sum")).reindex(month_listing, fill_value=0.0)
    a = count.join(load)
    a["total"] = count.sum(axis=1)
    a["mech_utilization"] = a["mech_load"] / (e * b_mech)
    a["elec_utilization"] = a["elec_load"] / (e * b_elec)
    a["period"] = ["Past (record)" if m <= data.reference.strftime("%Y-%m") else "Future (plan)" for m in a.index]
    open = set(plan_month.loc[plan_month["capacity_gap"] == "YES", "month"])
    a["capacity_gap"] = ["YES" if m in open else "" for m in a.index]
    a["cumulative_cost_tl"] = a["cost_tl"].cumsum()
    a.index.name = "month"
    return a.reset_index()


def device_month_matrix(data: bp.Data, events: pd.DataFrame) -> pd.DataFrame:
    """Row = device, column = month, value = the highest tier done in that month (0 = no maintenance)."""
    order = bp.ORDER
    o = events.assign(s=events["tier"].map(order))
    m = o.pivot_table(index="code", columns="month", values="s", aggfunc="max")
    m = m.reindex(index=list(data.device.index), columns=months()).fillna(0).astype(int)
    return m


def scenario_compare(data: bp.Data, future_month: int = FUTURE_MONTH) -> pd.DataFrame:
    """24-month summary of all scenarios (S0-S4)."""
    row = []
    b_mech, b_elec = data.par["capacity_mechanical_hours_month"], data.par["capacity_electronic_hours_month"]
    e = data.par["efficiency_e"]
    for name, s in data.scenarios.items():
        ol, month = bp.run_plan(data, s, 2027, future_month)
        row.append(dict(
            scenario=name, description=s["description"], maintenance_count=len(ol), cost_tl=ol["cost_tl"].sum(),
            deferred=int(month["deferred"].sum()), capacity_gap_month=int((month["capacity_gap"] == "YES").sum()),
            max_mech_utilization=month["mech_load"].max() / (e * b_mech),
            max_elec_utilization=month["elec_load"].max() / (e * b_elec)))
    return pd.DataFrame(row)


def annual_summary(monthly: pd.DataFrame) -> pd.DataFrame:
    a = monthly.assign(year=monthly["month"].str[:4])
    y = a.groupby("year").agg(period=("period", "first"), A=("A", "sum"), B=("B", "sum"), C=("C", "sum"),
                             D=("D", "sum"), total=("total", "sum"), mech_load=("mech_load", "sum"),
                             elec_load=("elec_load", "sum"), cost_tl=("cost_tl", "sum"),
                             peak_mech_utilization=("mech_utilization", "max"),
                             peak_elec_utilization=("elec_utilization", "max")).reset_index()
    return y


def simule_et(data: bp.Data, scenario_name: str = "S0"):
    ol, plan_month = event_table(data, scenario_name)
    month = monthly_table(data, ol, plan_month)
    return dict(events=ol, monthly=month, matrix=device_month_matrix(data, ol), annual=annual_summary(month))


def excel_sw(data: bp.Data, file: Path = OUTPUT):
    s = simule_et(data, "S0")
    kars = scenario_compare(data)
    with pd.ExcelWriter(file, engine="openpyxl") as w:
        pd.DataFrame([
            ("This file", "Generated by simulation.py (example case; not real hospital data)."),
            ("Monthly_48m", "2025-01 ... 2028-12: the first 24 months are records (past), the last 24 months are the plan (future); tier counts, load, utilization, cost"),
            ("Annual_Summary", "Summary per year"),
            ("Scenario_24m", "Comparison of the S0-S4 scenarios for 2027-2028"),
            ("Device_Month_Matrix", "Row = device, column = month; value = the highest tier done in that month (1=A, 2=B, 3=C, 4=D, 0=none)"),
            ("Events", "Past records and all planned maintenance events")], columns=["Sheet", "Description"]
        ).to_excel(w, "Readme", index=False)
        s["monthly"].to_excel(w, "Monthly_48m", index=False)
        s["annual"].to_excel(w, "Annual_Summary", index=False)
        kars.to_excel(w, "Scenario_24m", index=False)
        s["matrix"].to_excel(w, "Device_Month_Matrix")
        s["events"].assign(date=s["events"]["date"].dt.date).to_excel(w, "Events", index=False)
    return s, kars


if __name__ == "__main__":
    v = bp.Data()
    s, k = excel_sw(v)
    pd.set_option("display.width", 220, "display.max_columns", 30)
    print(s["annual"].round(3).to_string())
    print(k.drop(columns="description").round(3).to_string())
    print("written:", OUTPUT)
