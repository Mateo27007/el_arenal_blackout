
# -*- coding: utf-8 -*-
"""
Standalone PV + Battery KPI plots.

Input:
    bilan_KPI_global.csv

Output:
    results/bilan_KPI_heatmaps.png
    results/bilan_KPI_pareto.png

Run:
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


# ---------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------

BASE_DIR = Path(__file__).parent
CSV_FILE = BASE_DIR / "bilan_KPI_global.csv"
OUTPUT_DIR = BASE_DIR / "results"

OUTPUT_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------

df = pd.read_csv(CSV_FILE, sep=";")

numeric_cols = [
    "Run",
    "PV_nominal_power_kWp",
    "Battery_nominal_kWh",
    "Battery_usable_kWh",
    "Battery_modules",
    "Own_Consumption_pct",
    "Self_Sufficiency_pct",
    "totalCosts",
]

for col in numeric_cols:
    if col in df.columns:
        df[col] = pd.to_numeric(df[col], errors="coerce")

print(f"Loaded {len(df)} runs from {CSV_FILE.name}")


# ---------------------------------------------------------------------
# Fig 1: Own consumption and self-sufficiency heatmaps
# ---------------------------------------------------------------------

own = df.pivot_table(
    index="Battery_nominal_kWh",
    columns="PV_nominal_power_kWp",
    values="Own_Consumption_pct",
    aggfunc="mean"
).sort_index().sort_index(axis=1)

self_suff = df.pivot_table(
    index="Battery_nominal_kWh",
    columns="PV_nominal_power_kWp",
    values="Self_Sufficiency_pct",
    aggfunc="mean"
).reindex(index=own.index, columns=own.columns)

fig, axes = plt.subplots(1, 2, figsize=(15, 7), sharey=True)

plots = [
    (own, "Own consumption [%]", "YlOrRd"),
    (self_suff, "Self-sufficiency [%]", "YlGnBu"),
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

    ax.set_xticks(range(len(data.columns)))
    ax.set_xticklabels([f"{x:g}" for x in data.columns])

    ax.set_yticks(range(len(data.index)))
    ax.set_yticklabels([f"{y:g}" for y in data.index])

    ax.set_xlabel("PV nominal power [kWp]")
    ax.set_title(title)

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

    fig.colorbar(im, ax=ax).set_label("Percentage [%]")

axes[0].set_ylabel("Battery nominal capacity [kWh]")

fig.suptitle("PV + Battery system performance", fontsize=15)
fig.tight_layout()

fig.savefig(
    OUTPUT_DIR / "bilan_KPI_heatmaps.png",
    dpi=200,
    bbox_inches="tight"
)


# ---------------------------------------------------------------------
# Pareto function
# ---------------------------------------------------------------------

def pareto(data, x, y):
    """
    Return non-dominated points when minimising x and y.
    """

    d = data.dropna(subset=[x, y]).sort_values([x, y])

    best_y = np.inf
    keep = []

    for idx, row in d.iterrows():
        if row[y] < best_y - 1e-9:
            keep.append(idx)
            best_y = row[y]

    return d.loc[keep].sort_values(x)


# ---------------------------------------------------------------------
# Fig 2: Investment vs electricity coverage
# ---------------------------------------------------------------------

# Uncovered demand = 100% - self-sufficiency
df["Uncovered_demand_pct"] = (
    100 - df["Self_Sufficiency_pct"]
)

front = pareto(
    df,
    x="totalCosts",
    y="Uncovered_demand_pct"
)

fig, axes = plt.subplots(1, 2, figsize=(16, 7))

plots = [
    (
        axes[0],
        "Battery_nominal_kWh",
        "Battery nominal capacity [kWh]",
        "Battery capacity"
    ),
    (
        axes[1],
        "PV_nominal_power_kWp",
        "PV nominal power [kWp]",
        "PV size"
    ),
]

for ax, color_col, color_label, title_label in plots:

    sc = ax.scatter(
        df["totalCosts"],
        df["Uncovered_demand_pct"],
        c=df[color_col],
        cmap="viridis",
        s=45,
        alpha=0.8,
        edgecolors="none"
    )

    ax.plot(
        front["totalCosts"],
        front["Uncovered_demand_pct"],
        "-o",
        color="red",
        markersize=5,
        linewidth=1.5,
        label="Pareto front"
    )

    fig.colorbar(sc, ax=ax).set_label(color_label)

    ax.set_xlabel("Total annual costs [EUR/yr]")
    ax.set_ylabel("Uncovered electricity demand [%]")

    ax.set_title(f"Investment vs coverage (colour: {title_label})")

    ax.grid(alpha=0.3)
    ax.legend()

# Annotate Pareto-front systems
for _, row in front.iterrows():

    axes[1].annotate(
        f"{int(row['Battery_modules'])}mod / "
        f"{row['PV_nominal_power_kWp']:g}kWp",
        (
            row["totalCosts"],
            row["Uncovered_demand_pct"]
        ),
        textcoords="offset points",
        xytext=(4, 4),
        fontsize=7
    )

fig.suptitle(
    "Annual investment vs electricity demand coverage",
    fontsize=15
)

fig.tight_layout()

fig.savefig(
    OUTPUT_DIR / "bilan_KPI_pareto.png",
    dpi=200,
    bbox_inches="tight"
)


# ---------------------------------------------------------------------
# Print results
# ---------------------------------------------------------------------

print("\nPareto-optimal systems:")
print(
    front[
        [
            "Run",
            "PV_nominal_power_kWp",
            "Battery_nominal_kWh",
            "totalCosts",
            "Self_Sufficiency_pct",
            "Uncovered_demand_pct"
        ]
    ].to_string(index=False)
)

print(f"\nNumber of Pareto-optimal systems: {len(front)}")
print(f"Figures saved in: {OUTPUT_DIR}")

if "--noshow" not in sys.argv:
    plt.show()
