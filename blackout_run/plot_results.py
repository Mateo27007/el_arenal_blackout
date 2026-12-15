# -*- coding: utf-8 -*-
"""
Plots from results/*.csv (run run_resilience.py first).

  fig1_served_vs_reserve.png  mean served fraction vs reserve level, one panel per scenario
  fig2_cost_vs_resilience.png annual cost vs weighted served fraction (Pareto view)
  fig3_unserved_ecdf.png      distribution of unserved energy for the hardest scenario
"""
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

import config as cfg

summary = pd.read_csv(cfg.OUT_DIR / "summary.csv")
overall = pd.read_csv(cfg.OUT_DIR / "overall.csv")
events = pd.read_csv(cfg.OUT_DIR / "events.csv")

setups = list(cfg.SETUPS.keys())
colors = {s: plt.cm.viridis(i / max(1, len(setups) - 1)) for i, s in enumerate(setups)}

# ---- Fig 1: served fraction vs reserve, per scenario --------------------------
scen = list(cfg.SCENARIOS.keys())
fig, axes = plt.subplots(2, 2, figsize=(11, 8), sharey=True)
for ax, sc in zip(axes.ravel(), scen):
    for s in setups:
        d = summary[(summary["setup"] == s) & (summary["scenario"] == sc)].sort_values("reserve")
        ax.plot(100 * d["reserve"], 100 * d["mean_served_frac"], marker="o",
                color=colors[s], label=s)
    h0, dur = cfg.SCENARIOS[sc]
    ax.set_title(f"Blackout {dur} h starting {h0:02d}:00")
    ax.set_xlabel("Battery reserve held in normal operation [% of capacity]")
    ax.set_ylabel("Mean load served during outage [%]")
    ax.grid(alpha=0.3)
axes[0, 0].legend(fontsize=8)
fig.tight_layout()
fig.savefig(cfg.OUT_DIR / "fig1_served_vs_reserve.png", dpi=150)

# ---- Fig 2: cost vs resilience --------------------------------------------------
fig, ax = plt.subplots(figsize=(9, 6))
for s in setups:
    d = overall[overall["setup"] == s].sort_values("reserve")
    ax.plot(d["total_cost_eur_yr"], 100 * d["served_frac_weighted"], "-", color=colors[s], alpha=0.4)
    ax.scatter(d["total_cost_eur_yr"], 100 * d["served_frac_weighted"],
               s=30 + 120 * d["reserve"], color=colors[s], label=s, edgecolor="k", zorder=3)
    for _, r in d.iterrows():
        ax.annotate(f"{int(100 * r['reserve'])}%", (r["total_cost_eur_yr"], 100 * r["served_frac_weighted"]),
                    textcoords="offset points", xytext=(4, 4), fontsize=7)

# Pareto front: minimise cost, maximise served fraction
pts = overall.sort_values(["total_cost_eur_yr", "served_frac_weighted"], ascending=[True, False])
best, front = -np.inf, []
for _, r in pts.iterrows():
    if r["served_frac_weighted"] > best + 1e-12:
        front.append(r)
        best = r["served_frac_weighted"]
front = pd.DataFrame(front)
ax.step(front["total_cost_eur_yr"], 100 * front["served_frac_weighted"], where="post",
        color="red", lw=1.5, label="Pareto front")
ax.set_xlabel("Total annual cost [EUR/yr]  (annualised CAPEX + net grid cost)")
ax.set_ylabel("Weighted mean load served during outages [%]")
ax.set_title("Cost vs. resilience (labels = battery reserve level; marker size grows with reserve)")
ax.grid(alpha=0.3)
ax.legend(fontsize=8)
fig.tight_layout()
fig.savefig(cfg.OUT_DIR / "fig2_cost_vs_resilience.png", dpi=150)

# ---- Fig 3: ECDF of unserved energy, one figure per scenario ---------------------
def plot_ecdf(sc, reserves=(0.0, 0.5)):
    fig, axes = plt.subplots(1, len(reserves), figsize=(6 * len(reserves), 5), sharey=True)
    axes = np.atleast_1d(axes)
    for ax, r in zip(axes, reserves):
        for s in setups:
            e = events[(events["setup"] == s) & (events["scenario"] == sc)
                       & (np.isclose(events["reserve"], r))]
            if e.empty:
                continue
            x = np.sort(e["unserved_kwh"].to_numpy())
            y = np.arange(1, len(x) + 1) / len(x)
            ax.step(x, y, where="post", color=colors[s], label=s)
        ax.set_title(f"Scenario {sc}, reserve {int(100 * r)}%")
        ax.set_xlabel("Unserved energy per blackout [kWh]")
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Share of days with unserved energy $\leq$ x")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(cfg.OUT_DIR / f"fig3_unserved_ecdf_{sc}.png", dpi=150)


for sc in cfg.SCENARIOS:        # all four; use e.g. ["18h_6h", "09h_6h"] to limit it
    plot_ecdf(sc)

print("Saved figures to", cfg.OUT_DIR)
plt.show()
