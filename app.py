# -*- coding: utf-8 -*-
"""Hemodialysis device maintenance planner: Streamlit interface.

Run:
    pip install -r requirements.txt
    streamlit run app.py

All calculations live in maintenance_planner.py and the modules next to it; this file only builds the screen.
Layout: the left sidebar has two page groups with the inputs of the open page between them, results (cards, charts,
tables) are on the right. The first group runs the screens on the real device list of the Gülhane hospital
(gulhane_data.py builds that fleet; past maintenance records and failures are synthetic), the second group on the
70-device example fleet.
"""
import re
import time
from datetime import date as Date
from datetime import timedelta
from io import BytesIO

import numpy as np
import pandas as pd
import streamlit as st

try:
    import plotly.graph_objects as go
except ImportError:      # the page then falls back to a plain picture
    go = None

import failure_sim as failure
import maintenance_planner as bp
import gulhane_data as gz
import patient_routing as hy
import parts_model as pm
import simulation as sim
import tracking as tk
import date_hours as ts

st.set_page_config(page_title="Hemodialysis Maintenance Planner", page_icon="🛠", layout="wide")

st.markdown("""
<style>
.block-container {padding-top: 2.2rem; padding-bottom: 2rem; max-width: 1500px;}
div[data-testid="stMetric"] {background: #F4F7FB; border: 1px solid #DCE4EF; border-radius: 10px; padding: 14px 18px;}
div[data-testid="stMetricLabel"] p {font-size: 0.82rem; color: #51607A;}
div[data-testid="stMetricValue"] {font-size: 1.35rem; color: #123F78;}
div[data-testid="stMetricValue"] > div {white-space: normal !important; overflow: visible !important;
    text-overflow: clip !important; line-height: 1.2;}
section[data-testid="stSidebar"] {background: #F8FAFC;}
h1 {font-size: 2rem !important; color: #123F78;}
h3 {color: #123F78;}
.kpi {background: #F4F7FB; border: 1px solid #DCE4EF; border-radius: 10px; padding: 10px 14px; min-height: 92px;}
.kpi .l {font-size: 0.80rem; color: #51607A; line-height: 1.25;}
.kpi .v {font-size: 1.45rem; color: #123F78; font-weight: 600; line-height: 1.3;}
.kpi .s {font-size: 0.74rem; color: #51607A;}
</style>
""", unsafe_allow_html=True)

EXCEL_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TIER_COLORS = ["#2E9E6B", "#2F6FD0", "#F08C00", "#7B2CBF"]      # A green, B blue, C orange, D purple
TIER_COLOR = dict(zip("ABCD", TIER_COLORS))
TIER_SYMBOL = {"A": "circle", "B": "circle", "C": "circle", "D": "circle"}   # tiers differ by colour and size
TR_CHARS = re.compile("[ığüşöçİĞÜŞÖÇ]")


@st.cache_resource
def load_example():
    return bp.Data()


@st.cache_resource
def load_gulhane():
    return gz.fx_rate(load_example())


def get_data(case):
    return load_gulhane() if case else load_example()


# ------------------------------------------------------------------ English labels for stored Turkish values
CENTERS = {"M1": "Large state hospital (example)", "M2": "Private dialysis center", "M3": "Rural state hospital",
           "G1": "Gülhane Training Hospital"}
SCENARIOS = {"S0": "S0 (Base case: each center's own usage)", "S1": "S1 (Low usage)",
             "S2": "S2 (Medium usage, about 2 shifts)", "S3": "S3 (High usage, about 3 shifts)",
             "S4": "S4 (Seasonal peak: higher usage from June to August)"}
STATUS = {"Overdue": "Overdue", "This week": "This week", "Upcoming": "Upcoming", "Planned": "Planned",
          "Today": "Today", "Approaching": "Approaching"}
FIRST = {"calendar": "calendar", "hours": "hours", "both at once": "both at once"}
TRIGGER = {"D counter": "D counter", "age": "age", "hours": "hours"}
DECISION = {"Replacement recommended": "Replacement recommended", "Keep maintaining": "Keep maintaining",
            "Below age limit": "Below age limit"}
CONFIDENCE = {"high": "high", "medium": "medium", "low": "low"}
TASKS = {
    "Tier A routine work (assumed, no published task list)": "Tier A routine work (assumed, no published task list)",
    "Tier B routine work (assumed, no published task list)": "Tier B routine work (assumed, no published task list)",
    "Tier C routine work (assumed, no published task list)": "Tier C routine work (assumed, no published task list)",
    "Six-monthly preventive maintenance: filter and O-ring [mechanical]": "Six-monthly preventive maintenance: filter and O-ring [mechanical]",
    "Filter and O-ring replacement [mechanical]": "Filter and O-ring replacement [mechanical]",
    "Safety check and preventive maintenance [electrical, calibration, mechanical]":
        "Safety check and preventive maintenance [electrical, calibration, mechanical]",
    "Technical safety check and maintenance measures [electrical, calibration, mechanical]":
        "Technical safety check and maintenance measures [electrical, calibration, mechanical]",
    "Technical safety check and preventive maintenance [electrical, calibration, mechanical]":
        "Technical safety check and preventive maintenance [electrical, calibration, mechanical]",
    "Technical safety check and preventive maintenance, 24-month interval [electrical, calibration, mechanical]":
        "Technical safety check and preventive maintenance, 24-month interval [electrical, calibration, mechanical]",
    "Electrical safety [electrical]": "Electrical safety [electrical]",
    "Electrical safety measurement [electrical]": "Electrical safety measurement [electrical]",
    "Calibration [calibration]": "Calibration [calibration]",
    "Calibration check [calibration]": "Calibration check [calibration]",
    "Motor brush replacement [electrical/mechanical]": "Motor brush replacement [electrical/mechanical]",
    "Pump rebuild [mechanical/hydraulic]": "Pump rebuild [mechanical/hydraulic]",
    "Annual maintenance [mechanical, calibration, electrical]": "Annual maintenance [mechanical, calibration, electrical]",
    "Annual maintenance: worn part replacement [mechanical]": "Annual maintenance: worn part replacement [mechanical]",
    "Quarterly check: filter and O-ring [mechanical]": "Quarterly check: filter and O-ring [mechanical]",
}
CYCLE = {
    "Post-session surface wiping and disinfection (R1)": "Post-session surface wiping and disinfection (R1)",
    "Monthly periodic maintenance (R2)": "Monthly periodic maintenance (R2)",
    "Calibration": "Calibration", "Periodic inspection form": "Periodic inspection form",
    "Annual in-house maintenance": "Annual in-house maintenance",
    "Technical tier A": "Technical tier A", "Technical tier B": "Technical tier B",
    "Technical tier C": "Technical tier C", "Technical tier D: safety check": "Technical tier D: safety check",
}
CYCLE_VALUES = {"routine (operator)": "routine (operator)", "routine": "routine", "hospital": "hospital",
                "manufacturer": "manufacturer", "manufacturer": "manufacturer", "every session": "every session",
                "monthly": "monthly", "yearly": "yearly", "3 months": "3 months", "6 months": "6 months", "12 months": "12 months",
                "24 months": "24 months", "every month": "every month", "calendar": "calendar", "operator": "operator",
                "contractor / hospital": "contractor / hospital", "calibration team": "calibration team",
                "biomedical unit": "biomedical unit", "hospital technician": "hospital technician",
                "technician": "technician", "authorized technician": "authorized technician",
                "February": "February", "April": "April", "December": "December"}
MONTHS = {"January": "Jan", "February": "Feb", "March": "Mar", "April": "Apr", "May": "May", "June": "Jun",
          "July": "Jul", "August": "Aug", "September": "Sep", "October": "Oct", "November": "Nov", "December": "Dec"}
BANDS = ["< 10 €", "10 - 99.99 €", "100 - 499.99 €", "500 € and above"]
OPTION_TEXT = {
    "Standard program (quarterly / 1000 hours)": "Standard program (quarterly / 1000 hours)",
    "Semi-annual program (manufactured 2003 or later)": "Semi-annual program (manufactured 2003 or later)",
    "Software older than 9.1E": "Software older than 9.1E",
    "Software 9.1E or newer": "Software 9.1E or newer",
    "Manufactured before the threshold serial number (233163 / 309020 / 504168, depending on sub-model)":
        "Manufactured before the threshold serial number (233163 / 309020 / 504168, depending on sub-model)",
    "Manufactured after the threshold serial number": "Manufactured after the threshold serial number",
}


def en_opt(x):
    return OPTION_TEXT.get(x, x)


def en_cond(text):
    return "; ".join(OPTION_TEXT.get(p, p) for p in str(text or "").split("; "))


def en_task_list(text):
    return [TASKS.get(p.strip(), p.strip()) for p in str(text).split("; ") if p.strip()]


def task_summary(text, n=3):
    items = [i.partition(" [")[0] for i in en_task_list(text)]
    return f"{len(items)} tasks: " + "; ".join(items[:n]) + (" ..." if len(items) > n else "")


def en_msg(err):
    """Stored error messages are Turkish, so the screen shows a fixed English line instead."""
    s = str(err)
    return s if not TR_CHARS.search(s) else "The entered values are not valid. Please check the dates and counters."


def n0(x):
    return f"{x:,.0f}"


def dstr(d):
    return d.strftime("%d %b %Y") if d is not None and not pd.isna(d) else "-"


def center_label(code):
    return CENTERS.get(code, code)


def excel_bytes(sheets):
    buf = BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for name, df in sheets.items():
            df.to_excel(w, sheet_name=name[:31], index=False)
    return buf.getvalue()


def style_status(df, col):
    colors = {"Overdue": "background-color:#FEE2E2;color:#B91C1C", "Today": "background-color:#FED7AA;color:#C2410C",
              "This week": "background-color:#FED7AA;color:#C2410C", "Approaching": "background-color:#FEF3C7;color:#92400E",
              "Upcoming": "background-color:#FEF3C7;color:#92400E", "Planned": "background-color:#DCFCE7;color:#166534"}
    stl = df.style
    return (stl.map if hasattr(stl, "map") else stl.applymap)(lambda v: colors.get(v, ""), subset=[col])


def show(df, **kw):
    st.dataframe(df, hide_index=True, use_container_width=True, **kw)


def page_header(title, subtitle, case=False):
    st.title(title)
    st.caption(subtitle)
    if case:
        st.info("Real devices and usage hours from the hospital. Past maintenance records, hour counters and failures are "
                "synthetic, and the next two years are simulated.")



# ------------------------------------------------------------------ sidebar: two page groups, device inputs in the middle
NAV_GZ = ["Device lookup", "Simulation", "Maintenance tracking", "Patient routing"]
NAV_EX = ["Device lookup", "Simulation", "Maintenance tracking", "Due-date calculator"]

st.session_state.setdefault("nav_gz", NAV_GZ[0])
st.session_state.setdefault("nav_ex", None)


def _pick(group):
    """Only one page is selected across the two groups: choosing in one group clears the other."""
    st.session_state["nav_ex" if group == "gz" else "nav_gz"] = None


st.sidebar.markdown("### Hemodialysis Maintenance Planner")
st.sidebar.caption("Gülhane Training and Research Hospital (GEAH) · 22 real devices")
sel_gz = st.sidebar.radio("Gülhane pages", NAV_GZ, index=None, key="nav_gz", on_change=_pick, args=("gz",),
                          label_visibility="collapsed")
INPUTS = st.sidebar.container()          # the inputs of the open page sit between the two menus
st.sidebar.markdown("---")
st.sidebar.markdown("### Maintenance Planner")
st.sidebar.caption("Example fleet · 70 devices")
sel_ex = st.sidebar.radio("Example fleet pages", NAV_EX, index=None, key="nav_ex", on_change=_pick, args=("ex",),
                          label_visibility="collapsed")

CASE = sel_gz is not None or sel_ex is None
PAGE = sel_gz if sel_gz is not None else (sel_ex or NAV_GZ[0])


# ------------------------------------------------------------------ shared pieces
def kpi(col, label, value, sub=""):
    """Metric card whose label wraps onto a second line instead of being cut off."""
    col.markdown(f'<div class="kpi"><div class="l">{label}</div><div class="v">{value}</div>'
                 f'<div class="s">{sub}</div></div>', unsafe_allow_html=True)


def scroll_box(height):
    """A box of fixed height: long content scrolls inside it, the page itself does not move."""
    try:
        return st.container(height=height)
    except TypeError:
        return st.container()


FRAGMENT = getattr(st, "fragment", None) or getattr(st, "experimental_fragment", None) or (lambda f: f)
# A fragment reruns alone when its slider or buttons are used, so the rest of the page does not flash.


def month_end(m):
    return pd.Timestamp(m + "-01") + pd.offsets.MonthEnd(0)


def label_events(ev, ref):
    """Records keep the tier letter only (A, B ...); the plan is numbered per device and tier (A1, A2, B1 ...)."""
    ev = ev.sort_values(["date", "code"]).copy()
    ev["label"] = ev["tier"]
    plan = ev["date"] > pd.Timestamp(ref)
    n = ev[plan].groupby(["code", "tier"]).cumcount() + 1
    ev.loc[plan, "label"] = ev.loc[plan, "tier"] + n.astype(str)
    return ev


def get_tracker(case):
    key = "tracker_gz" if case else "tracker_ex"
    if key not in st.session_state:
        st.session_state[key] = tk.Tracker(get_data(case))
    return st.session_state[key]


@st.cache_data(show_spinner="Running the simulation...")
def run_sim(case, name):
    return sim.simule_et(get_data(case), name)


@st.cache_data(show_spinner="Running the failure simulation...")
def run_failures(case, b, e, sd, t, parts, fx):
    v = get_data(case)
    par = dict(listing=pm.part_list(), fx_rate=fx) if parts else None
    return failure.simulate(v, b, e, sd, t, part=par), failure.monte_carlo(v, b, e, sd, t, n=200, part=par)


def plan_durations(v, ev):
    o = ev.copy()
    prof = o["code"].map(lambda k: v.variant_df.loc[v.device.loc[k, "variant_id"], "profile"])
    o["duration_hours"] = [v.tiers[p][k]["duration"] for p, k in zip(prof, o["tier"])]
    return o


def play_controls(prefix):
    """Play and Stop side by side. Stop is a plain button: pressing it interrupts the running animation."""
    c1, c2, c3 = st.columns([1, 1, 5])
    play = c1.button("▶ Play", key=f"{prefix}_play", type="primary", use_container_width=True)
    c2.button("■ Stop", key=f"{prefix}_stop", use_container_width=True)
    return play, c3


def month_slider(slot, key, months, label="Date"):
    """Month slider; the value can be set from the animation loop before the slider is drawn."""
    if st.session_state.get(key) not in months:
        st.session_state[key] = months[-1]
    with slot:
        return st.select_slider(label, options=months, key=key)


def form_completed(v, tp, key, code=None):
    """Mark maintenance completed. The entry changes the device's next due date."""
    if code is None:
        code = st.selectbox("Device", list(tp.status), key=f"{key}_done_dev")
    with st.form(f"{key}_done"):
        row = tp.listing(window=30).set_index("code").loc[code]
        tiers = list(v.tiers[tp.status[code].kind])
        c1, c2 = st.columns(2)
        tier = c1.selectbox("Tier performed", tiers, index=tiers.index(row["tier"]), key=f"{key}_done_tier")
        when = c2.date_input("Date performed", value=max(v.reference, tp.status[code].now),
                             min_value=tp.status[code].now, key=f"{key}_done_date")
        counter = st.number_input("Hour counter (0 = calculated)", min_value=0.0, value=0.0, step=100.0,
                                  key=f"{key}_done_cnt")
        st.caption(f'Planned: tier {row["tier"]} on {dstr(pd.to_datetime(row["date"]))} ({int(row["remaining_day"])} days)')
        go_ = st.form_submit_button("Mark as completed", type="primary")
    if go_:
        try:
            r = tp.complete(code, tier, when, hour_counter=(counter or None))
            st.success(f'{code}: tier {r["tier"]} recorded on {dstr(r["date"])} '
                       f'(planned {dstr(r["planned_date"])}, difference {r["delay_day"]:+d} days). '
                       f'Next: tier {r["new_tier"]} on {dstr(r["new_date"])}.')
        except Exception as err:
            st.error(en_msg(err))


def form_failure(v, tp, key, code=None, case=False):
    """Report a failure: repair cost from the spare-part list and the link to the next planned tier."""
    plist = pm.part_list()
    if code is None:
        code = st.selectbox("Failed device", list(tp.status), key=f"{key}_fail_dev")
    with st.form(f"{key}_fail"):
        options = ["Part unknown (use price band)"] + [f"{r.code}: {r.name} ({r.price_eur:.2f} €)" for r in plist.itertuples()]
        part = st.selectbox("Replaced part", options, key=f"{key}_fail_part")
        c1, c2 = st.columns(2)
        band = c1.selectbox("Price band (if part unknown)", list(range(4)), format_func=lambda b: BANDS[b],
                            key=f"{key}_fail_band")
        fx = c2.number_input("Exchange rate (TL/EUR)", min_value=1.0, value=float(pm.FX_RATE), step=0.5, key=f"{key}_fail_fx")
        when = st.date_input("Failure date", value=max(v.reference, tp.status[code].now),
                             min_value=tp.status[code].now, key=f"{key}_fail_date")
        go_ = st.form_submit_button("Record failure", type="primary")
    if go_:
        try:
            k = tp.report_failure(code, when, part_code=None if part == options[0] else part.split(":")[0], fx_rate=fx, band=band)
            m1, m2, m3 = st.columns(3)
            m1.metric("Repair cost (TL)", n0(k["cost_tl"]))
            m2.metric("Man-hours / downtime (h)", f'{k["labor_hours"]:.1f} / {k["downtime_hours"]:.0f}')
            m3.metric("Next planned tier", f'{k["next_due_tier"]} in {k["next_due_remaining_day"]} days')
            if case:
                st.info("The failure is also available on the Patient routing page.")
        except Exception as err:
            st.error(en_msg(err))


def recorded_tables(tp, code=None):
    """Entries made in this session (same list on the lookup page and on the tracking page)."""
    if tp.completed:
        C = pd.DataFrame(tp.completed)
        if code:
            C = C[C["code"] == code]
        if len(C):
            st.markdown("##### Completed in this session")
            for c in ("date", "planned_date", "new_date"):
                C[c] = pd.to_datetime(C[c]).apply(dstr)
            show(C.rename(columns={"code": "Device", "tier": "Tier performed", "date": "Date performed",
                                   "planned_tier": "Planned tier", "planned_date": "Planned date",
                                   "delay_day": "Difference (days)", "new_tier": "Next tier", "new_date": "Next date"}))
    if tp.failures:
        F = pd.DataFrame(tp.failures)
        if code:
            F = F[F["code"] == code]
        if len(F):
            st.markdown("##### Failures recorded in this session")
            keep = ["date", "code", "cost_tl", "labor_hours", "downtime_hours", "next_due_tier", "next_due_date"]
            F = F[[c for c in keep if c in F]].copy()
            for c in ("date", "next_due_date"):
                if c in F:
                    F[c] = pd.to_datetime(F[c]).apply(dstr)
            show(F.rename(columns={"date": "Date", "code": "Device", "cost_tl": "Cost (TL)", "labor_hours": "Man-hours",
                                   "downtime_hours": "Downtime (h)", "next_due_tier": "Next tier", "next_due_date": "Next date"}))


# ------------------------------------------------------------------ work order text for the operator
STEPS = {
    "filter and o-ring": ["Switch the machine off and disconnect it from the water supply",
                          "Replace the filter and the O-rings in the hydraulic circuit",
                          "Run a leak test and check the pressure readings"],
    "calibration": ["Compare the conductivity, temperature and pressure sensors with the reference values",
                    "Adjust any value outside the tolerance and write down the readings"],
    "electrical safety": ["Measure the leakage current and the protective-earth resistance",
                          "Write the measured values on the maintenance form"],
    "motor brush": ["Open the pump motor cover and replace the brushes",
                    "Run the motor and listen for noise or sparking"],
    "pump rebuild": ["Take the pump apart and replace worn seals and bearings",
                     "Run the pump test and check the flow"],
    "safety check": ["Do the safety check: electrical safety, calibration and function test",
                     "Sign the safety check record"],
    "annual maintenance": ["Replace the yearly wear parts and inspect the hydraulic and electronic parts",
                           "Run the self-test and record the result"],
    "routine work": ["Do the routine checks of this tier and record the findings"],
}


def task_steps(title):
    t = title.lower()
    for key, steps in STEPS.items():
        if key in t:
            return steps
    return []


def work_order(code, model, tier_name, tier, due, days_left):
    st.markdown(f"##### Work order: tier {tier_name} on {dstr(due)}")
    c = st.columns(4)
    kpi(c[0], "Device", code, model)
    kpi(c[1], "Due", dstr(due), f"{days_left} days left" if days_left >= 0 else f"{-days_left} days overdue")
    kpi(c[2], "Time needed", f'{tier["duration"]:g} h', "device out of service")
    kpi(c[3], "People", f'{tier["mech"] + tier["elec"]:g} man-hours',
        f'{tier["mech"]:g} mechanical + {tier["elec"]:g} electronic')
    items = en_task_list(tier["task"])
    st.markdown(f"**Checklist** ({len(items)} tasks, scroll inside the box)")
    with scroll_box(230):
        for i, item in enumerate(items):
            title, _, who = item.partition(" [")
            who = who.rstrip("]")
            st.checkbox(f"{title}" + (f"  ({who})" if who else ""), key=f"wo_{code}_{tier_name}_{i}")
    st.caption("A higher tier includes the tasks of the lower tiers. The manufacturer's service manual is the binding source. "
               "When the work is finished, record it with Mark maintenance completed below.")


def tier_table(v, code, s):
    """A to D schedule of one device: intervals, next dates, effort and cost, then the work of each tier (full text)."""
    profile = v.variant_df.loc[v.device.loc[code, "variant_id"], "profile"]
    tiers = v.tiers[profile]
    by_tier = {a_["tier"]: a_ for a_ in s["whole"]}
    rows = []
    for k, t in tiers.items():
        per_year = 365.0 / t["calendar"]
        row = {"Tier": k, "Calendar interval": f'{t["calendar"]} days',
               "How often": f"{per_year:.1f} per year" if per_year >= 1 else f"every {t['calendar'] / 365:.0f} years"}
        if t["hours"]:
            row["Hour interval"] = f'{n0(t["hours"])} h'
        row.update({"Next due": dstr(by_tier[k]["date"]),
                    "Limit reached first": FIRST.get(by_tier[k]["first"], by_tier[k]["first"]),
                    "Mech. man-hours": t["mech"], "Elec. man-hours": t["elec"], "Duration (h)": t["duration"],
                    "Cost (TL)": n0(t["cost"]),
                    "Main work": "; ".join(i.partition(" [")[0] for i in en_task_list(t["task"]))})
        rows.append(row)
    return pd.DataFrame(rows).fillna("none").set_index("Tier")


def show_tier_table(v, code, s):
    st.markdown(f'##### Maintenance schedule of {s["model_name"]} ({code})')
    st.table(tier_table(v, code, s))
    st.caption("A higher tier also does the work of the lower tiers and restarts their counters. "
               "That is why the biggest check (D) comes rarely: for example every 2 years, while A comes every 3 months.")


# ------------------------------------------------------------------ Device lookup
def page_lookup(case=False):
    v = get_data(case)
    page_header("Device Lookup",
                f"Pick one of the {len(v.device)} devices: next maintenance, the A to D schedule, two years of records and two years of plan",
                case)
    with INPUTS:
        st.markdown("**Device**")
        if case:
            center, scenario = gz.CENTER, "S0"
        else:
            center = st.selectbox("Center", list(v.center.index), format_func=center_label)
        devices = bp.center_devices(v, center)
        labels = {c["code"]: f'{c["code"]}: {c["model_name"]}' for c in devices}
        code = st.selectbox("Device", list(labels), format_func=lambda k: labels[k])
        typed = st.text_input("Or type a device code")
        qdate = st.date_input("Query date", value=v.reference, min_value=v.reference)
        if not case:
            scenario = st.selectbox("Usage scenario", list(v.scenarios), format_func=lambda k: SCENARIOS.get(k, k))
    if typed.strip():
        code = typed.strip().upper()
    try:
        s = bp.lookup(v, code, qdate, scenario)
    except (KeyError, ValueError):
        st.error("Device code not found. Choose a device from the list.")
        return
    nxt = s["next_due"]
    st.subheader(f'{s["model_name"]}  ·  {code}')
    note = "  ·  standby device" if "standby" in str(s.get("data_note") or "") else ""
    st.caption(f'{center_label(s["center"])}  ·  patients per device r = {s["r"]:g}{note}')
    c = st.columns(4)
    kpi(c[0], "Next tier", nxt["tier"])
    kpi(c[1], "Due date", dstr(nxt["date"]), f'{(nxt["date"] - qdate).days} days')
    kpi(c[2], "Limit reached first", FIRST.get(nxt["first"], nxt["first"]).capitalize())
    kpi(c[3], "Hour counter", n0(s["hours"]), f'age {s["age"]:.1f} years')

    profile = v.variant_df.loc[v.device.loc[code, "variant_id"], "profile"]
    tiers = v.tiers[profile]
    if nxt.get("combined"):
        st.info(f'Combined maintenance: tier {nxt["merged"]} is due on {dstr(nxt["date"])} and tier {nxt["tier"]} on '
                f'{dstr(nxt["own_date"])}, within {bp.merge_day(v)} days. Tier {nxt["tier"]} also covers '
                f'tier {nxt["merged"]}, so it is done once, on {dstr(nxt["date"])}.')
    st.write("")
    work_order(code, s["model_name"], nxt["tier"], tiers[nxt["tier"]], nxt["date"], (nxt["date"] - qdate).days)

    ev_all = run_sim(case, scenario)["events"]
    ev_d = label_events(ev_all[ev_all["code"] == code], v.reference)

    by_tier = {a_["tier"]: a_ for a_ in s["whole"]}
    show_tier_table(v, code, s)

    ev_d["Period"] = ev_d["period"].map(lambda x: "Record" if str(x).startswith("Past") else "Plan")
    ev_d["Date"] = ev_d["date"].apply(dstr)
    ev_d = ev_d.rename(columns={"label": "Label", "tier": "Tier", "mech_hours": "Mech. man-hours",
                                "elec_hours": "Elec. man-hours", "cost_tl": "Cost (TL)"})
    left, right = st.columns(2)
    for col, label, per in ((left, "Records (past 2 years, 2025-2026)", "Record"),
                            (right, "Plan (next 2 years, 2027-2028)", "Plan")):
        d = ev_d[ev_d["Period"] == per]
        with col:
            st.markdown(f"##### {label}")
            k1, k2, k3 = st.columns(3)
            k1.metric("Events", len(d))
            k2.metric("Man-hours", n0((d["Mech. man-hours"] + d["Elec. man-hours"]).sum()))
            k3.metric("Cost (TL)", n0(d["Cost (TL)"].sum()))
            show(d[["Date", "Label", "Tier", "Mech. man-hours", "Elec. man-hours", "Cost (TL)"]], height=260)

    tp = get_tracker(case)
    st.markdown("##### Record an entry for this device")
    b1, b2 = st.columns(2)
    with b1:
        with st.expander("Mark maintenance completed"):
            form_completed(v, tp, "lk", code=code if code in tp.status else None)
    with b2:
        with st.expander("Report a failure"):
            form_failure(v, tp, "lk", code=code if code in tp.status else None, case=case)
    recorded_tables(tp, code)

    hist = ev_d[["Date", "Period", "Label", "Tier", "Mech. man-hours", "Elec. man-hours", "Cost (TL)"]]
    st.download_button("Download maintenance history as Excel", excel_bytes({"History": hist}),
                       f"maintenance_history_{code}.xlsx", EXCEL_MIME)

    yen = s["replacement"]
    if yen:
        trig = ", ".join(TRIGGER.get(t.strip(), t.strip()) for t in str(yen["trigger"]).split(","))
        st.markdown("##### Replacement check")
        c = st.columns(4)
        kpi(c[0], "Triggered by", trig)
        kpi(c[1], "Keep maintaining, TL/year (E)", n0(yen["E"]))
        kpi(c[2], "Replace, TL/year (Y)", n0(yen["Y"]))
        kpi(c[3], "Decision", DECISION.get(yen["decision"], yen["decision"]))
        if "D" in by_tier:
            st.caption(f'The next D maintenance of this device is on {dstr(by_tier["D"]["date"])}. '
                       f'The replacement decision is taken at that date: {yen["d_counter"]:.0f} D maintenances are done so far, '
                       f'the limit is {v.par["d_counter_limit"]:.0f}.')



# ------------------------------------------------------------------ Due-date calculator (example fleet)
def page_calculator(case=False):
    v = get_data(case)
    page_header("Due-date Calculator", "Enter a device's hour counter and last maintenance to find which tier is due", case)
    names = {m["code"]: m["name"] for m in bp.modeller(v) if not case or m["code"] in set(v.device["model"])}
    with INPUTS:
        st.markdown("**Device**")
        model = st.selectbox("Device type", list(names), index=None, placeholder="Select a type",
                             format_func=lambda k: names[k])
        opt = bp.condition_options(v, model) if model else dict(program=[], software=[], serial=[])
        program = st.selectbox("Maintenance program", opt["program"], index=None, disabled=not opt["program"],
                               key=f"p_{model}", format_func=en_opt)
        software = st.selectbox("Software version", opt["software"], index=None, disabled=not opt["software"],
                                key=f"y_{model}", format_func=en_opt)
        serial = st.selectbox("Serial number range", opt["serial"], index=None, disabled=not opt["serial"],
                              key=f"s_{model}", format_func=en_opt)
    if not model:
        st.info("Select a device type in the sidebar.")
        return
    try:
        vid = bp.resolve_variant(v, model, program, software, serial)
    except ValueError:
        st.info("Select the maintenance program, software version and serial number range for this device type.")
        return
    profile = v.variant_df.loc[vid, "profile"]
    tiers = v.tiers[profile]
    with INPUTS:
        st.markdown("**Usage**")
        ev = st.date_input("Evaluation date", value=v.reference, min_value=bp.CUM_START, max_value=bp.CUM_LAST)
        counter = st.number_input("Current hour counter", min_value=0.0, value=20000.0, step=100.0)
        daily = st.number_input("Daily use (hours/day)", min_value=0.5, max_value=24.0,
                                value=round(float(v.center["patient_device_ratio"].iloc[0]) * 780 / 365, 1) if case else 8.5, step=0.5)
        last = st.date_input("Last maintenance date", value=ev - timedelta(days=120), min_value=bp.CUM_START, max_value=ev)
        last_h = st.number_input("Hour counter at last maintenance", min_value=0.0,
                                 value=max(0.0, counter - 120 * daily), step=100.0)
        per_tier = {}
        with st.expander("Per-tier records (optional)"):
            for k in tiers:
                tk_ = st.date_input(f"Tier {k}: last done", value=None, min_value=bp.CUM_START, max_value=ev,
                                    key=f"d_{profile}_{k}")
                hk_ = st.number_input(f"Tier {k}: hour counter", min_value=0.0, value=float(last_h), step=100.0,
                                      key=f"h_{profile}_{k}")
                if tk_ is not None:
                    per_tier[k] = (tk_, hk_)
        speed = st.select_slider("Play speed", options=["Slow", "Normal", "Fast"], value="Normal", key="calc_speed")
    delay = {"Slow": 0.4, "Normal": 0.15, "Fast": 0.04}[speed]
    try:
        records = ts.valid_records(v, profile, last, last_h, per_tier)
        res = ts.calculate(v, profile, ev, records, counter, daily)
    except ValueError as err:
        st.error(en_msg(err))
        return
    cur, nxt = res["valid"], res["next_due"]
    st.subheader(names[model])
    cond = en_cond(bp.condition_text(v, vid))
    if cond:
        st.caption(cond)
    c = st.columns(4)
    kpi(c[0], "Tier due on this date", cur["tier"] if cur else "None")
    kpi(c[1], "Next tier", nxt["tier"], f'{(nxt["date"] - ev).days} days')
    kpi(c[2], "Next maintenance date", dstr(nxt["date"]))
    kpi(c[3], "Limit reached first", FIRST.get(nxt["first"], nxt["first"]).capitalize())

    events = ts.forward_sar(v, res, 24)
    days, series = ts.utilization_series(res, events)
    chart = pd.DataFrame({f"Tier {k}": [None if pd.isna(x) else float(x) * 100 for x in y] for k, y in series.items()},
                         index=pd.to_datetime(list(days)))
    month_keys = sorted({d.strftime("%Y-%m") for d in chart.index})

    st.markdown("##### Threshold fill over time (100 % = maintenance due)")
    st.caption("Each line is the share of a tier's limit that is used up (calendar or hours, whichever is further along). "
               "When a line reaches 100 % that tier is due, and the line drops back after the maintenance. "
               "Press Play to watch the fill grow, or move the slider to a date.")
    play, _ = play_controls("calc")
    slot = st.empty()
    place = st.empty()
    ev_df = pd.DataFrame(events) if events else pd.DataFrame()

    def draw(cut):
        shown = chart.copy()
        shown[shown.index > cut] = None
        with place.container():
            st.line_chart(shown, height=320)
            done = ev_df[pd.to_datetime(ev_df["date"]) <= cut] if len(ev_df) else ev_df
            k1, k2, k3 = st.columns(3)
            kpi(k1, "Date shown", cut.strftime("%d %b %Y"))
            kpi(k2, "Maintenance done so far", str(len(done)))
            kpi(k3, "Cost so far (TL)", n0(done["cost"].sum()) if len(done) else "0")

    table = pd.DataFrame([{
        "Tier": r["tier"], "Calendar limit (days)": r["calendar_threshold_day"], "Days elapsed": r["elapsed_day"],
        "Hour limit": "none" if r["hours_threshold"] is None else int(r["hours_threshold"]), "Hours elapsed": r["elapsed_hours"],
        "Hours left": "-" if r["remaining_hours"] is None else r["remaining_hours"], "Calendar date": dstr(r["calendar_date"]),
        "Hour date": "-" if r["hours_date"] is None else dstr(r["hours_date"]), "Due date": dstr(r["valid_date"]),
        "First reached": FIRST.get(r["first"], r["first"]), "Days left": r["remaining_day"],
        "Status": STATUS.get(r["status"], r["status"]), "Mech. man-hours": r["mech"], "Elec. man-hours": r["elec"],
        "Duration (h)": r["duration"], "Cost (TL)": r["cost"],
        "Tasks": task_summary(tiers[r["tier"]]["task"])} for r in res["rows"]])
    st.markdown("##### Tier status")
    st.dataframe(style_status(table, "Status"), hide_index=True, use_container_width=True)

    st.markdown("##### Maintenance schedule for the next 24 months")
    if events:
        ot = pd.DataFrame(events)
        out = pd.DataFrame({"Date": ot["date"].apply(dstr), "Tier": ot["tier"], "Hour counter": ot["hour_counter"],
                            "First reached": ot["first"].map(lambda x: FIRST.get(x, x)), "Mech. man-hours": ot["mech"],
                            "Elec. man-hours": ot["elec"], "Duration (h)": ot["duration"], "Cost (TL)": ot["cost"]})
        m1, m2, m3 = st.columns(3)
        kpi(m1, "Maintenance events", str(len(ot)))
        kpi(m2, "Total man-hours", n0((ot["mech"] + ot["elec"]).sum()))
        kpi(m3, "Total cost (TL)", n0(ot["cost"].sum()))
        show(out)
        st.download_button("Download as Excel", excel_bytes({"Tier status": table, "24-month schedule": out}),
                           "maintenance_result.xlsx", EXCEL_MIME)
    else:
        st.info("No maintenance falls within the next 24 months.")

    run_player("calc", play, slot, draw, delay, month_keys, cut_of=lambda m: min(month_end(m), chart.index.max()))



# ------------------------------------------------------------------ Maintenance tracking (one page)
def block_replacement(v):
    p = v.par
    st.markdown(
        f"**What this table shows.** A device is checked for replacement when one of these is true: it has had the D "
        f"maintenance {p['d_counter_limit']:.0f} times or more, it is {p['age_limit']:.0f} years old or older, or its hour "
        f"counter is {p['hours_limit']:,.0f} or higher. For each such device the program compares two yearly costs:")
    st.markdown("- **Keep (E):** planned maintenance + repairs + downtime of the old device, per year.\n"
                f"- **Replace (Y):** the price of a new device minus the scrap value, spread over {p['planned_year']:.0f} years, "
                "plus the maintenance of the new device.")
    st.markdown("If E is higher than Y, the decision is **Replacement recommended**; otherwise **Keep maintaining**. "
                "The costs are assumptions, not hospital data.")
    rows = [x for x in (bp.evaluate_replacement(d, v.reference, v.par) for d in v.device_states()) if x]
    y = pd.DataFrame(rows, columns=["code", "model", "kind", "age", "hours", "d_counter", "trigger", "m", "o", "z", "E", "Y", "decision"])
    f1, f2 = st.columns([1, 2])
    only = f1.checkbox("Only devices where replacement is recommended", value=False, key="rep_only")
    models = f2.multiselect("Model", sorted(y["model"].astype(str).unique()), key="rep_models")
    y["decision"] = y["decision"].map(lambda x: DECISION.get(x, x))
    y["trigger"] = y["trigger"].map(lambda s: ", ".join(TRIGGER.get(p_.strip(), p_.strip()) for p_ in str(s).split(",")))
    if only:
        y = y[y["decision"] == "Replacement recommended"]
    if models:
        y = y[y["model"].astype(str).isin(models)]
    c1, c2, c3 = st.columns(3)
    c1.metric("Devices checked", len(y))
    c2.metric("Replacement recommended", int((y["decision"] == "Replacement recommended").sum()))
    c3.metric("Average age (years)", f'{y["age"].mean():.1f}' if len(y) else "-")
    if y.empty:
        st.info("No device reaches a replacement trigger with these filters.")
        return
    show(y.drop(columns=["kind"]).rename(columns={
        "code": "Device", "model": "Model", "age": "Age (years)", "hours": "Hour counter", "d_counter": "D done (times)",
        "trigger": "Why it is checked", "m": "Planned maintenance (TL/year)", "o": "Repairs (TL/year)",
        "z": "Downtime (TL/year)", "E": "Keep (E, TL/year)", "Y": "Replace (Y, TL/year)", "decision": "Decision"}), height=300)


def short_task(v, tp, code, tier):
    items = en_task_list(v.tiers[tp.status[code].kind][tier]["task"])
    return items[0].partition(" [")[0] if items else "-"


def page_tracking(case=False):
    v = get_data(case)
    st.title("Maintenance Tracking")
    st.info("Follow-up list, completion and failure entries, and replacement analysis")
    tp = get_tracker(case)

    st.subheader("Follow-up list")
    f1, f2 = st.columns([1, 2])
    window = f1.slider("Upcoming window (days)", 7, 90, 30, key="trk_window")
    wanted = f2.multiselect("Status", ["Overdue", "This week", "Upcoming", "Planned"],
                            default=["Overdue", "This week", "Upcoming"], key="trk_status")
    L = tp.listing(window=window)
    L["status"] = L["status"].map(lambda x: STATUS.get(x, x))
    cols = st.columns(4)
    for col, name in zip(cols, ["Overdue", "This week", "Upcoming", "Planned"]):
        col.metric(name, int((L["status"] == name).sum()))
    G = L[L["status"].isin(wanted)].copy()
    st.caption(f"The table lists {len(G)} of {len(L)} devices with the selected statuses. Upcoming means due within "
               f"{window} days. Most urgent first.")
    G["Task"] = [short_task(v, tp, c, t) for c, t in zip(G["code"], G["tier"])]
    G["Time (h)"] = [v.tiers[tp.status[c].kind][t]["duration"] for c, t in zip(G["code"], G["tier"])]
    G["date"] = pd.to_datetime(G["date"]).apply(dstr)
    G["first"] = G["first"].map(lambda x: FIRST.get(x, x))
    G["center"] = G["center"].map(center_label)
    G = G.rename(columns={"code": "Device", "model": "Model", "center": "Center", "tier": "Tier", "date": "Due date",
                          "remaining_day": "Days left", "status": "Status", "first": "Limit reached first",
                          "hour_counter": "Hour counter"})
    G = G[["Status", "Device", "Model", "Tier", "Task", "Due date", "Days left", "Time (h)", "Limit reached first",
           "Hour counter"]]
    st.dataframe(style_status(G, "Status"), hide_index=True, use_container_width=True, height=320)
    st.download_button("Download list as Excel", excel_bytes({"Follow-up": G}), "maintenance_follow_up.xlsx", EXCEL_MIME)

    st.subheader("Mark maintenance completed and report failures")
    left, right = st.columns(2)
    with left:
        st.markdown("##### Mark maintenance completed")
        form_completed(v, tp, "trk")
    with right:
        st.markdown("##### Report a failure")
        form_failure(v, tp, "trk", case=case)
    recorded_tables(tp)

    st.subheader("Replacement analysis")
    block_replacement(v)



# ------------------------------------------------------------------ Simulation: shared drawing helpers
def tier_legend():
    """Static legend above the charts: one colour per tier (D is drawn larger), failures are black dots."""
    parts = [f'<span style="color:{TIER_COLOR[k]};font-size:{1.45 if k == "D" else 1.05}rem">●</span> Tier {k}' for k in "ABCD"]
    parts.append('<span style="color:#111;font-size:1.05rem">●</span> Failure (black)')
    st.markdown('<div style="font-size:0.85rem;color:#51607A">' + " &nbsp;&nbsp; ".join(parts) + "</div>",
                unsafe_allow_html=True)


def timeline_figure(ev, f, codes, start, ref, end, cut=None):
    """One timeline for the whole period: a row per device, a small marker per maintenance, x = failure.
    The past stays white, the plan area is tinted blue, and the hover text gives tier, date, man-hours and cost."""
    n = len(codes)
    msize = 7 if n > 30 else 9
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=[start] * n, y=codes, mode="markers", marker=dict(opacity=0), hoverinfo="skip",
                             showlegend=False))
    for k in "DCBA":       # the big D dots go first so that nearby small dots stay visible on top
        d = ev[ev["tier"] == k]
        if d.empty:
            continue
        info = pd.DataFrame({"d": d["date"].dt.strftime("%d %b %Y"), "k": d["tier"], "l": d["label"],
                             "h": d["hours"].round(1).astype(str), "c": d["cost_tl"].map(n0)})
        fig.add_trace(go.Scatter(
            x=d["date"], y=d["code"], mode="markers", name=f"Tier {k}", showlegend=False,
            marker=dict(size=msize + (5 if k == "D" else 0), color=TIER_COLOR[k], symbol=TIER_SYMBOL[k], opacity=0.95,
                        line=dict(width=0.8, color="#FFFFFF")),
            customdata=info.values.tolist(),
            hovertemplate="<b>%{y}</b><br>%{customdata[0]}<br>Tier %{customdata[1]} (%{customdata[2]}) · "
                          "%{customdata[3]} man-hours · %{customdata[4]} TL<extra></extra>"))
    if len(f):
        info = pd.DataFrame({"d": f["date"].dt.strftime("%d %b %Y"), "h": f["hours"].round(1).astype(str),
                             "c": f["cost_tl"].map(n0), "dw": f["downtime_hours"].round(0).astype(int).astype(str)})
        fig.add_trace(go.Scatter(
            x=f["date"], y=f["code"], mode="markers", name="Failure", showlegend=False, customdata=info.values.tolist(),
            marker=dict(symbol="circle", size=msize - 2, color="#111111", line=dict(width=0.6, color="#FFFFFF")),
            hovertemplate="<b>%{y}</b><br>%{customdata[0]}<br>Failure · %{customdata[1]} man-hours · "
                          "%{customdata[2]} TL · %{customdata[3]} h downtime<extra></extra>"))
    shapes = [
        dict(type="rect", xref="x", yref="paper", x0=ref, x1=end, y0=0, y1=1, fillcolor="rgba(90,150,230,0.10)",
             line=dict(width=0), layer="below"),
        dict(type="line", xref="x", yref="paper", x0=ref, x1=ref, y0=0, y1=1, line=dict(color="#123F78", width=1.5, dash="dash"))]
    if cut is not None and cut < end:
        shapes.append(dict(type="line", xref="x", yref="paper", x0=cut, x1=cut, y0=0, y1=1,
                           line=dict(color="#E8590C", width=2)))
    fig.update_layout(
        height=int(22 * n + 110), margin=dict(l=10, r=10, t=50, b=10), plot_bgcolor="white", shapes=shapes,
        hovermode="closest", showlegend=False,
        xaxis=dict(range=[start, end], type="date", dtick="M3", tickformat="%b<br>%Y", gridcolor="#E5E9F0", side="top"),
        yaxis=dict(categoryorder="array", categoryarray=list(reversed(codes)), gridcolor="#EEF1F6", automargin=True,
                   title=None))
    return fig


def timeline_picture(ev, f, codes, start, ref, end, cut=None):
    """Plain matplotlib version of the same picture (used only when plotly is not installed)."""
    import matplotlib
    import matplotlib.pyplot as plt
    matplotlib.use("Agg")
    n = len(codes)
    pos = {c: i for i, c in enumerate(codes)}
    fig, ax = plt.subplots(figsize=(13, max(3.5, 0.26 * n + 1.5)))
    ax.axvspan(ref, end, color="#5A96E6", alpha=0.10, lw=0)
    ax.axvline(ref, color="#123F78", ls="--", lw=1.4)
    if cut is not None and cut < end:
        ax.axvline(cut, color="#E8590C", lw=1.6)
    mk = {"A": "o", "B": "o", "C": "o", "D": "o"}
    for k in "ABCD":
        d = ev[ev["tier"] == k]
        ax.scatter(d["date"], d["code"].map(pos), s=34 if k != "D" else 70, marker=mk[k], color=TIER_COLOR[k],
                   edgecolor="white", linewidth=0.4, zorder=3)
    if len(f):
        ax.scatter(f["date"], f["code"].map(pos), marker="o", s=22, color="black", zorder=5)
    ax.set_yticks(range(n))
    ax.set_yticklabels(codes, fontsize=7)
    ax.xaxis.tick_top()
    ax.set_xlim(start, end)
    ax.set_ylim(n - 0.5, -0.5)
    ax.grid(color="#E5E9F0", lw=0.6)
    return fig


def plot_or_picture(fig_fn, pic_fn, key):
    """Plotly when it is installed, otherwise a plain picture."""
    if go is not None:
        st.plotly_chart(fig_fn(), use_container_width=True, key=key)
    else:
        pic = pic_fn()
        st.pyplot(pic)
        import matplotlib.pyplot as plt
        plt.close(pic)


def month_label(m):
    return pd.Timestamp(m + "-01").strftime("%b %Y")


# ------------------------------------------------------------------ Simulation: single machine
def single_machine_data(v, scenario, code, ev_all):
    """One device over the whole window (past records + plan) with its 'since last maintenance' counter.

    The counter is in hours when the lowest tier of the device has an hour limit, otherwise in days.
    Returns the sampled line, the maintenance markers with their explanation, and the axis settings."""
    d = next(x for x in v.device_states() if x.code == code)
    ku = v.usage(v.scenarios[scenario], d.center)
    tiers = v.tiers[d.kind]
    names = list(tiers)
    base = tiers[names[0]]
    use_hours = base["hours"] is not None
    limit = float(base["hours"] if use_hours else base["calendar"])
    unit = "h" if use_hours else "days"

    e = label_events(ev_all[ev_all["code"] == code], v.reference).reset_index(drop=True)
    e["day"] = e["date"].dt.date
    last = {}                           # tier -> (date, cumulative hours) of the last time it was covered
    line_x, line_y, marks = [], [], []
    prev = None

    def since(a, b):
        return (b - a).days, float(ku.hours(a, b))

    for i, r in e.iterrows():
        t, k = r["day"], r["tier"]
        if prev is not None:
            a = prev
            span = (t - a).days
            steps = sorted({0, span, *range(7, span, 7)})
            for s_ in steps:
                dd = a + timedelta(days=s_)
                days_, hours_ = since(a, dd)
                line_x.append(pd.Timestamp(dd))
                line_y.append(hours_ if use_hours else float(days_))
        # the marker sits at the top of the tooth, just before the counter drops to zero
        if prev is None:
            val, why, filled = 0.0, "First record in the window", True
        else:
            val = line_y[-1]
            ds, hs = since(prev, t)
            kt = tiers[k]
            known = k in last
            ds_k, hs_k = since(last[k][0], t) if known else (ds, hs)
            cal_hit = ds_k >= kt["calendar"] - 1
            hr_hit = kt["hours"] is not None and hs_k >= kt["hours"] * 0.99
            covered = [x for x in names[: names.index(k)] if x in tiers]
            cov = (f" It also covers tier {', '.join(covered)}." if covered else "")
            if bool(r.get("combined")):
                cov = ""
                why, filled = (f"Combined: tier {r['merged']} was due now and tier {k} within 7 days, so tier {k} "
                               f"is done once and covers tier {r['merged']}."), False
            elif not known:
                why, filled = (f"Tier {k} done. Its previous {k} lies before this window, so the interval "
                               f"cannot be checked."), True
            elif cal_hit and hr_hit:
                why, filled = f"Both limits of tier {k} reached: {ds_k} days and {n0(hs_k)} h.", True
            elif hr_hit:
                why, filled = f"Hour limit of tier {k} reached first: {n0(hs_k)} h of {n0(kt['hours'])} h.", True
            elif cal_hit:
                why, filled = f"Calendar limit of tier {k} reached: {ds_k} days of {kt['calendar']} days.", True
            else:
                why, filled = (f"Done before the limit of tier {k} ({ds_k} of {kt['calendar']} days): "
                               f"planned in the month the limit falls."), False
            why += cov
            if val > limit + 1e-9:
                why += f" The line is {val - limit:,.0f} {unit} above the tier {names[0]} limit, so it turns red."
        marks.append(dict(x=pd.Timestamp(t), y=val, tier=k, label=r["label"], why=why, filled=filled,
                          man=float(r["mech_hours"] + r["elec_hours"]), cost=float(r["cost_tl"]),
                          plan=bool(r["date"] > pd.Timestamp(v.reference))))
        line_x.append(pd.Timestamp(t))
        line_y.append(val)
        line_x.append(pd.Timestamp(t))                 # vertical drop to zero
        line_y.append(0.0)
        for kk in names[: names.index(k) + 1]:
            last[kk] = (t, 0.0)
        prev = t
    # after the last maintenance: the counter keeps rising to the end of the window
    end_d = Date(2028, 12, 31)
    if prev is not None and prev < end_d:
        for s_ in sorted({7 * j for j in range(1, (end_d - prev).days // 7 + 1)}):
            dd = prev + timedelta(days=s_)
            days_, hours_ = since(prev, dd)
            line_x.append(pd.Timestamp(dd))
            line_y.append(hours_ if use_hours else float(days_))
    return dict(x=line_x, y=line_y, marks=marks, limit=limit, unit=unit, use_hours=use_hours, base=names[0],
                tiers=tiers, device=d)


def split_by_limit(xs, ys, limit):
    """Cut the line at the limit: the part above it goes into a second (red) line. None breaks a line."""
    pts = []
    for i, (x, y) in enumerate(zip(xs, ys)):
        if i:
            px, py = pts[-1]
            if (py - limit) * (y - limit) < 0:          # crosses the limit between the two samples
                pts.append((px + (x - px) * ((limit - py) / (y - py)), limit))
        pts.append((x, y))

    def runs(pred):
        out_x, out_y, opened = [], [], False
        for x, y in pts:
            if pred(y):
                out_x.append(x)
                out_y.append(y)
                opened = True
            elif opened:
                out_x.append(None)
                out_y.append(None)
                opened = False
        return out_x, out_y

    ok_x, ok_y = runs(lambda y: y <= limit)
    hi_x, hi_y = runs(lambda y: y >= limit)
    return ok_x, ok_y, hi_x, hi_y


def single_figure(sm, start, ref, end, cut=None):
    """Friend-style sawtooth: counter since the last maintenance, limit line, tier markers, red part above the limit."""
    xs, ys = sm["x"], sm["y"]
    if cut is not None:
        keep = [i for i, x in enumerate(xs) if x <= cut]
        xs, ys = [xs[i] for i in keep], [ys[i] for i in keep]
    ok_x, ok_y, hi_x, hi_y = split_by_limit(xs, ys, sm["limit"])
    fig = go.Figure()
    fig.add_trace(go.Scatter(x=ok_x, y=ok_y, mode="lines", line=dict(color="#51607A", width=1.6), hoverinfo="skip",
                             showlegend=False))
    if any(y is not None for y in hi_y):
        fig.add_trace(go.Scatter(x=hi_x, y=hi_y, mode="lines", line=dict(color="#D6336C", width=2.6), hoverinfo="skip",
                                 showlegend=False))
    marks = [m for m in sm["marks"] if cut is None or m["x"] <= cut]
    for k in "ABCD":
        for filled in (True, False):
            mm = [m for m in marks if m["tier"] == k and m["filled"] == filled]
            if not mm:
                continue
            info = [[m["x"].strftime("%d %b %Y"), m["label"], f'{m["man"]:g}', n0(m["cost"]), m["why"],
                     "Plan" if m["plan"] else "Record"] for m in mm]
            fig.add_trace(go.Scatter(
                x=[m["x"] for m in mm], y=[m["y"] for m in mm], mode="markers", showlegend=False,
                marker=dict(size=11 if k != "D" else 14, symbol=TIER_SYMBOL[k], color=TIER_COLOR[k] if filled else "#FFFFFF",
                            line=dict(width=2, color=TIER_COLOR[k])),
                customdata=info,
                hovertemplate="<b>Tier %{customdata[1]}</b> · %{customdata[0]} (%{customdata[5]})<br>"
                              "%{customdata[2]} man-hours · %{customdata[3]} TL<br>%{customdata[4]}<extra></extra>"))
    fails = [f_ for f_ in sm.get("fails", []) if cut is None or f_["x"] <= cut]
    if fails:
        fig.add_trace(go.Scatter(
            x=[f_["x"] for f_ in fails], y=[f_["y"] for f_ in fails], mode="markers", showlegend=False,
            marker=dict(size=10, symbol="circle", color="#111111", line=dict(width=1.2, color="#FFFFFF")),
            customdata=[[f_["x"].strftime("%d %b %Y"), f'{f_["man"]:.1f}', n0(f_["cost"])] for f_ in fails],
            hovertemplate="<b>Failure</b> · %{customdata[0]}<br>%{customdata[1]} man-hours · %{customdata[2]} TL<extra></extra>"))
    top = max([sm["limit"] * 1.25] + [m["y"] * 1.1 for m in sm["marks"]])
    shapes = [
        dict(type="rect", xref="x", yref="paper", x0=ref, x1=end, y0=0, y1=1, fillcolor="rgba(90,150,230,0.10)",
             line=dict(width=0), layer="below"),
        dict(type="line", xref="x", yref="paper", x0=ref, x1=ref, y0=0, y1=1, line=dict(color="#123F78", width=1.5, dash="dash")),
        dict(type="line", xref="paper", yref="y", x0=0, x1=1, y0=sm["limit"], y1=sm["limit"],
             line=dict(color="#D6336C", width=1.2, dash="dot"))]
    if cut is not None and cut < end:
        shapes.append(dict(type="line", xref="x", yref="paper", x0=cut, x1=cut, y0=0, y1=1, line=dict(color="#E8590C", width=2)))
    unit = "h" if sm["use_hours"] else "days"
    notes = [dict(xref="paper", yref="y", x=0.003, y=sm["limit"], text=f'Due: tier {sm["base"]} limit ({n0(sm["limit"])} {unit})',
                  showarrow=False, xanchor="left", yanchor="bottom", font=dict(size=10, color="#D6336C"))]
    fig.update_layout(
        height=380, margin=dict(l=10, r=10, t=50, b=10), plot_bgcolor="white", shapes=shapes, annotations=notes,
        hovermode="closest", showlegend=False,
        xaxis=dict(range=[start, end], type="date", dtick="M3", tickformat="%b<br>%Y", gridcolor="#E5E9F0", side="top"),
        yaxis=dict(range=[-top * 0.04, top], gridcolor="#EEF1F6", title=("Hours" if sm["use_hours"] else "Days") + " since last maintenance"))
    return fig


def single_picture(sm, start, ref, end, cut=None):
    import matplotlib
    import matplotlib.pyplot as plt
    matplotlib.use("Agg")
    xs, ys = sm["x"], sm["y"]
    if cut is not None:
        keep = [i for i, x in enumerate(xs) if x <= cut]
        xs, ys = [xs[i] for i in keep], [ys[i] for i in keep]
    fig, ax = plt.subplots(figsize=(13, 3.8))
    ax.axvspan(ref, end, color="#5A96E6", alpha=0.10, lw=0)
    ax.axvline(ref, color="#123F78", ls="--", lw=1.4)
    ax.axhline(sm["limit"], color="#D6336C", ls=":", lw=1.2)
    ax.plot(xs, ys, color="#51607A", lw=1.4)
    mk = {"A": "o", "B": "s", "C": "D", "D": "*"}
    for m in sm["marks"]:
        if cut is not None and m["x"] > cut:
            continue
        ax.scatter([m["x"]], [m["y"]], marker=mk[m["tier"]], s=60, zorder=3,
                   facecolor=TIER_COLOR[m["tier"]] if m["filled"] else "white", edgecolor=TIER_COLOR[m["tier"]], linewidth=1.8)
    ax.set_xlim(start, end)
    ax.set_ylim(-0.04 * sm["limit"], max([sm["limit"] * 1.25] + [m["y"] * 1.1 for m in sm["marks"]]))
    ax.set_ylabel(("Hours" if sm["use_hours"] else "Days") + " since last maintenance")
    ax.xaxis.tick_top()
    ax.grid(color="#E5E9F0", lw=0.6)
    return fig


# ------------------------------------------------------------------ Simulation page
def page_simulation(case=False):
    v = get_data(case)
    page_header("Simulation", "The records of the past two years and the plan of the next two years on one timeline, "
                              "with simulated failures", case)
    models = sorted(v.device["model"].unique())
    type_names = {m: v.model_df.loc[m, "model_name"] for m in models}
    with INPUTS:
        st.markdown("**Fleet**")
        dev_type = st.selectbox("Device type", ["All"] + models,
                                format_func=lambda m: "All devices" if m == "All" else type_names[m])
        if case:
            scn = "S0"
        else:
            scn = st.selectbox("Usage scenario", list(v.scenarios), format_func=lambda k: SCENARIOS.get(k, k))
        st.markdown("**Failure model**")
        beta = st.slider("Wear-out effect", 1.0, 4.0, 2.5, 0.1,
                         help="1 = failures happen at random, 4 = failures mostly come from aging.")
        eta = st.slider("Typical hours between failures", 500, 30000, 12000, 500,
                        help="Smaller values mean more frequent failures.")
        parts = st.checkbox("Link failure cost to part prices", value=False,
                            help="Each failure replaces a part drawn from the spare-part price list; cost = part price + labor.")
        sev = st.slider("Repair size", 1.0, 5.0, 2.5, 0.5, disabled=parts,
                        help="How many times longer and costlier a failure is than a usual maintenance.")
        seed = st.number_input("Run number", min_value=0, value=42, step=1,
                               help="The same number gives the same simulated failures.")
        fx = st.number_input("Exchange rate (TL/EUR)", min_value=1.0, value=float(pm.FX_RATE), step=0.5) if parts else pm.FX_RATE
        speed = st.select_slider("Play speed", options=["Slow", "Normal", "Fast"], value="Normal")
    delay = {"Slow": 0.5, "Normal": 0.25, "Fast": 0.08}[speed]

    s = run_sim(case, scn)
    ar_all, ar_mc = run_failures(case, beta, eta, sev, int(seed), bool(parts), float(fx))
    months = list(s["monthly"]["month"])
    sel = (lambda df: df) if dev_type == "All" else (lambda df: df[df["model"] == dev_type])
    ref = pd.Timestamp(v.reference)
    ev = label_events(plan_durations(v, sel(s["events"])), ref)
    ar = sel(ar_all)
    if case:        # no failures before a device arrived
        arrival = pd.to_datetime(v.device["commissioning_date"])
        ar = ar[ar["date"] >= ar["code"].map(arrival)]
    codes = list(v.device.index if dev_type == "All" else v.device.index[v.device["model"] == dev_type])
    ev = ev.assign(hours=ev["mech_hours"] + ev["elec_hours"])
    ar = ar.assign(hours=ar["labor_hours"])

    start = pd.Timestamp(months[0] + "-01")
    end = month_end(months[-1])
    ref_month = ref.strftime("%Y-%m")

    def monthly(df, col=None):
        g = df.groupby("month").size() if col is None else df.groupby("month")[col].sum()
        return g.reindex(months, fill_value=0)

    plan_h, fail_h = monthly(ev, "hours"), monthly(ar, "hours")
    cost_m = monthly(ev, "cost_tl") + monthly(ar, "cost_tl")

    # ---------------------------------------------------------------- layout: one fragment for the whole-fleet animation
    @FRAGMENT
    def fleet_player():
        cards = st.empty()
        play, _ = play_controls("fleet")
        slot = st.empty()
        tier_legend()
        st.caption(f"Left of the dashed line: records up to {ref:%d %b %Y}. Right (blue): the plan. "
                   "Hover a marker for the tier, date, man-hours and cost. Scroll inside the box to move through the devices.")
        box = scroll_box(min(int(22 * len(codes) + 130), 620))
        with box:
            tl_slot = st.empty()
        charts = st.empty()
        frame = [0]

        def draw(cut):
            frame[0] += 1
            e, f = ev[ev["date"] <= cut], ar[ar["date"] <= cut]
            shown = [m for m in months if m <= cut.strftime("%Y-%m")]
            with cards.container():
                c = st.columns(5)
                kpi(c[0], "Maintenance done (records)", n0((e["date"] <= ref).sum()), f"up to {ref:%d %b %Y}")
                kpi(c[1], "Maintenance planned (next 2 years)", n0((e["date"] > ref).sum()), "plan so far")
                kpi(c[2], "Simulated failures", n0(len(f)),
                    f'{int((f["date"] <= ref).sum())} past, {int((f["date"] > ref).sum())} future')
                kpi(c[3], "Man-hours (maintenance and repairs)", n0(float(e["hours"].sum() + f["hours"].sum())), "so far")
                kpi(c[4], "Cost (TL)", n0(float(e["cost_tl"].sum() + f["cost_tl"].sum())), "so far")
            final = cut >= end
            with tl_slot.container():
                plot_or_picture(lambda: timeline_figure(e, f, codes, start, ref, end, None if final else cut),
                                lambda: timeline_picture(e, f, codes, start, ref, end, None if final else cut),
                                key=f"fleet_timeline_{case}_{frame[0]}")
            with charts.container():
                a, b = st.columns(2)
                mask = pd.Series([m in shown for m in months], index=months)
                cum_h = (plan_h + fail_h).cumsum().where(mask)
                a.markdown("##### Cumulative man-hours")
                a.line_chart(cum_h.rename("Cumulative man-hours"), color="#257DE0", height=240)
                b.markdown("##### Cumulative cost (TL)")
                b.line_chart(cost_m.cumsum().where(mask).rename("Cumulative cost (TL)"), color="#123F78", height=240)

        run_player("sim", play, slot, draw, delay, months)

    # ---------------------------------------------------------------- single machine (same style, one device)
    st.subheader("Single machine simulation")
    st.caption("One device over the past two and the next two years. The line counts the time since the last maintenance "
               "and drops to zero at every maintenance, so a tooth is one interval.")
    early = st.selectbox("Device", codes, key="single_dev")
    sm = single_machine_data(v, scn, early, s["events"])
    fl = ar[ar["code"] == early]
    if len(fl) and len(sm["x"]):
        xs_num = pd.to_datetime(pd.Series(sm["x"])).astype("int64").to_numpy()
        ys_num = [float(y_) if y_ is not None else float("nan") for y_ in sm["y"]]
        ok = [i for i, y_ in enumerate(ys_num) if y_ == y_]
        sm["fails"] = [dict(x=r.date, y=float(np.interp(pd.Timestamp(r.date).value, xs_num[ok], [ys_num[i] for i in ok])),
                            man=float(r.labor_hours), cost=float(r.cost_tl)) for r in fl.itertuples()]
    st.caption("Records show the tier letter only. The plan is numbered per device and tier (A1, A2, B1 ...) "
               "because the start date of each machine is not known. In the plan, when a lower tier and a higher tier "
               f"fall due within {bp.merge_day(v)} days of each other, the higher tier is done once and covers the lower one.")
    unit_note = ("hours" if sm["use_hours"] else "days")

    @FRAGMENT
    def single_player():
        play1, _ = play_controls("early")
        slot1 = st.empty()
        tier_legend()
        st.caption(f'Line: {unit_note} since the last maintenance of any tier. Dotted red line: the limit of tier {sm["base"]} '
                   f'({n0(sm["limit"])} {sm["unit"]}). Filled marker: a limit of that tier was reached. Hollow marker: done before '
                   "its limit (planned in the month the limit falls). The line turns red above the limit. Black dot: simulated failure. "
                   "Hover a marker for the reason.")
        info1 = st.empty()
        box1 = st.empty()
        frame = [0]

        def draw_early(cut):
            frame[0] += 1
            final = cut >= end
            marks = [m for m in sm["marks"] if m["x"] <= cut]
            last_m = marks[-1] if marks else None
            with info1.container():
                c = st.columns(4)
                kpi(c[0], "Date shown", cut.strftime("%d %b %Y"), "plan" if cut > ref else "records")
                kpi(c[1], "Maintenance so far", str(len(marks)), "in this window")
                kpi(c[2], "Last maintenance", f'{last_m["label"]} · {last_m["x"]:%d %b %Y}' if last_m else "-",
                    "tier and date")
                kpi(c[3], "Cost so far (TL)", n0(sum(m["cost"] for m in marks)), "maintenance only")
            with box1.container():
                plot_or_picture(lambda: single_figure(sm, start, ref, end, None if final else cut),
                                lambda: single_picture(sm, start, ref, end, None if final else cut),
                                key=f"early_timeline_{case}_{frame[0]}")

        run_player("early", play1, slot1, draw_early, delay, months)

    single_player()

    show_tier_table(v, early, bp.lookup(v, early, v.reference, scn))

    tab_l, tab_r = st.columns(2)
    e1 = label_events(s["events"][s["events"]["code"] == early], ref)
    e1["Date"] = e1["date"].apply(dstr)
    e1 = e1.rename(columns={"label": "Label", "tier": "Tier", "mech_hours": "Mech. man-hours", "elec_hours": "Elec. man-hours",
                            "cost_tl": "Cost (TL)"})
    for col, label, past in ((tab_l, "Records of this device", True), (tab_r, "Plan of this device", False)):
        d_ = e1[e1["date"] <= ref] if past else e1[e1["date"] > ref]
        with col:
            st.markdown(f"##### {label}")
            show(d_[["Date", "Label", "Tier", "Mech. man-hours", "Elec. man-hours", "Cost (TL)"]], height=260)
            st.download_button("Download as Excel", excel_bytes({label: d_[["Date", "Label", "Tier", "Mech. man-hours",
                                                                          "Elec. man-hours", "Cost (TL)"]]}),
                               f"{early}_{'records' if past else 'plan'}.xlsx", EXCEL_MIME, key=f"dl_single_{int(past)}")

    st.markdown("---")
    st.subheader("Whole fleet simulation")
    st.caption("Every device on one timeline, with the cumulative man-hours and cost below it.")
    fleet_player()
    st.markdown("---")
    st.caption(f'Across {ar_mc["n"]} random runs (whole fleet, next 2 years): mean {ar_mc["avg"]:.1f} failures, '
               f'90 % of runs between {ar_mc["p5"]:.0f} and {ar_mc["p95"]:.0f}.')
    if not case:
        with st.expander("Scenario comparison"):
            cmp_ = sim.scenario_compare(v)
            show(pd.DataFrame({"Scenario": cmp_["scenario"].map(lambda k: SCENARIOS.get(k, k)),
                               "Maintenance events (2027-2028)": cmp_["maintenance_count"], "Cost (TL)": cmp_["cost_tl"]}))
    fe = ar.assign(date=ar["date"].apply(dstr))[["date", "code", "model", "center", "cost_tl", "labor_hours", "downtime_hours"]].copy()
    fe["center"] = fe["center"].map(center_label)
    fe.columns = ["Date", "Device", "Model", "Center", "Cost (TL)", "Man-hours", "Downtime (h)"]
    with st.expander("Simulated failure events"):
        show(fe)
    sheets = {"Monthly": pd.DataFrame({"Month": months, "Maintenance events": monthly(ev).values,
                                       "Failures": monthly(ar).values, "Man-hours": (plan_h + fail_h).values,
                                       "Cost (TL)": cost_m.values}),
              "Maintenance events": ev.assign(date=ev["date"].apply(dstr))[["date", "code", "label", "tier", "model", "center", "mech_hours", "elec_hours", "cost_tl"]],
              "Failures": fe}
    st.download_button("Download whole simulation as Excel", excel_bytes(sheets), "maintenance_simulation.xlsx", EXCEL_MIME)


def run_player(prefix, play, slot, draw, delay, months, cut_of=month_end):
    """Play from the month picked on the slider (from the first month if the slider is at the end), or show that month.

    The position lives in a plain session value, so pressing Stop leaves the page exactly at the month where the
    animation was. The slider is drawn after the loop and takes that value as its start."""
    pos_key = f"{prefix}_pos"
    pos = st.session_state.get(pos_key)
    if pos not in months:
        pos = months[-1]
    if play:
        first = 0 if pos == months[-1] else months.index(pos)      # start from the picked month; from the beginning only at the end
        for m in months[first:]:
            st.session_state[pos_key] = m
            slot.progress((months.index(m) + 1) / len(months), text=f"Playing: {month_label(m)}")
            draw(cut_of(m))
            time.sleep(delay)
        pos = months[-1]
        st.session_state[pos_key] = pos
    with slot.container():
        chosen = st.select_slider("Date", options=months, value=pos, key=f"{prefix}_slider_{pos}", format_func=month_label)
    st.session_state[pos_key] = chosen
    if not play:
        draw(cut_of(chosen))

# ------------------------------------------------------------------ Gülhane: patient routing
def view_patient_routing():
    page_header("Patient Routing", "Where the day's patients move when devices go into maintenance or fail "
                                   "(failures reported in Maintenance tracking are included)", True)
    with INPUTS:
        st.markdown("**Inputs**")
        n_pat = st.slider("Patients per day", 23, 40, 36)
        devices = st.multiselect("Devices in maintenance", list(range(1, 23)), default=[3, 8])
        block = st.selectbox("Maintenance block", ["First shift", "Second shift", "Full day"])
        hours = st.number_input("Maintenance duration (hours)", min_value=1.0, max_value=12.0, value=4.5, step=0.5)
        use_standby = st.checkbox("Standby device available", value=True)
    start = {"First shift": hy.SHIFT_START[0], "Second shift": hy.SHIFT_START[1], "Full day": hy.SHIFT_START[0]}[block]
    dur = hours if block != "Full day" else max(hours, 12.0)
    down = {int(d): (start, dur) for d in devices}
    reported = {}
    for fl in get_tracker(True).failures:       # failures reported on the other pages change the routing at once
        tail = re.findall(r"(\d+)$", str(fl["code"]))
        if tail and 1 <= int(tail[0]) <= 22:
            reported[int(tail[0])] = fl
            down[int(tail[0])] = (9.0, max(float(fl["downtime_hours"]), 4.0))
    if reported:
        st.info("Failures reported on the other pages are included: " + ", ".join(
            f'{f["code"]} ({dstr(pd.Timestamp(f["date"]))}, {float(f["downtime_hours"]):.0f} h down)' for f in reported.values()))
    try:
        r = hy.assign_day(n_pat, down, spare_no=hy.SPARE_NO if use_standby else None)
    except ValueError:
        st.error("Too many patients for the active devices. Reduce the patient count or add the standby device.")
        r = None
    if r is not None:
        c = st.columns(3)
        kpi(c[0], "Patients per day", str(n_pat))
        kpi(c[1], "Devices out of service", str(len(down)), f"{len(devices)} maintenance, {len(reported)} failed")
        kpi(c[2], "Patients rerouted", str(len(r["routing"])))
        st.image(hy.plot_gantt(r, f"Daily device schedule: {n_pat} patients, {len(down)} devices out of service"),
                 use_container_width=True)
        if r["issue"]:
            st.error(f'{len(r["issue"])} patients could not be placed: ' + ", ".join(f'H{x["patient"]:02d}' for x in r["issue"]))
        left, right = st.columns(2)
        yt = hy.routing_table(r).rename(columns={"Home device": "Original device", "New device": "New device",
                                                       "Shift": "Shift", "Patient": "Patient"})
        if "Not" in yt:
            yt["Not"] = yt["Not"].map(lambda x: str(x).replace("to the spare device", "to standby device")
                                      .replace("to a device with a free slot", "to a device with free capacity")
                                      .replace("shift changed", "shift changed"))
            yt = yt.rename(columns={"Not": "Note"})
        left.markdown("##### Rerouted patients")
        left.dataframe(yt, hide_index=True, use_container_width=True)
        bt = hy.idle_hours_table(r).rename(columns={"Device": "Device", "Maintenance": "Maintenance", "Freed up": "Free from",
                                                    "Patient moved here": "Patients taken"})
        right.markdown("##### When each device becomes free")
        right.dataframe(bt, hide_index=True, use_container_width=True)



# ------------------------------------------------------------------ routing
if PAGE == "Device lookup":
    page_lookup(CASE)
elif PAGE == "Simulation":
    page_simulation(CASE)
elif PAGE == "Maintenance tracking":
    page_tracking(CASE)
elif PAGE == "Patient routing":
    view_patient_routing()
else:
    page_calculator(False)
