"""Gülhane Training Hospital case data (real device list): reading and summary.

The data is in the 'Gulhane_Case' sheet of Maintenance_Parameters.xlsx. It is separate from the existing 70-device
synthetic fleet (Device sheet). Brand-model and arrival year are 'estimate' columns until they are verified.
Usage: python gulhane_case.py
"""
import pandas as pd
from maintenance_planner import DATA_FILE


def load(file=DATA_FILE) -> pd.DataFrame:
    d = pd.read_excel(file, sheet_name="Gulhane_Case", dtype={"serial_no": str, "asset_no": str})
    return d[d["category"] == "dialysis device"].reset_index(drop=True)


def summary(d: pd.DataFrame, year: int = 2026) -> dict:
    age = year - d["arrival_year_estimate"]
    return dict(
        device=len(d),
        year_distribution=d["arrival_year_estimate"].value_counts().sort_index().to_dict(),
        average_age=round(float(age.mean()), 1),
        age_8_above=int((age > 8).sum()),
        model_distribution=d["brand_model"].value_counts().to_dict(),
    )


SPARE_ORDER = 15                  # the '15 YEDEK' (spare) label on the device
PROFILE_MAPPING = {"4008": "4008S", "Dialog": "DLG-12"}     # brand-model -> maintenance profile (the 4008 family shares a profile)


def profile_find(brand_model: str) -> str:
    for key, p in PROFILE_MAPPING.items():
        if key in str(brand_model):
            return p
    return "4008S"      # device with an unverified model: the 4008 profile is assumed


def rule_compare(data, d: pd.DataFrame, internal_maintenance_hours: float = 4.5, internal_maintenance_day: int = 365) -> pd.DataFrame:
    """Manufacturer rule and hospital practice (one in-house maintenance per year) side by side, per profile.

    Manufacturer: all tiers of the profile; a higher tier covers the lower tier (tiers A-C are assumptions for the 4008 S).
    Hospital: technician statement (one in-house maintenance per year, 4-5 hours per device on average); calibration is done by a separate team and is not included.
    """
    sat = []
    for profile, g in d.assign(profile=d["brand_model"].map(profile_find)).groupby("profile"):
        tiers = data.tiers[profile]
        ordered = sorted(tiers, key=lambda k: {"A": 1, "B": 2, "C": 3, "D": 4}[k])
        n = len(g)
        maintenance_year, a_s_year = 0.0, 0.0
        for j, k in enumerate(ordered):
            o = tiers[k]
            upper = tiers[ordered[j + 1]]["calendar"] if j + 1 < len(ordered) else None
            frequent = 365 / o["calendar"] - (365 / upper if upper else 0.0)      # a higher tier covers the lower tier
            maintenance_year += frequent
            a_s_year += frequent * (o["mech"] + o["elec"])
        hospital_a_s = n * internal_maintenance_hours * 365 / internal_maintenance_day
        sat.append(dict(profile=profile, device=n, manufacturer_tier="/".join(ordered), manufacturer_interval_day=tiers[ordered[-1]]["calendar"],
                        manufacturer_maintenance_year=round(n * maintenance_year, 1), manufacturer_labor_hours_year=round(n * a_s_year, 1),
                        hospital_interval_day=internal_maintenance_day, hospital_maintenance_year=round(n * 365 / internal_maintenance_day, 1),
                        hospital_labor_hours_year=round(hospital_a_s, 1)))
    return pd.DataFrame(sat)


def replacement_signal(data, d: pd.DataFrame, year: int = 2026) -> pd.DataFrame:
    """Runs the planner's replacement decision (E and Y) with the age trigger.

    Only age is considered: the hour trigger is not used because the shared hour counter is unknown.
    The cost parameters are the planner's assumptions; the result is a preliminary signal, not a decision."""
    import maintenance_planner as bp
    from datetime import date as Date
    result = []
    today = Date(year, 12, 31)
    for r in d.itertuples():
        if pd.isna(r.arrival_year_estimate):
            continue
        profile = profile_find(r.brand_model)
        o = data.tiers[profile][max(data.tiers[profile], key=lambda k: {"A": 1, "B": 2, "C": 3, "D": 4}[k])]
        commissioning = Date(int(r.arrival_year_estimate), 7, 1)
        status = bp.DeviceState(str(r.serial_no), profile, "-", commissioning, today, 0.0, {}, 0,
                         [(Date(year, 6, 30), "D", 0.0, o["mech"], o["elec"], o["cost"])], "", "")
        x = bp.evaluate_replacement(status, today, data.par)
        result.append(dict(serial_no=r.serial_no, brand_model=r.brand_model, arrival_year=int(r.arrival_year_estimate),
                          age=round(year - r.arrival_year_estimate), trigger=x["trigger"] if x else "-",
                          E=None if not x else x["E"], Y=None if not x else x["Y"],
                          decision=x["decision"] if x else "Below age limit"))
    return pd.DataFrame(result)


if __name__ == "__main__":
    d = load()
    print(summary(d))
    import maintenance_planner as _bp
    v = _bp.Data()
    print(rule_compare(v, d).to_string(index=False))
    print(replacement_signal(v, d)["decision"].value_counts().to_dict())
