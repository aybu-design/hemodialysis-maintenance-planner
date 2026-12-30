# -*- coding: utf-8 -*-
"""Maintenance task list for each profile and tier (shown in the interface as it is written here).

Sources (shortened, in our own words):
  Fresenius 2008K (P/N 507297 Rev. L), 2008T (P/N 508033 Rev. R): quarterly/6-monthly and annual (4000 hours) headings,
  8000 hour / 2 year items. B. Braun Dialog+ service supplement and maintenance plan (12/24 months, life-limited parts).
  No detailed document was found for the 4008 S tiers A, B, C and the Surdial X list: general assumption.
A higher tier covers the work of the lower tier: the list gives the new tier-specific items first, then the lower tier items.
"""

M, E, C, H = "[mechanical]", "[electrical]", "[calibration]", "[hydraulic]"


def _t(*items):
    return list(items)


# ---------------- Fresenius 2008 ailesi
K2008_QUARTERLY = _t(
    f"Clean or replace the filters and replace the O-rings {M}",
    f"Replace the pre-UF pump filter and the DIASAFE filter if fitted {M}",
    f"Check the UF pump check valves {M}",
    f"Check the high-voltage AC connections {E}",
    f"Check the UF pump volume {C}",
    f"Check conductivity and temperature {C}",
    f"Check and calibrate the level detector {C}",
    f"Test the alarms and the pressure holding tests {C}",
    f"Verify pH {C}",
    f"Test the power failure alarm {E}",
    f"Inspect the blood pump rotor {M}",
    f"Final checks: conductivity and pH before the machine returns to use {C}",
)
K2008_6MONTH = _t(
    f"Clean or replace the filters and replace the O-rings {M}",
    f"Replace the pre-UF pump filter {M}",
    f"Check the UF pump check valves {M}",
    f"Check the high-voltage AC connections {E}",
    f"Check the UF pump volume {C}",
    f"Check conductivity and temperature {C}",
    f"Test the alarms and the pressure holding tests {C}",
    f"Verify pH {C}",
    f"Test the power failure alarm {E}",
    f"Final checks before the machine returns to use {C}",
)
K2008_ANNUAL_NEW = _t(
    f"Rebuild or replace the diaphragm pumps (UF, acid, bicarbonate) {M}",
    f"Check the heater element {E}",
    f"Check the inlet water pressure regulator {M}",
    f"Check deaeration, loading and flow relief pressure {H}",
    f"Check the concentrate and bicarbonate pumps {H}",
    f"Check the volt high/low detection {E}",
    f"Check the blood leak detector and dimness {C}",
    f"Calibrate arterial, venous and transmembrane pressure {C}",
    f"Check dialysate flow and the heparin pump {C}",
    f"Check the blood pump {M}",
    f"Do the rinse checks {H}",
    f"Replace the backup battery if due and test the blood pressure module {E}",
)
K2008K_D_NEW = _t(
    f"Replace the deaeration motor brushes (every 8000 hours) {E}",
)
T2008_D_NEW = _t(
    f"Rebuild the UF, acid and bicarbonate pumps (2 years or 8000 hours) {M}",
    f"Inspect the dialysate lines (every 8000 hours) {H}",
    f"Replace the deaeration motor brushes (every 8000 hours) {E}",
)

# ---------------- Fresenius 4008 S (A, B, C: assumption; D: technical safety check and maintenance measures)
S4008_A = _t(
    f"Replace the filters and O-rings {M}",
    f"Look for leaks in the hydraulic circuit {H}",
    f"Check conductivity and temperature {C}",
    f"Check the blood leak and air detectors {C}",
    f"Test the alarms {C}",
    f"Measure electrical safety {E}",
)
S4008_B_NEW = _t(
    f"Replace the inlet and pre-pump filters {M}",
    f"Check the valves and the pressure holding test {H}",
    f"Check the blood pump and the heparin pump {M}",
    f"Calibrate the pressure sensors {C}",
)
S4008_C_NEW = _t(
    f"Replace the yearly wear parts (valve seals, tubing) {M}",
    f"Do a full calibration of flow, UF accuracy, temperature and conductivity {C}",
    f"Test the backup battery and the power failure alarm {E}",
)
S4008_D_NEW = _t(
    f"Do the technical safety check listed in the technical manual {E}",
    f"Do the maintenance measures and replace the listed wear parts (filter inserts, tubing, seals) {M}",
    f"Replace the backup battery if due {E}",
    f"Enter the result in the medical device register {C}",
)

# ---------------- B. Braun Dialog+
DLG_12 = _t(
    f"Check the disinfection history {H}",
    f"Inspect the machine inside and outside: filters, valves, piston pumps, Luer-Lock connectors {M}",
    f"Replace the kit parts: O-rings, tubing and filters {M}",
    f"Replace the gaskets, tubes and Y-piece of the bicarbonate cartridge holder {M}",
    f"Replace the HDF-online filter and the hydrophobic filter if fitted {M}",
    f"Do the hydraulic pressure loss test and compare the pressure sensors {H}",
    f"Test the blood leak detector and the air detector {C}",
    f"Check the blood pumps, the clamps and the blood pressure sensor zero {M}",
    f"Measure electrical safety: earth resistance and leakage currents {E}",
    f"Run the self-test and check UF accuracy, temperature, conductivity, heparin pump and backup battery {C}",
    f"Reset the maintenance counter {C}",
)
DLG_24_NEW = _t(
    f"Replace life-limited parts that are due: balancing chamber membrane, flow pumps, blood pump roller, emergency battery {M}",
)

# ---------------- Nipro Surdial X (general assumption)
SRD_24 = _t(
    f"Inspect the machine inside and outside and look for leaks {M}",
    f"Replace the filters, O-rings and seals {M}",
    f"Check dialysate pressure, conductivity and temperature {C}",
    f"Check the blood pump and the air and blood leak detectors {C}",
    f"Test the alarms {C}",
    f"Measure electrical safety {E}",
    f"Record the safety check result {C}",
)


def _find():
    d = {}
    d[("2008K", "A")] = K2008_QUARTERLY
    d[("2008K", "C")] = K2008_ANNUAL_NEW + K2008_QUARTERLY
    d[("2008K", "D")] = K2008K_D_NEW + d[("2008K", "C")]
    for p in ("2008-6A", "2008T"):
        d[(p, "B")] = K2008_6MONTH
        d[(p, "C")] = K2008_ANNUAL_NEW + K2008_6MONTH
    d[("2008T", "D")] = T2008_D_NEW + d[("2008T", "C")]
    d[("4008S", "A")] = S4008_A
    d[("4008S", "B")] = S4008_B_NEW + S4008_A
    d[("4008S", "C")] = S4008_C_NEW + d[("4008S", "B")]
    d[("4008S", "D")] = S4008_D_NEW + d[("4008S", "C")]
    d[("DLG-12", "C")] = DLG_12
    d[("DLG-24", "D")] = DLG_24_NEW + DLG_12
    d[("SRD-24", "D")] = SRD_24
    return d


TASKS = {k: "; ".join(v) for k, v in _find().items()}
