# Hemodialysis Maintenance Planner (Python + Excel)

Maintenance planning tool for hemodialysis machines. The calculations are done in Python. The input data and the results are Excel files.

**Example case notice.** Center M1 is built around the Gülhane Training and Research Hospital. Device counts, models, running hours and maintenance history are synthetic, except the 22-device list of the hospital case, whose service history is also synthetic. Labor hours, durations, costs and capacities are assumptions.

## Installation
    pip install -r requirements.txt
    streamlit run app.py

## Data model: model > variant > profile > family
* **Model:** the device type chosen by the user (for example B. Braun Dialog+, Fresenius 2008K2).
* **Variant:** a model split by software version, serial number range or maintenance program.
* **Profile:** the tier table that a variant follows (key of the `Tier` sheet).
* **Family:** profiles that share one manufacturer schedule (used in the report, not shown in the interface).

To add a model, add rows to `Model` and `Variant`. If a new schedule is needed, add a profile to `Tier` and `Family_Profile`. The code does not change.

Tiers A to D: each tier has a calendar threshold (days) and, for some profiles, an hour threshold. Whichever is reached first applies. A higher tier covers the lower tiers and resets their counters.

## Files
| File | Purpose |
|---|---|
| `Maintenance_Parameters.xlsx` | Input data and parameters (17 sheets). Blue font = input value, yellow fill = assumption |
| `maintenance_planner.py` | Core: tier and date calculation, model/variant resolution, general schedule, replacement decision, capacity ILP, device query |
| `make_data.py` | Generates `Maintenance_Parameters.xlsx` (synthetic example case, fixed seed 42) |
| `gulhane_case_loader.py`, `gulhane_case.py`, `gulhane_data.py` | Add and read the hospital case sheets, build the 22-device fleet |
| `run_scenarios.py` | Scenarios S0 to S4, replacement and capacity analysis, writes `Maintenance_Plan_Results.xlsx` |
| `simulation.py` | 48-month timeline (2 past + 2 future years), writes `Maintenance_Simulation_Results.xlsx` |
| `make_figures.py`, `simulation_figures.py`, `flowcharts.py` | Report figures, simulation video (`simulation_video.mp4`), flowcharts |
| `date_hours.py` | Which tier is due from a date and an hour counter |
| `failure_sim.py` | Random failures (Weibull) on top of the planned maintenance |
| `sim_charts.py`, `parts_model.py`, `patient_routing.py`, `tracking.py`, `task_lists.py` | Charts, spare-part costs, patient routing, tracking list, task lists |
| `animated_charts.py` | Charts that animate in the browser (Play, Stop, Restart, date slider run inside the chart) |
| `app.py` | Streamlit interface (the logic is in `maintenance_planner.py`) |

## Order of use
    python make_data.py                  # data file
    python gulhane_case_loader.py        # hospital case sheets
    python maintenance_planner.py --test
    python run_scenarios.py              # tables 7 to 10
    python simulation.py                 # 48-month timeline
    python make_figures.py && python simulation_figures.py && python flowcharts.py <folder>

## Where the Excel parameters are used in the code
| Excel sheet / parameter | Value | Used in |
|---|---|---|
| `Tier` (calendar and hour thresholds) | per profile | `maintenance_planner.py`, tier and next-due calculation |
| `Parameters.d_counter_limit` | 5 | replacement analysis trigger (`evaluate_replacement`) and interface text |
| `Parameters.age_limit`, `hours_limit` | 10 years, 40,000 h | replacement analysis trigger |
| `Parameters.tolerance_day_w` | 15 days | monthly planning window (`run_plan`) |
| `Parameters.merge_day` | 7 days | merging of nearby maintenances of one device |
| `Parameters.capacity_*_hours_month` | 70 / 30 h | capacity ILP (`solve_capacity`) |
| `Parameters.efficiency_e` | 0.85 | usable share of the capacity |
| `Parameters.session_week`, `hours_session` | 3, 5 | daily use in hours (u = 52·3·5·r/365) |
| `Parameters.new_device_price` and cost rows | 574,000 TL ... | replacement cost comparison (E and Y) |
| `Scenario` | S0 to S4 | `run_scenarios.py`, interface scenario selector |

## Method (short)
* For each tier the calendar date is `last + T_k` and the hour date is `last + (H_k − (c − h))/u`. The earlier one applies; on a tie the higher tier applies.
* Replacement analysis opens when the D counter reaches 5, the age reaches 10 years or the hours reach 40,000. Replacement is recommended when E > Y.
* Capacity ILP: max Σ x_j subject to Σ a_ij x_j ≤ e·b_i and AS_j ≤ x_j ≤ US_j. If the mandatory lower bounds exceed the capacity, a capacity gap is reported and the rest moves to the next month.

## Interface pages
Left menu: the Gülhane group (22 real devices) and the example fleet group (70 devices).
1. Device lookup: next maintenance and work order, A to D tier table, 2 past years of records and 2 future years of plan, completion and failure entries.
2. Simulation: 2025 to 2028 timeline, Play and Stop, monthly labor hours and cumulative cost, single-device view.
3. Maintenance tracking: overdue, this week, upcoming, planned; replacement analysis.
4. Patient routing (Gülhane): patient placement while a device is in maintenance.
5. Due-date calculator (example fleet): tier and date for a device that is not in the data.

## Privacy note
The `Gulhane_Case` sheet holds device serial and asset numbers. Decide whether to remove these columns before sharing the Excel file.
