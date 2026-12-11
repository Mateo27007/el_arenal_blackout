
# -*- coding: utf-8 -*-
"""
Heatmaps of own consumption and self-sufficiency
from bilan_KPI_global.csv.

X-axis: PV nominal power [kWp]
Y-axis: Battery nominal capacity [kWh]

Usage:
    python plot_bilan.py
    python plot_bilan.py --noshow
"""

import sys
from pathlib import Path

import matplotlib
if "--noshow" in sys.argv:
    matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# ---- Configuration ------------------------------------------------------------

CSV_FILE = Path(__file__).parent / "bilan_KPI_global.csv"
OUTPUT_DIR = Path(__file__).parent / "results"
OUTPUT_DIR.mkdir(exist_ok=True)

# ---- Load data -----------------------------------------------------------------

df = pd.read_csv(CSV_FILE, sep=";")

numeric_cols = [
    "PV_nominal_power_kWp",
    "Battery_nominal_kWh",
    "Battery_usable_kWh",
    "Own_Consumption_pct",
    "Self_Sufficiency_pct"
]

for col in numeric_cols:
    df[col] = pd.to_numeric(df[col], errors="coerce")

print(f"Loaded {len(df)} runs from {CSV_FILE.name}")

# ---- Create pivot tables -------------------------------------------------------

# Rows = battery capacity
# Columns = PV nominal power

own = df.pivot_table(
    index="Battery_nominal_kWh",
    columns="PV_nominal_power_kWp",
    values="Own_Consumption_pct",
    aggfunc="mean"
)

self_suff = df.pivot_table(
    index="Battery_nominal_kWh",
    columns="PV_nominal_power_kWp",
    values="Self_Sufficiency_pct",
    aggfunc="mean"
)

# Ensure both plots use the same axes
own = own.sort_index().sort_index(axis=1)
self_suff = self_suff.reindex(
    index=own.index,
    columns=own.columns
)

# ---- Plot heatmaps -------------------------------------------------------------

fig, axes = plt.subplots(
    1, 2,
    figsize=(15, 7),
    sharey=True
)

plots = [
    (own, "Own consumption [%]", "YlOrRd"),
    (self_suff, "Self-sufficiency [%]", "YlGnBu")
]

for ax, (data, title, cmap) in zip(axes, plots):

    im = ax.imshow(
        data.values,
        origin="lower",
        aspect="auto",
        cmap=cmap,
        vmin=0,
        vmax=100
    )

    # Axis labels
    ax.set_xticks(range(len(data.columns)))
    ax.set_xticklabels([f"{x:g}" for x in data.columns])

    ax.set_yticks(range(len(data.index)))
    ax.set_yticklabels([f"{y:g}" for y in data.index])

    ax.set_xlabel("PV nominal power [kWp]")
    ax.set_title(title, fontsize=13)

    # Annotate cells
    for (i, j), value in np.ndenumerate(data.values):
        if np.isfinite(value):
            ax.text(
                j, i,
                f"{value:.1f}",
                ha="center",
                va="center",
                fontsize=8,
                color="black" if value < 65 else "white"
            )

    # Colorbar
    cbar = fig.colorbar(im, ax=ax)
    cbar.set_label("Percentage [%]")

axes[0].set_ylabel("Battery nominal capacity [kWh]")

fig.suptitle(
    "PV + Battery system performance",
    fontsize=15,
    fontweight="bold"
)

fig.tight_layout()

# ---- Save ----------------------------------------------------------------------

output_file = OUTPUT_DIR / "bilan_KPI_heatmaps.png"

fig.savefig(
    output_file,
    dpi=200,
    bbox_inches="tight"
)

print(f"Saved heatmaps to {output_file}")

if "--noshow" not in sys.argv:
    plt.show()
