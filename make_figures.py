# -*- coding: utf-8 -*-
"""Generates the article figures: example screen output and scenario charts (PNG).
  python make_figures.py
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

import maintenance_planner as bp
import run_scenarios as sc

PLT = {"S0": "#257de0", "S1": "#00b894", "S3": "#f47230", "S4": "#6a4ce2", "S2": "#f2a600"}
TEXT, SECONDARY, GRID = "#191919", "#666666", "#e5e5e5"
plt.rcParams.update({"font.family": "DejaVu Sans", "axes.edgecolor": GRID, "axes.labelcolor": SECONDARY,
                     "xtick.color": SECONDARY, "ytick.color": SECONDARY, "axes.spines.top": False,
                     "axes.spines.right": False})


def screen_output(data, code=None, file="figure2_screen_output.png"):
    if code is None:                      # the first 2008T device at the example case center (M1)
        code = next(k for k, r in data.device.iterrows() if r["model"] == "2008T" and r["center"] == "M1")
    text = bp.card_text(bp.lookup(data, code), data)
    row = text.count("\n") + 1
    fig = plt.figure(figsize=(9.2, 0.128 * row + 0.4))
    fig.patch.set_facecolor("#f7f7f7")
    fig.text(0.02, 0.98, text, family="DejaVu Sans Mono", fontsize=8, va="top", ha="left", color=TEXT)
    fig.savefig(bp.FOLDER / file, dpi=200)
    plt.close(fig)


def utilization_chart(monthly, file="figure4_monthly_utilization.png"):
    fig, ax = plt.subplots(figsize=(8.2, 4.0))
    month = sorted(monthly.month.unique())
    for s in ["S1", "S0", "S3", "S4"]:
        g = monthly[monthly.scenario == s].set_index("month").reindex(month)
        ax.plot(range(len(month)), g.mech_utilization * 100, color=PLT[s], lw=2, marker="o", ms=4, label=s)
    ax.axhline(100, color=SECONDARY, lw=1, ls="--")
    ax.text(len(month) - 1, 101.5, "available capacity (100%)", ha="right", color=SECONDARY, fontsize=8)
    ax.set_xticks(range(len(month)))
    ax.set_xticklabels([a[5:] for a in month])
    ax.set_xlabel("2027, month")
    ax.set_ylabel("Mechanical group utilization (%)")
    ax.set_ylim(0, 112)
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.legend(frameon=False, ncol=4, loc="lower center", fontsize=8)
    fig.tight_layout()
    fig.savefig(bp.FOLDER / file, dpi=200)
    plt.close(fig)


def threshold_chart(summary, file="figure3_first_due_threshold.png"):
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    sen = ["S1", "S2", "S4", "S0", "S3"]
    name = {"S1": "S1 r=3", "S2": "S2 r=4", "S4": "S4 summer r=5", "S0": "S0 base", "S3": "S3 r=6"}
    g = summary.set_index("scenario").loc[sen]
    hours = g.hours_before_filling
    calendar = g.calendar_before_filling + g.equal
    x = range(len(sen))
    ax.bar(x, calendar, color="#257de0", width=0.55, label="calendar threshold filled first")
    ax.bar(x, hours, bottom=calendar, color="#f47230", width=0.55, label="hour threshold filled first")
    ax.set_xticks(list(x))
    ax.set_xticklabels([name[s] for s in sen])
    ax.set_ylabel("Number of maintenances planned in 2027")
    ax.grid(axis="y", color=GRID, lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(bp.FOLDER / file, dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    r = sc.run()
    screen_output(r["data"])
    utilization_chart(r["monthly"])
    threshold_chart(r["summary"])
    print("Figures generated: figure2_screen_output.png, figure3_first_due_threshold.png, figure4_monthly_utilization.png")
