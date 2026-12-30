# -*- coding: utf-8 -*-
"""Generates the flowcharts (Graphviz). The function name under each box is the real function in the program.

    python flowcharts.py [output_folder]
Generated files: flow1_overview.png, flow2_next_due.png, flow3_plan.png, flow4_routing.png, flow5_failure_tracking.png
"""
import subprocess
import sys
from pathlib import Path

FONT = "DejaVu Sans"
STYLE = {"start": 'shape=box, style="rounded,filled", fillcolor="#DCE8F4"',
        "step": 'shape=box, style="rounded,filled", fillcolor="#F4F6F8"',
        "decision": 'shape=diamond, style=filled, fillcolor="#FFF2D6"',
        "iyi": 'shape=box, style="rounded,filled", fillcolor="#DDEFDD"',
        "warning": 'shape=box, style="rounded,filled", fillcolor="#F7D9D9"'}


def dot(name, nodes, edges, folder, rankdir="TB"):
    s = [f'digraph G {{ rankdir={rankdir}; nodesep=0.35; ranksep=0.32; dpi=150;',
         f'node [fontname="{FONT}", fontsize=11, color="#5B6770", penwidth=1.3, margin="0.18,0.10"];',
         f'edge [fontname="{FONT}", fontsize=10, color="#5B6770", penwidth=1.3];']
    for k, (category, text) in nodes.items():
        s.append(f'{k} [{STYLE[category]}, label="{text}"];')
    for e in edges:
        a, b = e[0], e[1]
        et = f' [label="{e[2]}"]' if len(e) > 2 else ""
        s.append(f"{a} -> {b}{et};")
    s.append("}")
    source = "\n".join(s)
    Path(folder, name + ".dot").write_text(source, encoding="utf-8")
    subprocess.run(["dot", "-Tpng", f"-o{Path(folder, name + '.png')}", str(Path(folder, name + ".dot"))], check=True)


def generate(folder="."):
    Path(folder).mkdir(parents=True, exist_ok=True)
    dot("flow1_general", {
        "a": ("start", "Start: the Excel parameter file is read\\nData()"),
        "b": ("step", "User enters a device code and a date\\nlookup()"),
        "c": ("decision", "Is the device code registered?"),
        "d": ("step", "Model and condition (software, serial, program)\\nare chosen; the variant is found\\nresolve_variant(), general_schedule()"),
        "e": ("step", "Device, variant and maintenance profile are found\\ndevice_states()"),
        "f": ("step", "Daily usage from the center's r value\\nu = 780·r / 365\\ndaily_usage()"),
        "g": ("step", "For each tier the date when the calendar and\\nhour thresholds fill is found\\ntier_dates()"),
        "h": ("step", "The tier with the earliest date is chosen; a higher tier\\ndue within 7 days is chosen instead (Figure 3.2)\\nnext_due()"),
        "i": ("decision", "D counter ≥ 5 or age ≥ 10 years\\nor hours ≥ 40,000?"),
        "j": ("step", "Annual maintenance + repair + downtime cost (E)\\nis compared with the new device cost (Y)\\nevaluate_replacement()"),
        "k": ("decision", "E > Y mi?"),
        "l": ("warning", "Decision: Replacement recommended"),
        "m": ("iyi", "Decision: Keep maintaining"),
        "n": ("step", "Maintenance card: tier, date, tasks,\\nlabor hours, duration, cost, history\\ncard_text()"),
        "o": ("start", "Finish"),
    }, [("a", "b"), ("b", "c"), ("c", "d", "no"), ("c", "e", "yes"), ("d", "f"), ("e", "f"), ("f", "g"), ("g", "h"), ("h", "i"),
        ("i", "j", "yes"), ("i", "m", "no"), ("j", "k"), ("k", "l", "yes"), ("k", "m", "no"), ("l", "n"), ("m", "n"), ("n", "o")],
        folder)
    dot("flow2_next_due", {
        "a": ("start", "Device state: last maintenance date and counters\\nnext_due()"),
        "b": ("step", "For the next tier k\\ntier_dates()"),
        "c": ("step", "Calendar date = last maintenance + T(k)"),
        "d": ("decision", "Does tier k have an\\nhour threshold?"),
        "e": ("step", "Hour date = today + remaining hours / daily usage"),
        "f": ("step", "The tier's date = the earlier of the two dates\\nfirst threshold to fill: calendar, hours or both at once"),
        "g": ("decision", "Any tier\\nleft?"),
        "h": ("step", "Sort by date; if dates are equal choose the higher tier"),
        "h2": ("step", "If a higher tier is due at most merge_days (7) days\\nafter the earliest date, the higher tier\\nis chosen and covers the lower tier"),
        "i": ("start", "Next maintenance: tier, date, first threshold to fill"),
        "j": ("step", "When maintenance is done, apply_tier():\\nthe higher tier resets the counters of the lower tiers;\\nif D is done, the D counter increases"),
    }, [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e", "yes"), ("d", "f", "no"), ("e", "f"), ("f", "g"), ("g", "b", "yes"),
        ("g", "h", "no"), ("h", "h2"), ("h2", "i"), ("i", "j")], folder)
    dot("flow3_plan", {
        "a": ("start", "Plan year and usage scenario (S0-S4) are chosen\\nrun_plan()"),
        "b": ("step", "Month m = 1"),
        "c": ("step", "Each device's next maintenance is found (Figure 3.2)\\nDue within the month: mandatory (lower bound)\\nDue within w days after month end: can be pulled forward (upper bound)"),
        "d": ("step", "Capacity model (integer linear programming):\\nmaximum number of maintenances; mechanical and electronic\\ntechnician hours must not exceed capacity\\nsolve_capacity()"),
        "e": ("decision", "Is there a solution?"),
        "f": ("warning", "Capacity gap warning;\\nthe mandatory lower bound is relaxed"),
        "g": ("step", "Selected maintenances are assigned starting\\nfrom the devices with the earliest dates; counters are updated\\napply_tier()"),
        "h": ("step", "Monthly load, utilization, cost and efficiency are recorded"),
        "i": ("decision", "Last month?"),
        "j": ("step", "m = m + 1"),
        "k": ("start", "Excel output: maintenance events and monthly plan\\nrun_scenarios.py, simulation.py"),
    }, [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e"), ("e", "g", "yes"), ("e", "f", "no"), ("f", "g"), ("g", "h"), ("h", "i"),
        ("i", "k", "yes"), ("i", "j", "no"), ("j", "c")], folder)
    dot("flow4_routing", {
        "a": ("start", "Day, daily patient count and the devices\\nentering maintenance (start, duration) are entered\\nassign_day()"),
        "b": ("step", "Patients are split evenly into two shifts;\\neach patient is assigned to a device and a shift\\nsplit_shifts()"),
        "c": ("step", "Device-shift pairs that overlap with maintenance are blocked;\\nunblocked patients stay where they are"),
        "d": ("decision", "Is there a blocked patient?"),
        "e": ("step", "In the same shift, a place is looked for first on the spare\\ndevice, then on a device with a free slot"),
        "f": ("decision", "Is a place found?"),
        "g": ("step", "A place is looked for in the other shift"),
        "h": ("decision", "Is a place found?"),
        "i": ("warning", "The patient is put on the 'no place' list"),
        "j": ("step", "The patient is assigned to the new device;\\na routing record is kept"),
        "k": ("step", "Device bars (session, disinfection, maintenance) and\\nidle-hour times are calculated\\nplot_gantt(), idle_hours_table()"),
        "l": ("start", "Gantt chart, routing table, idle hours"),
    }, [("a", "b"), ("b", "c"), ("c", "d"), ("d", "e", "yes"), ("d", "k", "no"), ("e", "f"), ("f", "j", "yes"), ("f", "g", "no"),
        ("g", "h"), ("h", "j", "yes"), ("h", "i", "no"), ("i", "d"), ("j", "d"), ("k", "l")], folder)
    dot("flow5_failure_tracking", {
        "a": ("start", "Fleet state and date\\nTracker.list()"),
        "b": ("step", "Each device's next maintenance and remaining days;\\nstatus: overdue, this week, upcoming, planned"),
        "c": ("decision", "What is the event?"),
        "d": ("step", "Maintenance done: Tracker.complete()\\ncounters are updated with apply_tier();\\nthe difference from the plan is recorded"),
        "e": ("step", "Failure reported: Tracker.report_failure()\\npart price × exchange rate + labor = cost"),
        "f": ("decision", "Is the next planned maintenance\\nwithin 30 days?"),
        "g": ("iyi", "Suggestion: do it in the same visit as the repair"),
        "h": ("step", "Suggestion: plan it as a separate job"),
        "i": ("step", "Plan events are grouped by center;\\nmaintenances are only pulled forward\\ngroup_visits()"),
        "j": ("start", "Current list, visit plan, Excel output"),
        "k": ("step", "Simulated failure: at Weibull(β, η) intervals\\na part band is chosen; cost and downtime are written\\nfailure_sim.simulate()"),
    }, [("a", "b"), ("b", "c"), ("c", "d", "maintenance"), ("c", "e", "failure"), ("c", "i", "grouping"), ("e", "f"), ("f", "g", "yes"),
        ("f", "h", "no"), ("d", "j"), ("g", "j"), ("h", "j"), ("i", "j"), ("k", "j")], folder)


if __name__ == "__main__":
    generate(sys.argv[1] if len(sys.argv) > 1 else ".")
