# -*- coding: utf-8 -*-
"""Runs the scenarios (S0-S4); performs the replacement and capacity analysis; writes the sheets that correspond to
Tables 7-10 of the article to Maintenance_Plan_Results.xlsx.

  python run_scenarios.py
"""
from collections import Counter
from datetime import date as Date

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import maintenance_planner as bp

OUTPUT = bp.FOLDER / "Maintenance_Plan_Results.xlsx"
SCENARIO_ORDER = ["S0", "S1", "S2", "S3", "S4"]


def fleet_table(data, device_states):
    """Table 7a: center/model/age distribution of the example case fleet."""
    row = []
    for d in device_states:
        row.append(dict(center=d.center, model=data.model_df.loc[d.model, "model_name"],
                          age=(data.reference - d.commissioning).days / 365.25, hours=d.c))
    df = pd.DataFrame(row)
    g = df.groupby(["center", "model"]).agg(device=("age", "size"), avg_age=("age", "mean"), max_age=("age", "max"),
                                           avg_hours=("hours", "mean")).round(1).reset_index()
    total = df.groupby("model").agg(device=("age", "size"), avg_age=("age", "mean"), max_age=("age", "max"),
                                     avg_hours=("hours", "mean")).round(1).reset_index()
    total.insert(0, "center", "Whole fleet")
    age10 = (df.age >= 10).sum()
    return pd.concat([g, total], ignore_index=True), int(age10), len(df)


def next_due_table(data, device_states, scenario):
    """Table 7b and device calendar: the next tier of each device at the reference date and the first threshold to fill."""
    row = []
    for d in device_states:
        ku = data.usage(scenario, d.center)
        s = bp.next_due(d, data.tiers[d.kind], ku, bp.merge_day(data))
        last = sorted(d.record)[-1] if d.record else None
        row.append(dict(device_code=d.code, model=data.model_df.loc[d.model, "model_name"], profile=d.kind, center=d.center,
                          age=round((data.reference - d.commissioning).days / 365.25, 1), hour_counter=round(d.c),
                          d_counter=d.d_counter, last_tier=last[1] if last else "-", last_date=last[0] if last else None,
                          next_due_tier=s["tier"], date=s["date"], remaining_day=(s["date"] - data.reference).days,
                          first_filling=s["first"]))
    return pd.DataFrame(row)


def scenario_summary(data):
    summary, monthly_whole, event_whole = [], [], []
    for name in SCENARIO_ORDER:
        sen = data.scenarios[name]
        event, monthly = bp.run_plan(data, sen, capacity_var=True)
        event_k, _ = bp.run_plan(data, sen, capacity_var=False)
        tiers = Counter(event.tier)
        hourly = event.dropna(subset=["efficiency"])          # only tiers with an hour threshold
        summary.append(dict(
            scenario=name, description=sen["description"], maintenance_count=len(event), uncapacitated_maintenance=len(event_k),
            A=tiers.get("A", 0), B=tiers.get("B", 0), C=tiers.get("C", 0), D=tiers.get("D", 0),
            hours_before_filling=int((event.first_filling == "hours").sum()), calendar_before_filling=int((event.first_filling == "calendar").sum()),
            equal=int((event.first_filling == "both at once").sum()),
            hours_thresholded_maintenances_hours_share=round((hourly.first_filling == "hours").mean(), 3) if len(hourly) else 0,
            pulled_forward=int((event.category == "pulled forward").sum()),
            mech_hours=round(event.mech_hours.sum(), 1), elec_hours=round(event.elec_hours.sum(), 1),
            cost_tl=int(event.cost_tl.sum()),
            avg_utilization_mech=round(monthly.mech_utilization.mean(), 3), avg_utilization_elec=round(monthly.elec_utilization.mean(), 3),
            max_utilization_mech=round(monthly.mech_utilization.max(), 3),
            capacity_gap_month=int((monthly.capacity_gap == "YES").sum()),
            month_finish_pending_total=int(monthly.deferred.sum())))
        monthly = monthly.copy(); monthly.insert(0, "scenario", name)
        event = event.copy(); event.insert(0, "scenario", name)
        monthly_whole.append(monthly); event_whole.append(event)
    return pd.DataFrame(summary), pd.concat(monthly_whole, ignore_index=True), pd.concat(event_whole, ignore_index=True)


def replacement_table(data, device_states):
    row = [x for x in (bp.evaluate_replacement(d, data.reference, data.par) for d in device_states) if x]
    df = pd.DataFrame(row).sort_values(["decision", "age"], ascending=[False, False]).reset_index(drop=True)
    df["model"] = df["model"].map(data.model_df["model_name"])
    df = df.rename(columns={"kind": "profile"})
    sensitivity = []
    for oc in (0.75, 1.0, 1.25):
        for bc in (0.8, 1.0, 1.2):
            n = sum(1 for d in device_states
                    if (x := bp.evaluate_replacement(d, data.reference, data.par, oc, bc)) and x["decision"] == "Replacement recommended")
            sensitivity.append(dict(repair_cost_factor=oc, device_price_factor=bc, replacement_recommended=n))
    return df, pd.DataFrame(sensitivity)


def format_workbook(file):
    wb = load_workbook(file)
    fill = PatternFill("solid", start_color="D9E1F2")
    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
        for h in ws[1]:
            h.font = Font(name="Arial", size=10, bold=True)
            h.fill = fill
            h.alignment = Alignment(wrap_text=True, vertical="center")
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = Font(name="Arial", size=10)
                if isinstance(c.value, float) and ("utilization" in str(ws.cell(1, c.column).value) or "share" in str(ws.cell(1, c.column).value)):
                    c.number_format = "0.0%"
                if hasattr(c.value, "year"):
                    c.number_format = "yyyy-mm-dd"
        for i, col in enumerate(ws.columns, 1):
            en = max((len(str(c.value)) if c.value is not None else 0) for c in col)
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, en + 2), 60)
    wb.save(file)


def efficiency_table(event):
    """Efficiency indicator in the style of Demiral (2006): hours used until the maintenance / hour threshold.
    Only tiers with an hour threshold (A, C, D in the Fresenius 2008 families) are counted."""
    o = event.dropna(subset=["efficiency"])
    rows = []
    for name, g in o.groupby("scenario", sort=False):
        for tiers, h in [("All", g)] + [(k, g[g.tier == k]) for k in sorted(o.tier.unique())]:
            if len(h) == 0:
                continue
            cal, saa = h[h.first_filling == "calendar"], h[h.first_filling == "hours"]
            rows.append(dict(
                scenario=name, tier=tiers, event=len(h), avg_efficiency=round(h.efficiency.mean(), 3),
                calendar_before_avg=round(cal.efficiency.mean(), 3) if len(cal) else None,
                hours_before_avg=round(saa.efficiency.mean(), 3) if len(saa) else None,
                threshold_exceeded_event=int((h.efficiency > 1.0).sum()),
                unused_hours_share=round(1 - h.efficiency.clip(upper=1.0).mean(), 3)))
    return pd.DataFrame(rows)


def run():
    data = bp.Data()
    device_states = data.device_states()
    s0 = data.scenarios["S0"]
    fleet, age10, n = fleet_table(data, device_states)
    calendar = next_due_table(data, device_states, s0)
    t7b = (calendar.groupby(["profile", "next_due_tier"]).agg(
        device=("device_code", "size"), calendar_before=("first_filling", lambda x: (x == "calendar").sum()),
        hours_before=("first_filling", lambda x: (x == "hours").sum()), equal=("first_filling", lambda x: (x == "both at once").sum()),
        overdue=("remaining_day", lambda x: (x < 0).sum()), avg_remaining_day=("remaining_day", "mean")).round(1).reset_index())
    summary, monthly, event = scenario_summary(data)
    yen, sensitivity = replacement_table(data, device_states)
    efficiency = efficiency_table(event)
    column_x = [c for c in monthly.columns if c.startswith("x_")]
    with pd.ExcelWriter(OUTPUT, engine="openpyxl") as w:
        pd.DataFrame([("This file", "Generated by run_scenarios.py; the values are the result of the inputs in Maintenance_Parameters.xlsx."),
                      ("Table7a_Fleet", "Center, model and age distribution of the example case fleet (M1: an example case set in the context of Gülhane Training Hospital; not real data)"),
                      ("Table7b_Next_due", "Distribution of the next tier at the reference date (31.12.2026) and the first threshold to fill"),
                      ("Table8_Scenario", "12-month plan summary by scenario (2027)"),
                      ("Table9_Replacement", "Devices entering the replacement analysis, comparison of E and Y + sensitivity"),
                      ("Table10_Capacity", "Monthly ILP output: x_j, utilization ratio, capacity gap"),
                      ("Device_Calendar", "For each device the last tier and the next tier/date"),
                      ("Plan_Events", "All planned maintenance events (per scenario; including the used_hours and efficiency columns)"),
                      ("Efficiency_Indicator", "Hours used until the maintenance / hour threshold (per scenario and tier)"),
                      ("Not", "Labor hours, duration and TL values are ASSUMPTIONS; the fleet is synthetic and contains no data taken from a real hospital.")],
                     columns=["Sheet", "Description"]).to_excel(w, "Readme", index=False)
        fleet.to_excel(w, "Table7a_Fleet", index=False)
        t7b.to_excel(w, "Table7b_Next_due", index=False)
        summary.to_excel(w, "Table8_Scenario", index=False)
        yen.to_excel(w, "Table9_Replacement", index=False)
        sensitivity.to_excel(w, "Table9_Replacement", index=False, startrow=len(yen) + 3)
        monthly[["scenario", "month", "mandatory", "done", "deferred", *column_x, "mech_load", "elec_load", "mech_utilization",
               "elec_utilization", "capacity_gap"]].to_excel(w, "Table10_Capacity", index=False)
        calendar.to_excel(w, "Device_Calendar", index=False)
        event.to_excel(w, "Plan_Events", index=False)
        efficiency.to_excel(w, "Efficiency_Indicator", index=False)
    format_workbook(OUTPUT)
    return dict(data=data, fleet=fleet, age10=age10, n=n, t7b=t7b, summary=summary, monthly=monthly, event=event, yen=yen,
                sensitivity=sensitivity, calendar=calendar, efficiency=efficiency)


if __name__ == "__main__":
    r = run()
    pd.set_option("display.width", 250, "display.max_columns", 40)
    print("Table 7a\n", r["fleet"], f"\nage>=10: {r['age10']}/{r['n']}")
    print("\nTable 7b\n", r["t7b"])
    print("\nTable 8\n", r["summary"].drop(columns="description").T)
    print("\nTable 9 (first 12)\n", r["yen"].head(12), f"\nreplacement list: {len(r['yen'])} devices, recommended: {(r['yen'].decision == 'Replacement recommended').sum()}")
    print(r["sensitivity"])
    print("\nTable 10 (S0)\n", r["monthly"][r["monthly"].scenario == "S0"][["month", "mandatory", "done", "deferred", "mech_load", "elec_load", "mech_utilization", "elec_utilization", "capacity_gap"]])
