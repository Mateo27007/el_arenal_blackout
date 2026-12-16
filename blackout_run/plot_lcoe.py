# -*- coding: utf-8 -*-
"""
Plots of the LCOE sweep (minigrid_LCOE_PV_Batt.py), made from its OUTPUT FILES only,
so the sweep does not have to be rerun to redraw them.

Usage:
  python plot_lcoe.py [results_csv] [bilan_csv] [--noshow] [--y=import]

  results_csv  default: results_mini_grid_PV_BESS_v2.csv
  bilan_csv    default: bilan_KPI_global.csv   (optional, needed for fig3)
  --noshow     only save the figures, do not open windows
  --y=import   fig1 with annual grid import [kWh] on the y-axis instead of CO2
               (needs bilan_csv; saved as lcoe_fig1_pareto_import.png)

Figures (saved in results/):
  lcoe_fig1_pareto.png     CO2 vs annual total cost, coloured by battery size and PV size,
                           with the Pareto front (same plot as in the sweep script)
  lcoe_fig2_heatmap.png    LCOE for every PV size x battery size combination
  lcoe_fig3_breakdown.png  annual cost breakdown of the Pareto-front systems
  lcoe_fig4_dependence_vs_capex.png
                           grid dependence (100 - self-sufficiency %) vs upfront investment,
                           with Pareto front (needs bilan_csv)
"""
import sys
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

if "--noshow" in sys.argv:
    matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config as cfg

args = [a for a in sys.argv[1:] if not a.startswith("--")]


def _resolve(name, default):
    p = Path(args[name] if len(args) > name else default)
    if not p.exists() and (cfg.BASE_DIR / p).exists():
        p = cfg.BASE_DIR / p
    return p


results_path = _resolve(0, "results_mini_grid_PV_BESS_v2.csv")
bilan_path = _resolve(1, "bilan_KPI_global.csv")
cfg.OUT_DIR.mkdir(exist_ok=True)

df = pd.read_csv(results_path, index_col=0)
for c in df.columns:
    df[c] = pd.to_numeric(df[c], errors="coerce")
df["Run"] = df.index + 1
print(f"Loaded {len(df)} runs from {results_path}")

# ---- y-axis of fig1: CO2 (default) or grid import ----------------------------------
if "--y=import" in sys.argv:
    if not bilan_path.exists():
        sys.exit(f"--y=import needs {bilan_path.name} (self-sufficiency and demand per run).")
    bil0 = pd.read_csv(bilan_path, sep=";")[["Run", "Self_Sufficiency_pct", "El_Demand_kWh"]]
    df = df.merge(bil0, on="Run", how="left")
    # import = (1 - self-sufficiency) x demand; independent of prices and of the CO2 factor
    df["grid_import_kwh"] = (1 - df["Self_Sufficiency_pct"] / 100.0) * df["El_Demand_kWh"]
    YCOL, YLAB, YSHORT, SUFFIX = "grid_import_kwh", "Grid import [kWh/yr]", "Grid import", "_import"
else:
    YCOL, YLAB, YSHORT, SUFFIX = "co2", "CO2 emissions [kg]", "CO2", ""


def pareto(d, x="totalCosts", y="co2"):
    """Non-dominated points when minimising both x and y."""
    d = d.sort_values([x, y])
    best, keep = np.inf, []
    for i, r in d.iterrows():
        if r[y] < best - 1e-9:
            keep.append(i)
            best = r[y]
    return d.loc[keep]


front = pareto(df, y=YCOL)

# ---- Fig 1: cost vs CO2 --------------------------------------------------------
fig, axes = plt.subplots(1, 2, figsize=(16, 6))
for ax, col, label in [(axes[0], "Storage (kWh nominal)", "Battery nominal capacity (kWh)"),
                       (axes[1], "PV size (kWp)", "PV size (kWp)")]:
    sc = ax.scatter(df["totalCosts"], df[YCOL], c=df[col], cmap="jet", marker="+")
    ax.plot(front["totalCosts"], front[YCOL], "-", color="green", alpha=0.6, label="Pareto front")
    fig.colorbar(sc, ax=ax).set_label(label)
    ax.set_xlabel("Total annual cost [EUR/yr]")
    ax.set_ylabel(YLAB)
    ax.grid(alpha=0.3)
    ax.legend()
axes[0].set_title(f"{YSHORT} vs. annual total cost (colour: battery size)")
axes[1].set_title(f"{YSHORT} vs. annual total cost (colour: PV size)")
for _, r in front.iterrows():
    axes[1].annotate(f"{int(r['Storage (modules)'])}mod/{r['PV size (kWp)']:g}kWp",
                     (r["totalCosts"], r[YCOL]), textcoords="offset points",
                     xytext=(4, 4), fontsize=7)
fig.tight_layout()
fig.savefig(cfg.OUT_DIR / f"lcoe_fig1_pareto{SUFFIX}.png", dpi=150)

# ---- Fig 2: LCOE heatmap ----------------------------------------------------------
piv = df.pivot_table(index="Storage (modules)", columns="PV size (kWp)", values="LCOE")
fig, ax = plt.subplots(figsize=(1.0 * len(piv.columns) + 3, 0.7 * len(piv.index) + 2.5))
im = ax.imshow(piv.values, origin="lower", aspect="auto", cmap="viridis_r")
ax.set_xticks(range(len(piv.columns)))
ax.set_xticklabels([f"{c:g}" for c in piv.columns])
ax.set_yticks(range(len(piv.index)))
ax.set_yticklabels([f"{int(i)} ({i * cfg.BATT_MODULE_KWH:.0f} kWh)" for i in piv.index])
ax.set_xlabel("PV size [kWp]")
ax.set_ylabel("Battery modules (nominal kWh)")
ax.set_title("LCOE [EUR/kWh]  (red box = minimum)")
vmin_pos = np.unravel_index(np.nanargmin(piv.values), piv.shape)
for (i, j), v in np.ndenumerate(piv.values):
    ax.text(j, i, f"{v:.3f}", ha="center", va="center", fontsize=7, color="white" if v > np.nanmedian(piv.values) else "black")
ax.add_patch(plt.Rectangle((vmin_pos[1] - 0.5, vmin_pos[0] - 0.5), 1, 1, fill=False, ec="red", lw=2))
fig.colorbar(im, ax=ax).set_label("LCOE [EUR/kWh]")
fig.tight_layout()
fig.savefig(cfg.OUT_DIR / "lcoe_fig2_heatmap.png", dpi=150)
best = df.loc[df["LCOE"].idxmin()]
print(f"Lowest LCOE: {best['LCOE']:.4f} EUR/kWh at {int(best['Storage (modules)'])} modules, "
      f"{best['PV size (kWp)']:g} kWp")

# ---- Fig 3: cost breakdown of the Pareto-front systems -------------------------------
if bilan_path.exists():
    bil = pd.read_csv(bilan_path, sep=";")
    cols = ["Run", "CAPEX_PV_annual_EUR_yr", "CAPEX_Batt_annual_EUR_yr", "CAPEX_Inv_annual_EUR_yr",
            "PV_OM_EUR_yr", "Grid_import_cost_EUR_yr", "Export_revenue_EUR_yr"]
    m = front[["Run", "Storage (modules)", "PV size (kWp)"]].merge(bil[cols], on="Run")
    labels = [f"{int(r['Storage (modules)'])}mod\n{r['PV size (kWp)']:g}kWp" for _, r in m.iterrows()]
    comps = [("CAPEX_PV_annual_EUR_yr", "PV capex"), ("CAPEX_Batt_annual_EUR_yr", "Battery capex"),
             ("CAPEX_Inv_annual_EUR_yr", "Inverter capex"), ("PV_OM_EUR_yr", "PV O&M"),
             ("Grid_import_cost_EUR_yr", "Grid import")]
    fig, ax = plt.subplots(figsize=(max(8, 1.1 * len(m) + 3), 6))
    bottom = np.zeros(len(m))
    for key, lab in comps:
        ax.bar(labels, m[key], bottom=bottom, label=lab)
        bottom += m[key].to_numpy()
    ax.bar(labels, -m["Export_revenue_EUR_yr"], label="Export revenue (negative)", color="gray", alpha=0.7)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_ylabel("EUR / year")
    ax.set_title("Annual cost breakdown of the Pareto-front systems")
    ax.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1.0))
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(cfg.OUT_DIR / "lcoe_fig3_breakdown.png", dpi=150)
else:
    print(f"(no {bilan_path.name} found -> skipping fig3)")

# ---- Fig 4: grid dependence (100 - self-sufficiency) vs upfront investment ---------------
if bilan_path.exists():
    bil4 = pd.read_csv(bilan_path, sep=";")
    cols4 = ["Run", "CAPEX_PV_invest_EUR", "CAPEX_Batt_invest_EUR", "CAPEX_Inv_invest_EUR",
             "Self_Sufficiency_pct"]
    d4 = df[["Run", "Storage (modules)", "Storage (kWh nominal)", "PV size (kWp)"]].merge(
        bil4[cols4], on="Run")
    d4["invest_eur"] = (d4["CAPEX_PV_invest_EUR"] + d4["CAPEX_Batt_invest_EUR"]
                        + d4["CAPEX_Inv_invest_EUR"])
    d4["grid_dependence_pct"] = 100.0 - d4["Self_Sufficiency_pct"]
    front4 = pareto(d4, x="invest_eur", y="grid_dependence_pct")

    fig, axes = plt.subplots(1, 2, figsize=(16, 6))
    for ax, col, label in [(axes[0], "Storage (kWh nominal)", "Battery nominal capacity (kWh)"),
                           (axes[1], "PV size (kWp)", "PV size (kWp)")]:
        sc = ax.scatter(d4["invest_eur"], d4["grid_dependence_pct"], c=d4[col],
                        cmap="jet", marker="+")
        ax.plot(front4["invest_eur"], front4["grid_dependence_pct"], "-", color="green",
                alpha=0.6, label="Pareto front")
        fig.colorbar(sc, ax=ax).set_label(label)
        ax.set_xlabel("Upfront investment: PV + battery + inverter [EUR]")
        ax.set_ylabel("Grid dependence = 100 - self-sufficiency [%]")
        ax.grid(alpha=0.3)
        ax.legend()
    axes[0].set_title("Grid dependence vs. investment (colour: battery size)")
    axes[1].set_title("Grid dependence vs. investment (colour: PV size)")
    
    # Mark and annotate setups from cfg.SETUPS
    setup_pairs = [(v["pv_kwp"], v["n_modules"]) for v in cfg.SETUPS.values()]
    for _, r in front4.iterrows():
        if (r["PV size (kWp)"], r["Storage (modules)"]) in setup_pairs:
            # Red circle marker
            axes[1].scatter(r["invest_eur"], r["grid_dependence_pct"],
                            s=200, facecolors="none", edgecolors="red",
                            linewidths=2, zorder=5)
            # Label
            axes[1].annotate(f"{int(r['Storage (modules)'])}mod/{r['PV size (kWp)']:g}kWp",
                             (r["invest_eur"], r["grid_dependence_pct"]), textcoords="offset points",
                             xytext=(4, 4), fontsize=7)
    fig.tight_layout()
    fig.savefig(cfg.OUT_DIR / "lcoe_fig4_dependence_vs_capex.png", dpi=150)
else:
    print(f"(no {bilan_path.name} found -> skipping fig4)")



# ---- Fig 5: cost breakdown of the Selected systems -------------------------------
if bilan_path.exists():
    bil = pd.read_csv(bilan_path, sep=";")

    # Filter front to only include setups defined in cfg.SETUPS
    setups = cfg.SETUPS
    filtered_front = front4[
        front4.apply(
            lambda r: any(
                r["PV size (kWp)"] == v["pv_kwp"] and r["Storage (modules)"] == v["n_modules"]
                for v in setups.values()
            ),
            axis=1
        )
    ]

    cols = ["Run", "CAPEX_PV_annual_EUR_yr", "CAPEX_Batt_annual_EUR_yr", "CAPEX_Inv_annual_EUR_yr",
            "PV_OM_EUR_yr", "Grid_import_cost_EUR_yr", "Export_revenue_EUR_yr"]
    m = filtered_front[["Run", "Storage (modules)", "PV size (kWp)"]].merge(bil[cols], on="Run")
    labels = [f"{int(r['Storage (modules)'])}mod\n{r['PV size (kWp)']:g}kWp" for _, r in m.iterrows()]
    comps = [("CAPEX_PV_annual_EUR_yr", "PV capex"), ("CAPEX_Batt_annual_EUR_yr", "Battery capex"),
             ("CAPEX_Inv_annual_EUR_yr", "Inverter capex"), ("PV_OM_EUR_yr", "PV O&M"),
             ("Grid_import_cost_EUR_yr", "Grid import")]
    fig, ax = plt.subplots(figsize=(max(8, 1.1 * len(m) + 3), 6))
    bottom = np.zeros(len(m))
    for key, lab in comps:
        ax.bar(labels, m[key], bottom=bottom, label=lab)
        bottom += m[key].to_numpy()
    ax.bar(labels, -m["Export_revenue_EUR_yr"], label="Export revenue (negative)", color="gray", alpha=0.7)
    ax.axhline(0, color="k", lw=0.8)
    ax.set_ylabel("EUR / year")
    ax.set_title("Annual cost breakdown of the Selected systems")
    ax.legend(fontsize=8, loc="upper left", bbox_to_anchor=(1.01, 1.0))
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(cfg.OUT_DIR / "lcoe_fig5_breakdown_setups.png", dpi=150)
else:
    print(f"(no {bilan_path.name} found -> skipping fig3)")



print("Saved figures to", cfg.OUT_DIR)
if "--noshow" not in sys.argv:
    plt.show()
