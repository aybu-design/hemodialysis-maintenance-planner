# -*- coding: utf-8 -*-
"""Generates Maintenance_Parameters.xlsx: maintenance families, models, serial/software variants, threshold tables
(from manufacturer documents) and the synthetic example case fleet (fixed seed).

When real data arrives only the Device, Maintenance_Record, Center and Parameters sheets of this Excel file
are changed; the program code stays the same.
  python make_data.py            # regenerates with the fixed seed 42

Concepts
  Model     : the device kind chosen by the user (e.g. Dialog+, 2008K2).
  Variant   : the model split by software version / serial number / maintenance program condition.
  Profile   : the tier table that a variant follows (the key of the Tier sheet).
  Family    : the group of profiles defined with the same schedule in the same manufacturer document (used in the report).
"""
from datetime import date as Date, timedelta

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import maintenance_planner as bp

SEED = 42
REF = Date(2026, 12, 31)

PARAMETERS = [
    # parameter, value, unit, source kind, basis
    ("reference_date", "2026-12-31", "date", "derived", "The synthetic fleet history is generated up to this date; planning starts in 2027"),
    ("session_week", 3, "sessions/week", "assumption", "Sessions per patient per week (routine treatment assumption)"),
    ("hours_session", 5, "machine hours/session", "assumption", "About 4 hours of treatment + about 1 hour of preparation and disinfection"),
    ("week_count", 52, "weeks/year", "assumption", "A year is taken as 52 weeks"),
    ("d_counter_limit", 5, "count", "design decision", "When tier D has been applied this many times the end-of-life analysis opens; 5 x 2 years = 10 years and 5 x 8000 hours = 40,000 hours, the same as the age and hour limits"),
    ("age_limit", 10, "years", "regulation/guideline", "Upper limit of the range in Mactier (2007); the second-hand age limit in Article 7 of the Ministry of Health (2026)"),
    ("hours_limit", 40000, "hours", "guideline", "Mactier (2007): upper limit of the 25,000-40,000 hour range"),
    ("efficiency_e", 0.85, "ratio", "assumption", "Gürbüz and Cömert (2012, p. 117) used 94.5%; a conservative assumption is used here"),
    ("tolerance_day_w", 15, "days", "assumption", "Maintenances that fall due within this many days after the month end can be pulled forward"),
    ("merge_day", 7, "days", "design decision", "If a higher tier also falls due within this many days after a tier fills, the lower tier is not done; because the higher tier covers the lower tier, the maintenance is done once, as the higher tier"),
    ("capacity_mechanical_hours_month", 70, "hours/month", "assumption", "Mechanical technician hours allocated to this fleet (b1)"),
    ("capacity_electronic_hours_month", 30, "hours/month", "assumption", "Electronic/calibration technician hours allocated to this fleet (b2)"),
    ("new_device_price", 574000, "TL", "derived assumption", "New device price P (at December 2026 prices, single purchase): EKAP 2026/692550 unit price 489,296 TL (964 units, June 2026) x CPI indexation 1.1035 (June 2026-December 2026) / (1 - 0.06 bulk purchase discount); 574,404 TL rounded. The same value is used for all families (there is no family-level price data)"),
    ("scrap_value", 30000, "TL", "assumption", "Scrap/transfer value S of the old device"),
    ("planned_year", 8, "years", "assumption", "Planned service life n of the new device"),
    ("new_maintenance_tl_year", 40000, "TL/year", "assumption", "Annual planned maintenance cost m_new of the new device"),
    ("repair_base_tl_year", 25000, "TL/year", "assumption", "Base annual repair cost o_i of a 5-year-old device"),
    ("repair_increase", 0.15, "ratio/year", "assumption", "Annual increase of the repair cost after age 5"),
    ("downtime_base_tl_year", 15000, "TL/year", "assumption", "Base annual downtime (lost session) cost z_i of a 5-year-old device"),
    ("downtime_increase", 0.15, "ratio/year", "assumption", "Annual increase of the downtime cost after age 5"),
    ("r2_monthly_maintenance_count", 12, "count/year", "sourced", "Pirim and Bulut (2023): 12 monthly maintenances per year in a single hospital example"),
    ("depreciation_duration", 6, "years", "accounting reference", "TÜRMOB (2018): 16.66%; not used as an analysis trigger"),
    ("contact_email", "(enter e-mail address)", "text", "placeholder", "The general Contact link in the interface points to this address; the user enters their own address"),
]

# --------------------------------------------------------------------------------------
# Kademe tablosu: profil -> kademeler
# --------------------------------------------------------------------------------------
TIERS = [
    # profile, tier, calendar(days), hours, covers, task, mech, elec, duration, cost, source, note
    ("2008K", "A", 91, 1000, "No", "Filter and O-ring replacement [mechanical]; calibration check [calibration]; electrical safety measurement [electrical]", 1.5, 0.5, 2.0, 4000, "FMCNA (2017)", "3 months or 1000 hours, whichever first"),
    ("2008K", "C", 365, 4000, "Yes (A)", "Tier A work; annual maintenance: worn part replacement [mechanical]; calibration [calibration]; electrical safety [electrical]", 4.0, 2.0, 5.0, 15000, "FMCNA (2017)", "12 months or 4000 hours, whichever first"),
    ("2008K", "D", 730, 8000, "Yes (A, C)", "Tier C work; motor brush replacement [electrical/mechanical]", 6.0, 3.0, 8.0, 26000, "FMCNA (2017)", "Partly: the document only gives motor brushes at 8000 hours; the 24-month calendar threshold is an assumption consistent with Table 3"),
    ("2008-6A", "B", 182, None, "No", "Six-monthly preventive maintenance: filter and O-ring [mechanical]; calibration [calibration]; electrical safety [electrical]", 2.5, 1.0, 3.0, 7000, "FMCNA (2008K2, 2008K@home and 2008K semi-annual PM procedures)", "6 months; no hour threshold"),
    ("2008-6A", "C", 365, 4000, "Yes (B)", "Tier B work; annual maintenance [mechanical, calibration, electrical]", 4.0, 2.0, 5.0, 15000, "FMCNA (2008K2, 2008K@home and 2008K semi-annual PM procedures)", "12 months or 4000 hours, whichever first"),
    ("2008T", "B", 182, None, "No", "Six-monthly preventive maintenance: filter and O-ring [mechanical]; calibration [calibration]; electrical safety [electrical]", 2.5, 1.0, 3.0, 7000, "FMCNA (2025)", "6 months; no hour threshold"),
    ("2008T", "C", 365, 4000, "Yes (B)", "Tier B work; annual maintenance [mechanical, calibration, electrical]", 4.0, 2.0, 5.0, 15000, "FMCNA (2025)", "12 months or 4000 hours, whichever first"),
    ("2008T", "D", 730, 8000, "Yes (B, C)", "Tier C work; pump rebuild [mechanical/hydraulic]", 8.0, 3.0, 10.0, 34000, "FMCNA (2025)", "24 months or 8000 hours (pump rebuild)"),
    ("4008S", "A", 91, None, "No", "Quarterly check: filter and O-ring [mechanical]; calibration check [calibration]; electrical safety measurement [electrical]", 1.5, 0.5, 2.0, 4000, "A, B, C: ASSUMPTION (no intermediate tier interval was found in the 4008 S technical manual); D: Fresenius Medical Care (2020)", "3 months; calendar only. Assumption: 3-6-12 month intervals are assumed for the 4008 S technical manual; to be verified with the technician"),
    ("4008S", "B", 182, None, "Yes (A)", "Six-monthly preventive maintenance: filter and O-ring [mechanical]; calibration [calibration]; electrical safety [electrical]", 2.5, 1.0, 3.0, 7000, "A, B, C: ASSUMPTION (no intermediate tier interval was found in the 4008 S technical manual); D: Fresenius Medical Care (2020)", "6 months; calendar only. Assumption (see tier A)"),
    ("4008S", "C", 365, None, "Yes (A, B)", "Tier B work; annual maintenance [mechanical, calibration, electrical]", 4.0, 2.0, 5.0, 15000, "A, B, C: ASSUMPTION (no intermediate tier interval was found in the 4008 S technical manual); D: Fresenius Medical Care (2020)", "12 months; calendar only. Assumption (see tier A)"),
    ("4008S", "D", 730, None, "Yes (A, B, C)", "Technical safety check and maintenance measures [electrical, calibration, mechanical]", 5.0, 3.0, 6.0, 24000, "Fresenius Medical Care (2020)", "At most 24 months; calendar only"),
    ("DLG-12", "C", 365, None, "—", "Technical safety check and preventive maintenance [electrical, calibration, mechanical]", 4.0, 2.0, 5.0, 15000, "B. Braun Avitum (2022)", "At least every 12 months; calendar only"),
    ("DLG-24", "D", 730, None, "—", "Technical safety check and preventive maintenance, 24-month interval [electrical, calibration, mechanical]", 5.0, 3.0, 6.0, 24000, "B. Braun Avitum (2022)", "24 months: only for devices with software 9.1E or newer and after the threshold serial number, with B. Braun approval; calendar only"),
    ("SRD-24", "D", 730, None, "—", "Safety check and preventive maintenance [electrical, calibration, mechanical]", 5.0, 3.0, 6.0, 24000, "Nipro Medical Europe (t.y.)", "Every 24 months; calendar only (manufacturer service plan brochure)"),
]

# The detailed task lists (task_lists.py) replace the corresponding column
import task_lists as _gl
TIERS = [(t, k, cal, hours, covers, _gl.TASKS.get((t, k), task), mech, elec, duration, cost, source, nt)
             for t, k, cal, hours, covers, task, mech, elec, duration, cost, source, nt in TIERS]
SOURCE_CATEGORY_4008 = "assumption (no data found)"
SOURCE_CATEGORY = {"DLG-12": "manufacturer supplement", "DLG-24": "manufacturer supplement", "SRD-24": "manufacturer brochure (service plan)"}

# profile, family_id, family name, manufacturer, description
FAMILY_PROFILE = [
    ("2008K", "F1", "Fresenius 2008K (quarterly/1000 hours)", "Fresenius Medical Care", "Quarterly/1000 hour and annual/4000 hour checklists"),
    ("2008-6A", "F2", "Fresenius 6-monthly + annual/4000 hours (2008K2, 2008K@home, 2008K semi-annual program)", "Fresenius Medical Care", "6-monthly and annual/4000 hour checklists"),
    ("2008T", "F3", "Fresenius 2008T", "Fresenius Medical Care", "6 months, annual/4000 hours, 2 years/8000 hours"),
    ("4008S", "F4", "Fresenius 4008 S", "Fresenius Medical Care", "D: at most 24 months (manufacturer document); A, B, C: 3, 6, 12 months are ASSUMPTIONS (no technical manual found); calendar only"),
    ("DLG-12", "F5", "B. Braun Dialog+", "B. Braun Avitum", "12 months; calendar only"),
    ("DLG-24", "F5", "B. Braun Dialog+", "B. Braun Avitum", "24 months (conditional extension); calendar only"),
    ("SRD-24", "F6", "Nipro Surdial X", "Nipro", "24 months; calendar only"),
]

# model_code, model name, manufacturer, note
MODELLER = [
    ("2008K", "Fresenius 2008K", "Fresenius Medical Care", "Has an hour counter"),
    ("2008K2", "Fresenius 2008K2", "Fresenius Medical Care", "Has an hour counter"),
    ("2008KH", "Fresenius 2008K@home", "Fresenius Medical Care", "Home hemodialysis version; not in the example case fleet, available in the kind lookup"),
    ("2008T", "Fresenius 2008T", "Fresenius Medical Care", "Has an hour counter"),
    ("4008S", "Fresenius 4008 S", "Fresenius Medical Care", "No hour threshold; calendar only. Tier D is documented, tiers A-C are assumptions"),
    ("DLG", "B. Braun Dialog+", "B. Braun Avitum", "12 months; 24 months if the conditions are met"),
    ("DLGH", "B. Braun Dialog+ HDF-Online", "B. Braun Avitum", "Covered by the same service manual as Dialog+; the interval is taken as the same as Dialog+ (assumption)"),
    ("SRDX", "Nipro Surdial X", "Nipro", "24 months; manufacturer service plan"),
]

SW_OLD, SW_NEW = "Software older than 9.1E", "Software 9.1E or newer"
SERIAL_BEFORE = "Manufactured before the threshold serial number (233163 / 309020 / 504168, depending on sub-model)"
SERIAL_AFTER = "Manufactured after the threshold serial number"


def _variants():
    v = [
        ("V-2008K-STD", "2008K", "Standard program (quarterly / 1000 hours)", "", "", "2008K", ""),
        ("V-2008K-YA", "2008K", "Semi-annual program (manufactured 2003 or later)", "", "", "2008-6A",
         "According to FMCNA, 2008K devices manufactured or refurbished in 2003 or later may qualify for the semi-annual program"),
        ("V-2008K2", "2008K2", "", "", "", "2008-6A", ""),
        ("V-2008KH", "2008KH", "", "", "", "2008-6A", ""),
        ("V-2008T", "2008T", "", "", "", "2008T", ""),
        ("V-4008S", "4008S", "", "", "", "4008S", ""),
    ]
    for model in ("DLG", "DLGH"):
        i = 0
        for sw in (SW_OLD, SW_NEW):
            for serial in (SERIAL_BEFORE, SERIAL_AFTER):
                i += 1
                profile = "DLG-24" if (sw == SW_NEW and serial == SERIAL_AFTER) else "DLG-12"
                open = ("The 24-month interval depends on B. Braun approval" if profile == "DLG-24"
                        else "Every 12 months (cautious option)")
                v.append((f"V-{model}-{i}", model, "", sw, serial, profile, open))
    v.append(("V-SRDX", "SRDX", "", "", "", "SRD-24", ""))
    return v


VARIANTS = _variants()

# center, name, kind, region, shifts, r, description, data note
CENTERS = [
    ("M1", "Gülhane Training Hospital (example case)", "Public", "Center", 3.0, 6.0, "State training and research hospital in a central region, three shifts",
     "EXAMPLE CASE set in the context of Gülhane Training and Research Hospital. The device counts, models, operating hours and maintenance history are synthetic; no real data from the hospital is used."),
    ("M2", "Private dialysis center (example)", "Private", "Center", 2.0, 4.0, "Private dialysis center in a central region, two shifts",
     "Fictional example center; all data is synthetic."),
    ("M3", "Rural state hospital (example)", "Public", "Rural", 1.5, 3.0, "Rural state hospital, low intensity",
     "Fictional example center; all data is synthetic."),
]

# Fleet plan per center (assumption): (model, variant_id or None, count)
FLEET_PLAN = {
    "M1": [("2008K", "V-2008K-STD", 6), ("2008K2", "V-2008K2", 3), ("2008T", "V-2008T", 6), ("4008S", "V-4008S", 4),
           ("DLG", None, 3), ("DLGH", None, 1), ("SRDX", "V-SRDX", 2)],
    "M2": [("2008K", "V-2008K-YA", 3), ("2008K2", "V-2008K2", 3), ("2008T", "V-2008T", 5), ("4008S", "V-4008S", 3),
           ("DLG", None, 4), ("DLGH", None, 2), ("SRDX", "V-SRDX", 5)],
    "M3": [("2008K", "V-2008K-STD", 6), ("2008K2", "V-2008K2", 2), ("2008T", "V-2008T", 4), ("4008S", "V-4008S", 3),
           ("DLG", None, 3), ("DLGH", None, 0), ("SRDX", "V-SRDX", 2)],
}
# Age range per model (years): fictional assumption
AGE_RANGE = {"2008K": (2.0, 11.6), "2008K2": (1.0, 10.5), "2008T": (0.5, 9.8), "4008S": (2.0, 11.6),
               "DLG": (1.0, 11.0), "DLGH": (0.5, 8.0), "SRDX": (0.5, 5.0)}

SCENARIOS = [
    ("S0", "Base case: each center with its own patient/device ratio (6 / 4 / 3)", None, None, None),
    ("S1", "Low intensity: whole fleet r = 3", 3.0, None, None),
    ("S2", "Medium intensity (two shifts): whole fleet r = 4", 4.0, None, None),
    ("S3", "High intensity (three shifts): whole fleet r = 6", 6.0, None, None),
    ("S4", "Seasonal increase: r = 4, r = 5 between June and August", 4.0, "6,7,8", 5.0),
]

SOURCES = [
    ("Technical tier thresholds", "FMCNA (2017, 2025; 2008K2, 2008K@home and 2008K semi-annual PM procedures); B. Braun Avitum (2022); Nipro Medical Europe (n.d.); Fresenius Medical Care (2020)", "manufacturer document"),
    ("Maintenance family criterion", "Models defined with the same schedule in the same manufacturer document are grouped in one family; see the Family_Profile, Model and Variant sheets", "design decision"),
    ("Dialog+ 12/24 month condition", "B. Braun Avitum (2022): at least 12 months; 24 months with B. Braun approval for devices with software 9.1E or newer and after a given serial number", "manufacturer document"),
    ("4008 S intermediate tiers (A, B, C)", "For the Fresenius 4008 S only a technical safety check (D) at most every 24 months is documented; the 3, 6 and 12 month intervals are ASSUMED by analogy with the 2008 series structure (the technical manual is not public)", "assumption (no data found)"),
    ("Out-of-scope models", "Fresenius 5008/5008S, Gambro/Baxter AK 200 S, AK 95, AK 98 and Nipro Surdial 55Plus: a maintenance document exists but the numeric interval could not be seen in the public text; they can be included by adding a row to the data table", "scope limit"),
    ("Routine layer R1", "Prokalite (2026); Fresenius Medical Care (2020)", "institution document / manufacturer document"),
    ("Routine layer R2 (monthly)", "Pirim ve Bulut (2023)", "single hospital example"),
    ("End-of-life age and hour limit", "Mactier (2007); Ministry of Health (2026, Art. 7)", "guideline / regulation"),
    ("Depreciation period", "TÜRMOB (2018)", "accounting reference"),
    ("Capacity model structure", "Gürbüz and Cömert (2012)", "method source"),
    ("Labor hours, duration, TL costs", "—", "assumption: for new families the nearest documented tier is used by analogy; the values can be changed as real values become available"),
    ("New device price P (reference price)", "KİK (2026), EKAP IKN 2026/692550: 964 hemodialysis devices, 471,681,344 TL (unit 489,296 TL)", "public procurement record"),
    ("P indexation (June 2026-December 2026)", "CBRT (2026a) Consumer prices table, TÜİK series: July-November 2026 monthly 1.78%; 1.84; 1.84; 2.58; 1.11 (chained 1.0949); CBRT (2026b) December 2026 Market Participants Survey (December 2026 monthly expectation 0.79%)", "resmi istatistik / anket beklentisi"),
    ("P single purchase difference (bulk purchase discount 6%)", "Callea et al. (2017, on average 10.1% lower price for the same product in central regional procurement); Wang and Lin (2025, cited in Alberta School of Business, 2025; GPO scale, about 4.8%); Aalto-Setälä and Mäkelä (2012, 2-6%; highest tier 6%); Clark et al. (2021, about 15%); U.S. GAO (1985, 11-15%)", "lower half of the range (4.8-10.1%) of the device studies, assumption"),
    ("Example case (M1)", "Set in the context of Gülhane Training and Research Hospital; no real data is used", "fictional"),
    ("Fleet, center, model distribution, maintenance history", "—", "synthetic (fixed seed 42); the model distribution and model age ranges are assumptions"),
]


def tiers_dict():
    tiers = {}
    for profile, k, cal, hours, covers, task, mech, elec, duration, cost, source, _ in TIERS:
        tiers.setdefault(profile, {})[k] = dict(calendar=cal, hours=hours, mech=mech, elec=elec, duration=duration, cost=cost, task=task)
    return tiers


def fleet_generate(rng, par):
    tiers = tiers_dict()
    rng_4008 = np.random.default_rng(SEED + 4008)
    var_profile = {v[0]: v[5] for v in VARIANTS}
    r_ku = {}
    devices, records = [], []
    for mk, name, category, region, shift, r, description, vnot in CENTERS:
        if r not in r_ku:
            r_ku[r] = bp.Usage(lambda d, r=r: r, par)
        ku = r_ku[r]
        listing = []
        for model, var, n in FLEET_PLAN[mk]:
            listing += [(model, var)] * n
        queue = rng.permutation(len(listing))
        for i, idx in enumerate(queue, 1):
            model, var = listing[idx]
            lo, hi = AGE_RANGE[model]
            age = rng.uniform(lo, hi)
            if var is None:                      # Dialog+ and HDF-Online: software and serial condition
                software_new = rng.random() < 0.7
                serial_after = age < 7.5
                k = 1 + (2 if software_new else 0) + (1 if serial_after else 0)
                var = f"V-{model}-{k}"
            profile = var_profile[var]
            code = f"{model}-{mk}-{i:03d}"
            commissioning = REF - timedelta(days=int(age * 365.25))
            tiers_kind = tiers[profile]
            gen = rng
            if profile == "4008S":
                # Tiers A-C were added to the 4008 S (assumption). So that the rest of the fleet does not change, the main stream keeps the old
                # (D only) tier table; the same number is drawn; the new history is generated from a separate stream.
                tiers_old = {"D": tiers_kind["D"]}
                d0 = bp.DeviceState(code, profile, mk, commissioning, commissioning, 0.0, {"D": (commissioning, 0.0)})
                while True:
                    s0 = bp.next_due(d0, tiers_old, ku)
                    u0 = rng.random()
                    g0 = int(rng.integers(0, 11)) if u0 < 0.75 else int(rng.integers(11, 31)) if u0 < 0.95 else int(rng.integers(31, 76))
                    t0 = max(s0["date"], d0.now) + timedelta(days=g0)
                    if t0 > REF:
                        break
                    bp.apply_tier(d0, s0["tier"], t0, ku, tiers_old)
                gen = rng_4008
            d = bp.DeviceState(code, profile, mk, commissioning, commissioning, 0.0, {k: (commissioning, 0.0) for k in tiers_kind})
            while True:
                s = bp.next_due(d, tiers_kind, ku)
                u = gen.random()
                delay = int(gen.integers(0, 11)) if u < 0.75 else int(gen.integers(11, 31)) if u < 0.95 else int(gen.integers(31, 76))
                t = max(s["date"], d.now) + timedelta(days=delay)
                if t > REF:
                    break
                bp.apply_tier(d, s["tier"], t, ku, tiers_kind)
            c_ref = d.c + ku.hours(d.now, REF)
            for t, k2, h, mech, elec, cost in d.record:
                records.append((code, t, k2, round(h, 1), mech, elec, cost))
            r2_last = REF - timedelta(days=int(rng.integers(2, 28)))
            note = "synthetic (Gülhane Training Hospital example case; not real data)" if mk == "M1" else "synthetic (example center)"
            devices.append((code, model, var, mk, commissioning, round(c_ref, 1), r2_last, "", note))
    return devices, records


def generate(file=bp.DATA_FILE):
    rng = np.random.default_rng(SEED)
    par = {"session_week": 3.0, "hours_session": 5.0, "week_count": 52.0}
    devices, records = fleet_generate(rng, par)
    with pd.ExcelWriter(file, engine="openpyxl") as w:
        pd.DataFrame([("This file", "This is the data source of the program: you can run it with new data by changing the Device, Maintenance_Record, Center, Parameters, Tier, Family_Profile, Model and Variant sheets.", ""),
                      ("Blue text", "Manually entered input values", ""),
                      ("Yellow fill", "Assumption: values that can be changed as real data (technician information, public procurement record) becomes available", ""),
                      ("EXAMPLE CASE", "Center M1 is an example case set in the context of Gülhane Training and Research Hospital. The device counts, models, operating hours and maintenance history are synthetic; no real data from the hospital is used.", ""),
                      ("Synthetic data", "The Device and Maintenance_Record sheets are synthetic data generated with a fixed seed (42); they do not represent a real center", ""),
                      ("Model > Variant > Profile > Family", "The user chooses the model; the software version, serial number or maintenance program condition determines the variant; the variant is linked to a profile (the tier table in the Tier sheet); profiles defined with the same schedule in the same manufacturer document are grouped in one family.", ""),
                      ("Adding a new model", "Add a row to the Model sheet and at least one row to the Variant sheet (leave the condition empty if there is none); if a new schedule is needed add a profile to the Tier and Family_Profile sheets. The code does not change.", ""),
                      ("Example device row", "device_code=DLG-M1-099 | model=DLG | variant_id=V-DLG-4 | center=M1 | commissioning_date=2024-05-01 | hour_counter=9800 | last_r2_date=2026-12-10", ""),
                      ("Out of scope", "Fresenius 5008/5008S, Gambro/Baxter AK 200 S/AK 95/AK 98 and Nipro Surdial 55Plus: a maintenance document exists but they were not added because the numeric interval could not be seen in the public text; they can be included by adding a row to the data table.", "")],
                     columns=["Title", "Description", ""]).to_excel(w, "Readme", index=False)
        pd.DataFrame(FAMILY_PROFILE, columns=["profile", "family_id", "family_name", "manufacturer", "description"]).to_excel(w, "Family_Profile", index=False)
        pd.DataFrame(MODELLER, columns=["model_code", "model_name", "manufacturer", "note"]).to_excel(w, "Model", index=False)
        pd.DataFrame(VARIANTS, columns=["variant_id", "model_code", "program_condition", "software_condition", "serial_condition",
                                          "profile", "description"]).to_excel(w, "Variant", index=False)
        pd.DataFrame([(t, k, cal, hours, covers, task, mech, elec, duration, cost, (SOURCE_CATEGORY_4008 if (t == "4008S" and k != "D") else SOURCE_CATEGORY.get(t, "manufacturer document")), source, "assumption", nt)
                      for t, k, cal, hours, covers, task, mech, elec, duration, cost, source, nt in TIERS],
                     columns=["profile", "tier", "calendar_threshold_day", "hours_threshold", "lower_tier_covers", "task_list",
                              "mechanical_labor_hours", "electronic_labor_hours", "duration_hours", "cost_tl",
                              "source_category", "threshold_source", "value_basis", "note"]).to_excel(w, "Tier", index=False)
        pd.DataFrame([(m, name, t, b, v, r, a, n) for m, name, t, b, v, r, a, n in CENTERS],
                     columns=["center", "name", "category", "region", "shift", "patient_device_ratio", "description", "data_note"]).to_excel(w, "Center", index=False)
        pd.DataFrame(devices, columns=["device_code", "model", "variant_id", "center", "commissioning_date", "hour_counter",
                                        "last_r2_date", "serial_no", "data_note"]).to_excel(w, "Device", index=False)
        pd.DataFrame(records, columns=["device_code", "date", "tier", "hour_counter", "labor_hours_mech", "labor_hours_elec", "cost_tl"]).to_excel(w, "Maintenance_Record", index=False)
        pd.DataFrame(SCENARIOS, columns=["name", "description", "r", "season_months", "season_r"]).to_excel(w, "Scenario", index=False)
        pd.DataFrame(PARAMETERS, columns=["parameter", "value", "unit", "source_category", "basis"]).to_excel(w, "Parameters", index=False)
        pd.DataFrame(SOURCES, columns=["record", "source", "source_category"]).to_excel(w, "Source", index=False)
    format_text(file)
    return len(devices), len(records)


def format_text(file):
    wb = load_workbook(file)
    title_fill = PatternFill("solid", start_color="D9E1F2")
    yellow = PatternFill("solid", start_color="FFFF00")
    blue = Font(name="Arial", size=10, color="0000FF")
    black = Font(name="Arial", size=10)
    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
        for h in ws[1]:
            h.font = Font(name="Arial", size=10, bold=True)
            h.fill = title_fill
            h.alignment = Alignment(wrap_text=True, vertical="center")
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.font = black
                c.alignment = Alignment(wrap_text=True, vertical="top")
        for i, col in enumerate(ws.columns, 1):
            en = max((len(str(c.value)) if c.value is not None else 0) for c in col)
            ws.column_dimensions[get_column_letter(i)].width = min(max(10, en + 2), 70)
    # input values blue, assumptions yellow
    ws = wb["Parameters"]
    for row in ws.iter_rows(min_row=2):
        row[1].font = blue
        if row[3].value in ("assumption", "design decision", "placeholder"):
            row[1].fill = yellow
    ws = wb["Tier"]
    titles = [c.value for c in ws[1]]
    for row in ws.iter_rows(min_row=2):
        for c, b in zip(row, titles):
            if b in ("calendar_threshold_day", "hours_threshold"):
                c.font = blue
            if b in ("mechanical_labor_hours", "electronic_labor_hours", "duration_hours", "cost_tl"):
                c.font = blue
                c.fill = yellow
    for name in ("Device", "Maintenance_Record", "Center"):
        for row in wb[name].iter_rows(min_row=2):
            for c in row:
                c.font = blue
    # example case warning yellow
    for row in wb["Readme"].iter_rows(min_row=2):
        if row[0].value in ("EXAMPLE CASE", "Out of scope"):
            for c in row[:2]:
                c.fill = yellow
    ws = wb["Device"]
    ws.column_dimensions["E"].width = 14
    for col in ("E", "G"):
        for c in ws[col][1:]:
            c.number_format = "yyyy-mm-dd"
    for c in wb["Maintenance_Record"]["B"][1:]:
        c.number_format = "yyyy-mm-dd"
    wb.save(file)


if __name__ == "__main__":
    n, m = generate()
    print(f"Maintenance_Parameters.xlsx generated: {n} devices, {m} maintenance records")
