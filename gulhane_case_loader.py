"""Adds the hospital case (Gülhane Training Hospital, Nephrology) device list to Maintenance_Parameters.xlsx as SEPARATE sheets.

It does not touch the 70-device synthetic fleet (Device, Center, Maintenance_Record sheets).
In the columns, 'statement' and 'estimate' are kept apart; every estimated value is marked until it is verified.
Sources:
  - Hospital device list (photo of an Excel screen), 25.12.2026; serial and asset numbers
    were confirmed by the author on 25.12.2026.
  - Photo of the Annual Periodic Maintenance Form (Nephrology, page 4): model, asset no.
  - Photos of the device labels and rear panels (calibration label, handwritten maintenance note, hour counter).
Staff names and signatures do not appear in any column.
"""
from pathlib import Path
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

FILE = Path(__file__).with_name("Maintenance_Parameters.xlsx")

# (order, serial_no, asset_no)
LISTING = [
    (1, "5SXA6F75", "1020955118"), (2, "1SXA3F1H", "1017979160"), (3, "1SXA3F1J", "1017979161"),
    (4, "1SXA3F1K", "1017979159"), (5, "3SXAQ120", "1008306098"), (6, "3SXAP017", "1009108625"),
    (7, "3SXAQ110", "1008305954"), (8, "3SXAQ103", "1008306099"), (9, "5SXA6F72", "1020955117"),
    (10, "3SXAQ516", "1008305953"), (11, "3SXAQ092", "1008305955"), (12, "5SXA6F66", "1020955116"),
    (13, "5SXA6F6D", "1020955114"), (14, "5SXA6F6S", "1020955115"), (15, "3SXAQ512", "1008305957"),
    (16, "3SXAQ420", "1008305956"), (17, "1V5ARR69", "1007796504"), (18, "1V5ARR13", "1007766845"),
    (19, "1V5ARR09", "1007767086"), (20, "217798", "1011284471"), (21, "1V5ARR20", "1008284678"),
]

# serials on page 4 of the 2026 annual form and the model name on the form
ON_FORM = {
    "3SXAQ120": "4008 S Classic", "3SXAQ420": "4008 S Classic", "3SXAQ512": "4008 S Classic",
    "3SXAQ516": "4008 S Classic", "1V5ARR69": "4008 B", "1V5ARR13": "4008 B", "1V5ARR09": "4008 B",
    "1SXA3F1H": "4008 S", "1SXA3F1J": "4008 S", "1SXA3F1K": "4008 S",
    "5SXA6F66": "V10 - 4008S", "5SXA6F6D": "V10 - 4008S", "5SXA6F6S": "V10 - 4008S",
    "5SXA6F72": "V10 - 4008S", "5SXA6F75": "V10 - 4008S",
}
FORM_NOTE = "yes (page 4); 2026 annual check April 2026 (confirmed by the author; the technician also said April)"
FORM_NONE = "not on this page (may be on another page)"

# Observed from the labels on the devices (only the two devices with photos)
LABEL = {
    "5SXA6F75": dict(calibration_label="04/2026 (next 04/2027)", maintenance="11.12.2026",
                     status="'1' label on the device; the plate says 2026 as year of manufacture"),
    "3SXAQ512": dict(calibration_label="02/2026 (next 02/2027)", maintenance="18.11.2026",
                     status="'15 YEDEK' (spare) label on the device (spare device); the patient line is connected in the photo"),
}

def group(serial):
    for prefix in ("3SXAQ", "3SXAP", "1SXA3F", "5SXA6F", "1V5ARR"):
        if serial.startswith(prefix):
            return {"3SXAQ": "3SXAQ/3SXAP", "3SXAP": "3SXAQ/3SXAP"}.get(prefix, prefix)
    return "217798 (Dialog)"

INFO = {
    "3SXAQ/3SXAP": dict(
        year=2013, confidence="medium", year_basis="Statement: more than half are from 2013. Mapping with the serial group not verified"),
    "1SXA3F": dict(
        year=2022, confidence="medium", year_basis="Statement: 3 devices arrived in 2022. Matched with a serial group of 3 devices and consecutive asset numbers (159-161); not verified"),
    "5SXA6F": dict(
        year=2026, confidence="medium", year_basis="Statement: 5 devices arrived in 2026. Matched with a serial group of 5 devices and consecutive asset numbers (114-118); the plate of 5SXA6F75 says 2026"),
    "1V5ARR": dict(
        year=2013, confidence="low", year_basis="By elimination: 21 - 3 (2022) - 5 (2026) = 13 devices from 2013; group mapping not verified"),
    "217798 (Dialog)": dict(
        year=2013, confidence="low", year_basis="By elimination (see 1V5ARR); not verified"),
}


def model_info(serial, g):
    """Returns (brand_model, basis)."""
    if serial in ON_FORM:
        m = ON_FORM[serial]
        name = "Fresenius " + m
        return name, "Written with this model name in the 2026 annual maintenance form (page 4)"
    if g == "3SXAQ/3SXAP":
        return "Fresenius 4008 S", "The device of this series that is not on the form; the 6-month check form says 4008 S. It may be a 4008 S Classic, not verified"
    if g == "1V5ARR":
        return "Fresenius 4008 B", "Not on the form. The three devices with the same serial prefix are 4008 B on the form; estimated from this, not verified"
    return "B. Braun Dialog+", "Written as 'Dialog' in the hospital's 6-month check form"

SOURCE = "Hospital device list (photo of an Excel screen) 25.12.2026; 2026 annual maintenance form page 4 and device photos"

def style_title(ws, widths):
    ince = Side(style="thin", color="BBBBBB")
    for c in ws[1]:
        c.font = Font(name="Arial", bold=True, size=10)
        c.fill = PatternFill("solid", fgColor="D9E1F2")
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = Border(bottom=ince)
    for i, w in enumerate(widths):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    ws.freeze_panes = "A2"

SOURCE_INTERVIEW = "Biomedical technician, personal interview (December 2026)"

# (subject, statement, confidence, how it will be used)
STATEMENT = [
    ("Device count", "The nephrology hemodialysis unit has 21-22 devices; the number generally stays at 22", "verbal", "Fleet size"),
    ("Device model", "All devices of the unit are 4008 S and 4008 B", "verbal; consistent with the form and labels", "Model layer"),
    ("Intensive care devices", "The intensive care unit has different devices: multiFiltrate 9, multiFiltrate Pro 4 (13 in total); not included in the study", "verbal", "Out-of-scope note"),
    ("Device flow", "3 devices arrived in 2022 (3 devices were written off). 5 new devices arrived in 2026; at the same time 5 devices went to smaller hospitals in Sinop", "verbal", "Replacement and transfer scenario"),
    ("Write-off (HEK) practice", "A written-off (HEK) device is not kept on the list; its parts are removed and sent to the accounting office. There are no written-off devices on the list", "verbal", "Scope of the list"),
    ("Usage intensity", "Standard 2 patients per device in an 8-hour shift; the daily patient count varies between 23 and 40; in an emergency even a 3rd shift may not be enough", "verbal", "Load and capacity"),
    ("Operating time", "About 240 patient hours per device per month; about 300 hours with disinfection and preparation", "verbal", "About 3,600 hours per year for the hour trigger"),
    ("Hour counter", "The rear panel of the device has a mechanical counter that cannot be read from the menu. About 26,757 hours were read on one device", "counter photo + verbal", "Real hours example"),
    ("Annual in-house maintenance", "Generally in December; it can also start in October. 4-5 hours per device on average; a detailed maintenance can take 2 days on one device. It is finished within a few days, not spread over the year", "verbal; consistent with the labels on the devices (18.11.2026, 11.12.2026)", "Hospital rule layer"),
    ("Calibration", "Once a year, generally in February; in April for newly arrived devices. A separate team does the calibration and the record is digital. If a device is busy the team returns after 15-20 days", "verbal; consistent with the green labels", "Hospital rule layer"),
    ("Physical and functional check", "Physical and functional checks are ticked on the annual periodic maintenance form. In 2024 all 4008 devices were done on 2 April and 8 October (every 6 months). In the nephrology hospital plan April: 2024, 2025 and 2026 (average)", "verbal; the 2025 records are not available", "Hospital rule layer"),
    ("Spare device", "There is a single spare device; it replaces the device taken into maintenance. Without a spare the shift schedule is adjusted", "verbal; the '15 YEDEK' (spare) label on the device", "Capacity analysis"),
    ("Failure count", "About 70 in the last year (over 70); over 50 the year before, fewer because 5 new devices arrived", "verbal, not checked against records", "Corrective maintenance load"),
    ("Most frequently failing parts", "Places the user touches: blood pump cover, blood pump, air detector cover, bakelite and plastic parts. Over time, the seals", "verbal", "Part class and price mapping"),
    ("Parts and prices", "700-800 parts per device; prices from 2 € to over 3,000 € (earlier interview). A 4008 S Classic price list is available (ECE, page 2/8)", "verbal + price list", "Cost parameter"),
    ("Manufacturer maintenance manual", "The 'Maintenance' section of the user manual only refers to the technical manual and gives no interval", "photo of the manual", "Manufacturer intervals remain from internet sources"),
    ("Record keeping", "Maintenance is recorded on a dated label on the device (stamp and signature); the annual form is filed; there is no consolidated list of maintenance dates yet; the 2025 forms are in another unit", "verbal", "The real maintenance dates cannot be found"),
]

def statement_page(wb):
    if "Gulhane_Statement" in wb.sheetnames:
        del wb["Gulhane_Statement"]
    ws = wb.create_sheet("Gulhane_Statement")
    ws.append(["subject", "statement", "confidence", "usage", "source"])
    for k, b, g, u in STATEMENT:
        ws.append([k, b, g, u, SOURCE_INTERVIEW])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    style_title(ws, [26, 90, 34, 34, 34])


# sample items from the 4008 S (Classic) price list (ECE Medical Products and Systems, page 2/8)
# (code, name, group, price €). The full list is in the file obtained from the hospital; a sample is chosen here.
PART = [
    ("6707451", "BLOOD PUMP MODULE ARTERIAL 4008", "pump", 1653.13),
    ("6707461", "BLOOD PUMP MODULE SN W. 20PIN CABLE 4008", "pump", 1587.00),
    ("6715481", "HOUSING WITH BOGIE 4008B/S", "body", 1418.38),
    ("6718071", "BALANCE CHAMBER COMPLETE 4008", "hydraulic", 1248.18),
    ("6717121", "P.C.B. LP 649 DISPLAY BOARD 4008B", "electronic", 661.91),
    ("6704301", "P.C.B. LP 632, CPU 2 (SW < 3.0) 4008", "electronic", 586.26),
    ("6707061", "ULTRAFILTRATION PUMP COMPLETE 4008", "pump", 471.07),
    ("6707051", "AIR SEPARATION PUMP COMPLETE 4008", "pump", 353.65),
    ("6712371", "HEATER BLOCK 4008", "hydraulic", 340.41),
    ("6517881", "BLOOD LEAK DETECTOR 4008/5008/S", "sensor", 330.95),
    ("6525681", "RINSE CHAMBER COMPLETE 4008", "hydraulic", 126.91),
    ("6502341", "COMPENSATION VESSEL F.SN BLOOD PUMP 4008", "pump", 78.90),
    ("6717251", "FRONT FOIL FOR BLOOD PUMP 4008", "pump", 17.50),
    ("6520291", "SEAL PISTON F.RINSE CHAMBER (VP 10)4008", "seal", 8.04),
    ("6467281", "FILTER 7,0/7,0MM 4008 (PACK.UNIT 10)", "filter", 6.81),
    ("6711871", "FLAT SEAL FOR HEATER ROD 4008 /VPE10)", "seal", 2.10),
    ("6715771", "FILTER FOR FAN 4008/5008S", "filter", 1.38),
    ("6700371", "O-RING 12.37X2.62", "seal", 0.48),
]
# Price band summary of the whole list (63 items); 1 piece per item. For 6502341 the 78.90 in the photo was used.
BAND = [("< 10 €", 24, 82.73), ("10 - 99,99 €", 20, 860.98), ("100 - 499,99 €", 13, 3485.01), ("500 € and above", 6, 7154.86)]

def part_page(wb):
    if "Spare_Part_Example" in wb.sheetnames:
        del wb["Spare_Part_Example"]
    ws = wb.create_sheet("Spare_Part_Example")
    ws.append(["code", "name", "group", "price_eur", "source"])
    for code, name, g, f in PART:
        ws.append([code, name, g, f, "ECE 4008 S (Classic) price list, page 2/8; photo obtained from the hospital (December 2026)"])
    n = len(PART)
    ws.append([])
    ws.append(["Price band summary (63 items, 1 piece each)", "item", "total_eur", "pay", None])
    first = ws.max_row + 1
    for name, count, amount in BAND:
        ws.append([name, count, amount, None, None])
    last = ws.max_row
    ws.append(["Total", f"=SUM(B{first}:B{last})", f"=SUM(C{first}:C{last})", None, None])
    top = ws.max_row
    for r in range(first, last + 1):
        ws[f"D{r}"] = f"=C{r}/$C${top}"; ws[f"D{r}"].number_format = "0%"
    ws.append([])
    ws.append(["Note: Item names are as in the price list (English). For 6502341 the 78.90 in the photo was entered; the Excel file shows 78.96. A check was advised for a few prices such as 586.26 and 126.91. The item count and amounts belong only to page 2 of the price list (the list has 8 pages). Prices are list prices in euros; they are not what the hospital pays. The full list is not in this file."])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in range(2, n + 2):
        ws[f"D{r}"].number_format = "#,##0.00"
    for r in range(first, top + 1):
        ws[f"C{r}"].number_format = "#,##0.00"
    style_title(ws, [34, 46, 14, 12, 60])


def cycle_page(wb):
    """Hospital cycles and part cost parameters (single source: tracking.py and parts_model.py)."""
    import tracking, parts_model as pm
    for name in ("Gulhane_Cycle", "Part_Parameter"):
        if name in wb.sheetnames:
            del wb[name]
    ws = wb.create_sheet("Gulhane_Cycle")
    ws.append(["task", "layer", "period", "month", "duration_hours_device", "performed_by", "basis", "validation"])
    for g in tracking.CYCLE:
        ws.append([g["task"], g["layer"], g["period"], g["month"], g["duration_hours"], g["performed_by"], g["basis"],
                   "assumption (no 4008 S intermediate tier interval was found)" if "assumption" in g["layer"] else "technician statement, not verified against records"
                   if g["layer"].startswith(("hospital", "routine (operator)")) else "source document"])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    style_title(ws, [44, 22, 14, 12, 16, 24, 70, 44])

    pw = wb.create_sheet("Part_Parameter")
    pw.append(["parameter", "value", "description"])
    pw.append(["Exchange rate (EUR/TL)", pm.FX_RATE, "CBRT indicative selling exchange rate, 24.12.2026 (via Foreks); can be changed in the interface"])
    pw.append(["Labor wage (TL/labor hour)", pm.LABOR_WAGE, "Assumption"])
    pw.append([])
    pw.append(["band", "weight", "labor_hours", "downtime_hours", "description"])
    for i, b in enumerate(pm.BANDS):
        pw.append([b, pm.WEIGHT[i], pm.LABOR_HOURS[i], pm.DOWNTIME_HOURS[i],
                   "Assumption. The weights are shifted toward cheap parts (parts the user touches, seals) according to the technician's statement"])
    for row in pw.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    style_title(pw, [34, 12, 16, 14, 80])


def main():
    wb = openpyxl.load_workbook(FILE)
    for name in ("Gulhane_Case", "Gulhane_Age_Summary"):
        if name in wb.sheetnames:
            del wb[name]

    ws = wb.create_sheet("Gulhane_Case")
    title = ["order", "category", "device_label", "serial_no", "asset_no", "serial_group", "brand_model",
              "model_basis", "arrival_year_estimate", "age_2026", "estimate_confidence", "year_basis",
              "status", "calibration_label", "manual_maintenance_note", "annual_form_2026", "hour_counter",
              "source", "validation"]
    ws.append(title)
    for order, serial, asset_no in LISTING:
        g = group(serial); b = INFO[g]; e = LABEL.get(serial, {})
        brand, basis = model_info(serial, g)
        r = ws.max_row + 1
        confidence = "high" if serial == "5SXA6F75" else b["confidence"]
        ws.append([order, "dialysis device", f"{order}. Device", serial, asset_no, g, brand, basis, b["year"],
                   f'=IF(I{r}="","",2026-I{r})', confidence, b["year_basis"],
                   e.get("status", "not stated (active / in use / write-off status to be obtained)"),
                   e.get("calibration_label", "unknown"), e.get("maintenance", "unknown"),
                   FORM_NOTE if serial in ON_FORM else FORM_NONE, "unknown", SOURCE,
                   "Serial and asset no. confirmed (25.12.2026); arrival year not verified"
                   + ("" if serial in ON_FORM else "; model could not be verified from the form")])
    # Device that is not on the list but has a rear panel photo
    r = ws.max_row + 1
    ws.append([22, "dialysis device", "Not on the list (counter photo)", "3XKAQ937", None, "3XKAQ", "Fresenius (model not verified)",
               "The rear panel label says Fresenius Medical Care; the front panel/model label is not in the photo", None,
               f'=IF(I{r}="","",2026-I{r})', None, "Arrival year unknown",
               "not on the list; may be the 22nd device of Nephrology (the technician said 22), not verified",
               "unknown", "unknown", "unknown",
               "about 26,757 hours (mechanical counter; read out verbally by the technician, the photo was taken while the last digit was turning)",
               "Photo of the rear panel and hour counter, 25.12.2026; conversation with the technician, December 2026",
               "The serial was written as read from the label (3XKAQ937); which device it corresponds to and its relation to the list are not verified"])
    # Scrapped device
    ws.append([None, "scrapped (written off)", "Single-pump device", "7VCAJC87", "1010970552", None, "Fresenius 4008-S (single pump)",
               "Written in the 2026 annual maintenance form (page 4)", None, None, None, None,
               "Written off (handwritten on the form)", "unknown", "unknown", "has a row on the form, with the note 'written off'",
               "unknown", SOURCE, "Not counted as a dialysis device"])
    ws.append([None, "auxiliary system", "Water treatment system", None, "1016243668", None, "water treatment system",
               None, None, None, None, None, None, None, None, None, None,
               "Hospital device list (photo of an Excel screen) 25.12.2026",
               "Asset no. read from the list; not counted as a dialysis device"])
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10)
            c.alignment = Alignment(wrap_text=True, vertical="top")
    style_title(ws, [6, 14, 18, 12, 13, 16, 20, 42, 12, 9, 12, 52, 36, 22, 14, 40, 22, 40, 44])
    for row in ws.iter_rows(min_row=2, min_col=4, max_col=5):
        for c in row:
            c.number_format = "@"

    oz = wb.create_sheet("Gulhane_Age_Summary")
    oz.append(["item", "value", "description"])
    oz.append(["Dialysis device count (on the list + counter device)", '=COUNTIF(Gulhane_Case!$B$2:$B$30,"dialysis device")',
               "21 devices from the list, 1 device (3XKAQ937) from the counter photo. The technician had said 22 devices in Nephrology; the match is not verified"])
    oz.append(["2013 (estimate)", '=COUNTIF(Gulhane_Case!$I$2:$I$30,2013)', "Statement: more than half are from 2013. The per-device mapping is an estimate"])
    oz.append(["2022 (estimate)", '=COUNTIF(Gulhane_Case!$I$2:$I$30,2022)', "Statement: 3 devices arrived in 2022"])
    oz.append(["2026 (estimate)", '=COUNTIF(Gulhane_Case!$I$2:$I$30,2026)', "Statement: 5 devices arrived in 2026"])
    oz.append(["Average age (2026, estimate)", '=ROUND(AVERAGE(Gulhane_Case!$J$2:$J$30),1)', "Based on the 21 devices with a known arrival year; depends on the arrival year estimates"])
    oz.append(["Share of 13-year-old devices (estimate)", '=B3/(B3+B4+B5)', "Among devices with a known arrival year; to be compared with the 8-year economic life in the replacement analysis"])
    oz.append(["Fresenius 4008 S Classic", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"Fresenius 4008 S Classic")', "4 devices on the form (Emergency Hemodialysis Unit rows)"])
    oz.append(["Fresenius 4008 S", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"Fresenius 4008 S")', "3 devices on the form; the 4 devices of the 3SXAQ/3SXAP group that are not on the form are included by estimate"])
    oz.append(["Fresenius V10 - 4008S", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"Fresenius V10 - 4008S")', "5 devices on the form"])
    oz.append(["Fresenius 4008 B", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"Fresenius 4008 B")', "3 devices on the form; 1V5ARR20 included by estimate"])
    oz.append(["B. Braun Dialog+", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"B. Braun Dialog+")', "One device"])
    oz.append(["Model not verified", '=COUNTIF(Gulhane_Case!$G$2:$G$30,"Fresenius (model not verified)")', "3XKAQ937"])
    oz.append(["Written-off device", '=COUNTIF(Gulhane_Case!$B$2:$B$30,"scrapped (written off)")', "The single-pump 4008-S on the form; not counted"])
    for row in oz.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial", size=10); c.alignment = Alignment(wrap_text=True, vertical="top")
    oz["B7"].number_format = "0%"
    style_title(oz, [44, 12, 80])
    statement_page(wb)
    part_page(wb)
    cycle_page(wb)
    wb.save(FILE)
    print("Added:", ["Gulhane_Case", "Gulhane_Age_Summary", "Gulhane_Statement", "Spare_Part_Example", "Gulhane_Cycle", "Part_Parameter"])

if __name__ == "__main__":
    main()
