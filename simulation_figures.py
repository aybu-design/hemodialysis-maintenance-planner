# -*- coding: utf-8 -*-
"""Simulation video (2025-2028) for the report figures and screen recording.

    python simulation_figures.py            # PNG figures + simulation_video.mp4
    python simulation_figures.py --no-video"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np
import pandas as pd
from matplotlib.colors import ListedColormap
from matplotlib.patches import Patch

import maintenance_planner as bp
import simulation as sim

FOLDER = Path(__file__).resolve().parent
COLOR_TIER = {"A": "#a9cdf2", "B": "#6aa7e8", "C": "#257de0", "D": "#123f78"}   # single color, light to dark
COLOR_MECH, COLOR_ELEC = "#257de0", "#f47230"
TEXT, SECONDARY, GRID, PAST_BASE = "#191919", "#666666", "#e3e3e3", "#f2f2f2"
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.edgecolor": "#999999",
                     "axes.spines.top": False, "axes.spines.right": False, "axes.labelcolor": TEXT,
                     "xtick.color": SECONDARY, "ytick.color": SECONDARY, "text.color": TEXT})


def _label_month(m: str) -> str:
    return f"{m[5:]}/{m[2:4]}"


def _axis_month(ax, month_listing, step=3):
    idx = list(range(0, len(month_listing), step))
    ax.set_xticks(idx)
    ax.set_xticklabels([_label_month(month_listing[i]) for i in idx], fontsize=8)


def _period_base(ax, n_past, n):
    ax.axvspan(-0.5, n_past - 0.5, color=PAST_BASE, zorder=0)
    ax.axvline(n_past - 0.5, color="#999999", lw=1, ls=(0, (4, 3)), zorder=1)


def figure_monthly(s, n_past, file):
    a = s["monthly"]
    x = np.arange(len(a))
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(10, 6.4), sharex=True, gridspec_kw={"height_ratios": [1.1, 1]})
    for ax in (ax1, ax2):
        _period_base(ax, n_past, len(a))
    lower = np.zeros(len(a))
    for k in sim.TIERS:
        ax1.bar(x, a[k], bottom=lower, color=COLOR_TIER[k], width=0.82, label=f"Tier {k}", zorder=2,
                edgecolor="white", linewidth=0.6)
        lower += a[k].to_numpy()
    ax1.set_ylabel("Monthly maintenance count")
    ax1.yaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax1.yaxis.grid(True, color=GRID, zorder=0)
    ax1.set_ylim(0, a["total"].max() * 1.22)
    ax1.legend(handles=[Patch(color=COLOR_TIER[k], label=f"Tier {k}") for k in sim.TIERS], ncol=4,
               frameon=False, loc="lower left", bbox_to_anchor=(0, 1.0), fontsize=9)
    ax1.text(n_past / 2 - 0.5, ax1.get_ylim()[1] * 0.95, "PAST (2025-2026, records)", ha="center", color=SECONDARY, fontsize=9)
    ax1.text(n_past + (len(a) - n_past) / 2 - 0.5, ax1.get_ylim()[1] * 0.95, "FUTURE (2027-2028, plan)",
             ha="center", color=SECONDARY, fontsize=9)
    ax2.plot(x, a["mech_utilization"] * 100, color=COLOR_MECH, lw=2, zorder=3)
    ax2.plot(x, a["elec_utilization"] * 100, color=COLOR_ELEC, lw=2, zorder=3)
    ax2.axhline(100, color="#b00020", lw=1, ls=(0, (2, 2)), zorder=2)
    ax2.text(len(a) - 0.4, 101.5, "Capacity limit (100%)", ha="right", color="#b00020", fontsize=8)
    ax2.text(0.2, 6, "Mechanical", color=COLOR_MECH, fontsize=9, fontweight="bold")
    ax2.text(5.5, 6, "Electronic", color="#c4511b", fontsize=9, fontweight="bold")
    ax2.set_ylim(0, 112)
    ax2.set_ylabel("Technician utilization (%)")
    ax2.yaxis.grid(True, color=GRID, zorder=0)
    _axis_month(ax2, list(a["month"]))
    fig.tight_layout()
    fig.savefig(file, dpi=170)
    plt.close(fig)


def figure_isi(data, s, n_past, file):
    m = s["matrix"]
    code_order = sorted(m.index, key=lambda k: (data.device.loc[k, "center"], data.device.loc[k, "model"], k))
    z = m.loc[code_order].to_numpy()
    cm = ListedColormap(["#ffffff", *[COLOR_TIER[k] for k in sim.TIERS]])
    fig, ax = plt.subplots(figsize=(10, 8.2))
    ax.imshow(z, aspect="auto", cmap=cm, vmin=0, vmax=4, interpolation="nearest")
    ax.axvline(n_past - 0.5, color="#b00020", lw=1.4, ls=(0, (4, 3)))
    ax.text(n_past - 0.8, -1.4, "reference date 31.12.2026", ha="right", color="#b00020", fontsize=8)
    month_listing = list(m.columns)
    _axis_month(ax, month_listing)
    centers = [data.device.loc[k, "center"] for k in code_order]
    limit = [i for i in range(1, len(centers)) if centers[i] != centers[i - 1]]
    for i in limit:
        ax.axhline(i - 0.5, color="#555555", lw=0.8)
    mid = np.mean([0, *limit, len(centers)][0:2])
    uc = [0, *limit, len(centers)]
    ax.set_yticks([(uc[i] + uc[i + 1] - 1) / 2 for i in range(len(uc) - 1)])
    ax.set_yticklabels([f"Center {centers[uc[i]]}" for i in range(len(uc) - 1)], fontsize=9)
    ax.set_xlabel("Month")
    ax.spines[:].set_visible(False)
    ax.legend(handles=[Patch(facecolor=COLOR_TIER[k], label=f"Tier {k}") for k in sim.TIERS],
              ncol=4, frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.1))
    ax.set_title("")
    fig.tight_layout()
    fig.savefig(file, dpi=170)
    plt.close(fig)


def figure_scenario(kars, file):
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(10, 3.8))
    x = np.arange(len(kars))
    a1.bar(x - 0.2, kars["max_mech_utilization"] * 100, width=0.4, color=COLOR_MECH)
    a1.bar(x + 0.2, kars["max_elec_utilization"] * 100, width=0.4, color=COLOR_ELEC)
    a1.axhline(100, color="#b00020", lw=1, ls=(0, (2, 2)))
    a1.set_xticks(x)
    a1.set_xticklabels(kars["scenario"])
    a1.set_ylim(0, 115)
    a1.set_ylabel("Highest monthly utilization (%)")
    a1.text(-0.45, 106, "Mechanical", color=COLOR_MECH, fontsize=9, fontweight="bold")
    a1.text(0.55, 106, "Electronic", color="#c4511b", fontsize=9, fontweight="bold")
    a1.yaxis.grid(True, color=GRID)
    a1.set_axisbelow(True)
    a2.bar(x, kars["cost_tl"] / 1e6, color=COLOR_TIER["C"], width=0.55)
    for i, v in enumerate(kars["cost_tl"] / 1e6):
        a2.text(i, v + 0.05, f"{v:.2f}".replace(".", ","), ha="center", fontsize=9)
    a2.set_xticks(x)
    a2.set_xticklabels(kars["scenario"])
    a2.set_ylim(0, kars["cost_tl"].max() / 1e6 * 1.15)
    a2.set_ylabel("24-month maintenance cost (million TL)")
    a2.yaxis.grid(True, color=GRID)
    a2.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(file, dpi=170)
    plt.close(fig)


# ------------------------------------------------------------------------------ video
def _frame(data, s, n_past, i, code_order, z_exact, failure=None):
    a, month_listing = s["monthly"], list(s["monthly"]["month"])
    n = len(a)
    fig = plt.figure(figsize=(12.8, 7.2), dpi=100)
    gs = fig.add_gridspec(3, 2, width_ratios=[1.05, 1], height_ratios=[0.01, 1, 1], hspace=0.42, wspace=0.18,
                          left=0.06, right=0.97, top=0.78, bottom=0.07)
    period = a["period"].iloc[i]
    fig.text(0.06, 0.945, f"Hemodialysis device maintenance simulation  |  {month_listing[i][5:]}.{month_listing[i][:4]}", fontsize=17,
             fontweight="bold", va="center")
    fig.text(0.06, 0.903, "Example case: the data is synthetic, not real hospital data", fontsize=9, color=SECONDARY, va="center")
    elapsed = a.iloc[: i + 1]
    kpi = [("Period", "PAST (records)" if period.startswith("Past") else "FUTURE (plan)"),
           ("Maintenance this month", f"{int(a['total'].iloc[i])}"),
           ("Total maintenance", f"{int(elapsed['total'].sum())}"),
           ("Cumulative cost", f"{elapsed['cost_tl'].sum() / 1e6:.2f} milyon TL".replace(".", ",")),
           ("Mechanical utilization", f"%{a['mech_utilization'].iloc[i] * 100:.0f}"),
           ("Electronic utilization", f"%{a['elec_utilization'].iloc[i] * 100:.0f}")]
    for j, (b, d) in enumerate(kpi):
        xk = 0.06 + j * 0.155
        fig.text(xk, 0.862, b, fontsize=8.5, color=SECONDARY, va="center")
        color = "#b00020" if (b.startswith("Electronic") or b.startswith("Mechanical")) and float(d[1:]) >= 95 else TEXT
        fig.text(xk, 0.825, d, fontsize=13, fontweight="bold", color=color, va="center")
    # heat map (so far)
    ax = fig.add_subplot(gs[1:, 0])
    cm = ListedColormap(["#ffffff", *[COLOR_TIER[k] for k in sim.TIERS]])
    z = np.full_like(z_exact, 0, dtype=float)
    z[:, : i + 1] = z_exact[:, : i + 1]
    maske = np.ma.masked_where(np.broadcast_to(np.arange(n)[None, :] > i, z.shape), z)
    ax.imshow(np.full_like(z_exact, 0), aspect="auto", cmap=ListedColormap(["#f7f7f7"]), vmin=0, vmax=1)
    ax.imshow(maske, aspect="auto", cmap=cm, vmin=0, vmax=4, interpolation="nearest")
    ax.axvline(i, color="#b00020", lw=1.6)
    ax.axvline(n_past - 0.5, color="#555555", lw=1, ls=(0, (4, 3)))
    if failure is not None and len(failure):                     # optional: simulated failure markers (cross)
        row = {k: j for j, k in enumerate(code_order)}
        month_idx = {m: j for j, m in enumerate(month_listing)}
        xs, ys = [], []
        for r in failure.itertuples():
            j = month_idx.get(r.month)
            if j is not None and j <= i and r.code in row:
                xs.append(j)
                ys.append(row[r.code])
        ax.scatter(xs, ys, marker="x", s=18, color="#191919", linewidths=1.3, zorder=6)
    _axis_month(ax, month_listing, 6)
    centers = [data.device.loc[k, "center"] for k in code_order]
    uc = [0, *[j for j in range(1, len(centers)) if centers[j] != centers[j - 1]], len(centers)]
    for u in uc[1:-1]:
        ax.axhline(u - 0.5, color="#555555", lw=0.8)
    ax.set_yticks([(uc[j] + uc[j + 1] - 1) / 2 for j in range(len(uc) - 1)])
    ax.set_yticklabels([f"Center {centers[uc[j]]}" for j in range(len(uc) - 1)], fontsize=8)
    ax.set_title("Device × month maintenance calendar (70 devices)" + ("  |  cross: simulated failure" if failure is not None else ""),
                 fontsize=10, loc="left")
    ax.spines[:].set_visible(False)
    ax.legend(handles=[Patch(facecolor=COLOR_TIER[k], label=k) for k in sim.TIERS], ncol=4, frameon=False,
              loc="lower center", bbox_to_anchor=(0.5, -0.13), fontsize=8, title="Tier", title_fontsize=8)
    # monthly maintenance count
    ax1 = fig.add_subplot(gs[1, 1])
    _period_base(ax1, n_past, n)
    x = np.arange(n)
    lower = np.zeros(n)
    for k in sim.TIERS:
        v = a[k].to_numpy().astype(float).copy()
        v[i + 1:] = 0
        ax1.bar(x, v, bottom=lower, color=COLOR_TIER[k], width=0.82, edgecolor="white", linewidth=0.5, zorder=2)
        lower += v
    ax1.axvline(i, color="#b00020", lw=1.2, zorder=3)
    ax1.set_xlim(-0.5, n - 0.5)
    ax1.set_ylim(0, a["total"].max() * 1.15)
    ax1.set_ylabel("Maintenance count", fontsize=9)
    ax1.set_title("Monthly maintenance count", fontsize=10, loc="left")
    _axis_month(ax1, month_listing, 6)
    ax1.yaxis.grid(True, color=GRID, zorder=0)
    # doluluk
    ax2 = fig.add_subplot(gs[2, 1])
    _period_base(ax2, n_past, n)
    ax2.plot(x[: i + 1], a["mech_utilization"].iloc[: i + 1] * 100, color=COLOR_MECH, lw=2, zorder=3)
    ax2.plot(x[: i + 1], a["elec_utilization"].iloc[: i + 1] * 100, color=COLOR_ELEC, lw=2, zorder=3)
    ax2.axhline(100, color="#b00020", lw=1, ls=(0, (2, 2)))
    ax2.axvline(i, color="#b00020", lw=1.2, zorder=3)
    ax2.text(n - 0.6, 102, "capacity limit", ha="right", color="#b00020", fontsize=8)
    ax2.text(0.2, 6, "Mechanical", color=COLOR_MECH, fontsize=9, fontweight="bold")
    ax2.text(7, 6, "Electronic", color="#c4511b", fontsize=9, fontweight="bold")
    ax2.set_xlim(-0.5, n - 0.5)
    ax2.set_ylim(0, 115)
    ax2.set_ylabel("Utilization (%)", fontsize=9)
    ax2.set_title("Technician capacity utilization", fontsize=10, loc="left")
    _axis_month(ax2, month_listing, 6)
    ax2.yaxis.grid(True, color=GRID, zorder=0)
    fig.canvas.draw()
    frame = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
    plt.close(fig)
    return frame


def video(data, s, n_past, file, fps=2):
    m = s["matrix"]
    code_order = sorted(m.index, key=lambda k: (data.device.loc[k, "center"], data.device.loc[k, "model"], k))
    z_exact = m.loc[code_order].to_numpy()
    n = len(s["monthly"])
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "1280x720",
           "-r", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
           "-pix_fmt", "yuv420p", str(file)]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i in range(n):
        p.stdin.write(_frame(data, s, n_past, i, code_order, z_exact).tobytes())
    last = _frame(data, s, n_past, n - 1, code_order, z_exact).tobytes()
    for _ in range(fps * 3):
        p.stdin.write(last)
    p.stdin.close()
    p.wait()


def main(video_var=True):
    data = bp.Data()
    s = sim.simule_et(data, "S0")
    n_past = int((s["monthly"]["period"].str.startswith("Past")).sum())
    kars = sim.scenario_compare(data)
    figure_monthly(s, n_past, FOLDER / "figure5_monthly_48m.png")
    figure_isi(data, s, n_past, FOLDER / "figure6_device_month_calendar.png")
    figure_scenario(kars, FOLDER / "figure7_scenario_24m.png")
    if video_var:
        video(data, s, n_past, FOLDER / "simulation_video.mp4")
    return s


if __name__ == "__main__":
    main("--video-none" not in sys.argv)
    print("done")
