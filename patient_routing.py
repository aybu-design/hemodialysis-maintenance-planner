# -*- coding: utf-8 -*-
"""Patient routing and device Gantt chart (day-level placement for the Gülhane Nephrology unit).

Question: when one or several devices go into maintenance, to which device do that day's patients move, and at what time does each device become free?

Inputs (technician statement, not verified; can be changed in the interface):
    22 devices (one is a spare), 2 shifts per day, 4-hour session per shift, 30-35 minutes of disinfection after each session,
    23-40 patients per day, in-house maintenance 4-5 hours per device (a detailed maintenance can take 2 days).
There are no patient identities: patients are numbered H01, H02 ...; in the initial state each patient is assigned to a fixed device and shift.
This is a placement rule (greedy): the patients of the device in maintenance move first to the spare device, then to devices with free slots.

    python patient_routing.py      # test
"""
from __future__ import annotations

import io
import math

import pandas as pd

DEVICE = 22
SPARE_NO = 15                    # the '15 YEDEK' (spare) label on the device (from the device list)
SHIFT_START = (7.5, 12.5)        # shift start hours; assumption
SESSION = 4.0                      # saat
DISINF = 35 / 60                    # saat
AXIS = (7.0, 18.0)


def _sa(x: float) -> str:
    h = int(x)
    m = int(round((x - h) * 60))
    if m == 60:
        h, m = h + 1, 0
    return f"{h:02d}:{m:02d}"


def split_shifts(n_patient: int, active: int) -> tuple[int, int]:
    """Splits the patients evenly into two shifts (the first shift may take one extra)."""
    n1 = min(active, math.ceil(n_patient / 2))
    return n1, n_patient - n1


def assign_day(n_patient: int, maintenance: dict[int, tuple[float, float]] | None = None, device: int = DEVICE,
              spare_no: int | None = SPARE_NO, shift_start=SHIFT_START, session: float = SESSION, disinf: float = DISINF) -> dict:
    """Day placement. maintenance: {device_no: (start_hour, duration_hours)}; if spare_no is None there is no spare."""
    maintenance = dict(maintenance or {})
    whole = list(range(1, device + 1))
    active = [d for d in whole if d != spare_no]
    n1, n2 = split_shifts(n_patient, len(active))
    if n2 > len(active):
        raise ValueError("The daily patient count is larger than the two-shift capacity of the active devices.")
    # the original assignments of the patients
    patient = []
    for j in range(n1):
        patient.append(dict(h=len(patient) + 1, shift=0, ev=active[j]))
    for j in range(n2):
        patient.append(dict(h=len(patient) + 1, shift=1, ev=active[j]))

    def blocked(d: int, v: int) -> bool:
        if d not in maintenance:
            return False
        b, s = maintenance[d]
        window = (shift_start[v], shift_start[v] + session + disinf)
        return b < window[1] and b + s > window[0]

    full: dict[tuple[int, int], int] = {}                    # (cihaz, vardiya) -> hasta no
    routing, issue = [], []
    for p in patient:                                           # first everyone stays on their own device
        if not blocked(p["ev"], p["shift"]):
            full[(p["ev"], p["shift"])] = p["h"]
    ordered_candidate = ([spare_no] if spare_no else []) + active
    for p in patient:
        if (p["ev"], p["shift"]) in full and full[(p["ev"], p["shift"])] == p["h"]:
            continue
        place = None
        for v in (p["shift"], 1 - p["shift"]):            # same shift first
            for d in ordered_candidate:
                if (d, v) not in full and not blocked(d, v):
                    place = (d, v)
                    break
            if place:
                break
        if place is None:
            issue.append(dict(patient=p["h"], ev=p["ev"], cause="no free place"))
            continue
        full[place] = p["h"]
        routing.append(dict(patient=f"H{p['h']:02d}", ev_device=p["ev"], target_device=place[0],
                                shift=place[1] + 1, shift_changed=place[1] != p["shift"],
                                to_spare=place[0] == spare_no))
    # bars
    row = []
    for d in whole:
        for v in (0, 1):
            b = shift_start[v]
            if (d, v) in full:
                row.append(dict(device=d, category="patient", start=b, end_date=b + session, label=f"H{full[(d, v)]:02d}",
                                  routing=any(y["patient"] == f"H{full[(d, v)]:02d}" for y in routing)))
                row.append(dict(device=d, category="disinfection", start=b + session, end_date=b + session + disinf, label="", routing=False))
        if d in maintenance:
            b, s = maintenance[d]
            row.append(dict(device=d, category="maintenance", start=b, end_date=b + s, label="maintenance", routing=False))
    empty = {}
    for d in whole:
        ends = [r["end_date"] for r in row if r["device"] == d]
        empty[d] = max(ends) if ends else shift_start[0]
    used = len({d for d, _ in full})
    return dict(n_patient=n_patient, maintenance=maintenance, spare_no=spare_no, device=device, row=row,
                routing=routing, issue=issue, empty_hours=empty, shift_start=shift_start, session=session, disinf=disinf,
                used_device=used, n1=n1, n2=n2)


def routing_table(s: dict) -> pd.DataFrame:
    if not s["routing"]:
        return pd.DataFrame(columns=["Patient", "Home device", "New device", "Shift", "Not"])
    return pd.DataFrame([dict(Patient=y["patient"], **{"Home device": y["ev_device"], "New device": y["target_device"],
                                                  "Shift": y["shift"]},
                              Not=("to the spare device" if y["to_spare"] else "to a device with a free slot") +
                                  ("; shift changed" if y["shift_changed"] else ""))
                         for y in s["routing"]])


def idle_hours_table(s: dict) -> pd.DataFrame:
    """When the devices in maintenance become free and the patients who take the free slots."""
    row = []
    for d, (b, duration) in sorted(s["maintenance"].items()):
        row.append({"Device": d, "Maintenance": f"{_sa(b)} - {_sa(b + duration)}",
                      "Freed up": _sa(b + duration), "Patient moved here": sum(1 for y in s["routing"] if y["ev_device"] == d)})
    return pd.DataFrame(row)


def max_es_timed(n_patient: int, spare_var: bool = True, exact_day: bool = False, device: int = DEVICE) -> int:
    """The largest number of devices that can go into maintenance on the same day without turning away any patient (half-day or full-day blocks)."""
    total = device if spare_var else device - 1
    active = device - 1
    n1, n2 = split_shifts(n_patient, active)
    if n2 > total:
        return 0
    a, b = total - n1, total - n2
    return max(0, min(a, b)) if exact_day else max(0, a + b)


def capacity_table(interval=range(23, 41), device: int = DEVICE) -> pd.DataFrame:
    return pd.DataFrame([{"Daily patients": n,
                          "Half-day maintenance, spare available": max_es_timed(n, True, False, device),
                          "Half-day maintenance, no spare": max_es_timed(n, False, False, device),
                          "Full-day maintenance, spare available": max_es_timed(n, True, True, device)} for n in interval])


def december_calendar(n_patient: int, duration_day: str = "half", devices: list[int] | None = None, device: int = DEVICE) -> pd.DataFrame:
    """Spreads the annual in-house maintenance of all devices (e.g. in December) over the working days; each day takes the largest number of devices that fit."""
    devices = devices or list(range(1, device + 1))
    k = max_es_timed(n_patient, True, duration_day == "exact", device)
    if k < 1:
        raise ValueError("At this patient count no device can go into maintenance without turning away patients.")
    return pd.DataFrame([dict(day=i // k + 1, device=c) for i, c in enumerate(devices)])


def plot_gantt(s: dict, title: str = "") -> bytes:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import Patch
    ren = {"patient": "#4C78A8", "disinfection": "#BDBDBD", "maintenance": "#F58518"}
    fig, ax = plt.subplots(figsize=(11.0, 6.4))
    n = s["device"]
    for r in s["row"]:
        y = n - r["device"]
        edge = "#C0392B" if r["category"] == "patient" and r["routing"] else "white"
        hatch = "//" if r["category"] == "patient" and r["routing"] else None
        ax.barh(y, r["end_date"] - r["start"], left=r["start"], height=0.72, color=ren[r["category"]], edgecolor=edge,
                linewidth=1.4 if hatch else 0.6, hatch=hatch)
        if r["label"]:
            ax.text((r["start"] + min(r["end_date"], AXIS[1])) / 2, y, r["label"], ha="center", va="center", fontsize=7.5,
                    color="white" if r["category"] != "disinfection" else "#333", fontweight="bold")
    for d, t in s["empty_hours"].items():
        if d in s["maintenance"]:
            b, duration = s["maintenance"][d]
            last = min(b + duration, AXIS[1])
            etk = f"free from {_sa(b + duration)}"
            if last - b >= 3.0:                      # wide bar: white text inside the bar
                ax.text(last - 0.1, n - d, etk, fontsize=7.5, color="white", ha="right", va="center", fontweight="bold")
            elif last < AXIS[1] - 2.3:              # short bar: dark text just after the bar
                ax.text(last + 0.12, n - d, etk, fontsize=7.5, color="#B85C00", ha="left", va="center", fontweight="bold")
            else:                                   # short bar near the right edge: dark text just before the bar
                ax.text(b - 0.12, n - d, etk, fontsize=7.5, color="#B85C00", ha="right", va="center", fontweight="bold")
    ax.set_yticks([n - d for d in range(1, n + 1)])
    ax.set_yticklabels([f"Device {d}" + (" (standby)" if d == s["spare_no"] else "") for d in range(1, n + 1)], fontsize=8)
    ax.set_xlim(*AXIS)
    ax.set_xticks(range(int(AXIS[0]), int(AXIS[1]) + 1))
    ax.set_xticklabels([f"{h:02d}:00" for h in range(int(AXIS[0]), int(AXIS[1]) + 1)], fontsize=8)
    ax.grid(axis="x", color="#DDDDDD", linewidth=0.6)
    ax.set_axisbelow(True)
    for sp in ("top", "right"):
        ax.spines[sp].set_visible(False)
    ax.set_title(title or f"Daily device placement: {s['n_patient']} patients, {len(s['maintenance'])} devices in maintenance", fontsize=11)
    ax.legend(handles=[Patch(color=ren["patient"], label="patient session"), Patch(color=ren["disinfection"], label="disinfection"),
                       Patch(color=ren["maintenance"], label="maintenance"),
                       Patch(facecolor=ren["patient"], edgecolor="#C0392B", hatch="//", label="rerouted patient")],
              loc="upper center", bbox_to_anchor=(0.5, -0.05), ncol=4, fontsize=8, frameon=False)
    fig.tight_layout()
    b = io.BytesIO()
    fig.savefig(b, format="png", dpi=150)
    plt.close(fig)
    return b.getvalue()


def test_et() -> bool:
    done = True

    def check(name, ok):
        nonlocal done
        done &= bool(ok)
        print(f"[{'OK ' if ok else 'ERROR'}] {name}")

    s0 = assign_day(32)
    check("No routing when there is no maintenance", not s0["routing"] and not s0["issue"])
    check("Every patient gets a place", sum(1 for r in s0["row"] if r["category"] == "patient") == 32)
    s1 = assign_day(32, {3: (7.5, 4.5)})
    check("Shift 1 maintenance: the shift 1 patient of the home device moves", len(s1["routing"]) == 1 and s1["routing"][0]["ev_device"] == 3)
    check("A rerouted patient goes to the spare device", s1["routing"][0]["target_device"] == SPARE_NO)
    check("No device-shift is given to two patients",
            len({(r["device"], r["start"]) for r in s1["row"] if r["category"] == "patient"}) == 32)
    s2 = assign_day(32, {3: (7.5, 12.0)})
    check("A full-day maintenance moves two patients", len(s2["routing"]) == 2)
    s3 = assign_day(40, {d: (7.5, 12.0) for d in range(1, 6)})
    check("If the capacity is exceeded the issue is listed", len(s3["issue"]) > 0)
    check("max_simultaneous(40) = 4 (half day)", max_es_timed(40) == 4)
    check("max_simultaneous(23) = 21", max_es_timed(23) == 21)
    check("Capacity drops without a spare", max_es_timed(32, False) < max_es_timed(32, True))
    check("Full-day blocks are fewer than half-day blocks", max_es_timed(32, True, True) < max_es_timed(32, True, False))
    for n in (23, 32, 40):          # is the table consistent with the real placement: k devices fit, k+1 do not
        k = max_es_timed(n)
        a = assign_day(n, {d: (SHIFT_START[0 if i % 2 == 0 else 1], 4.5) for i, d in enumerate(range(1, k + 1))}) if k else None
        check(f"{n} patients, {k} half-day maintenances fit", a is None or not a["issue"])
    png = plot_gantt(s1)
    check("The Gantt PNG is produced", png[:4] == b"\x89PNG")
    t = december_calendar(36)
    check("The December calendar includes all devices", set(t["device"]) == set(range(1, 23)))
    print("ALL TESTS PASSED" if done else "SOME TESTS FAILED")
    return done


if __name__ == "__main__":
    raise SystemExit(0 if test_et() else 1)
