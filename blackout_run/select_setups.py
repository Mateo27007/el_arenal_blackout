# -*- coding: utf-8 -*-
"""
Pick setups from the Pareto front of UPFRONT INVESTMENT vs GRID DEPENDENCE of the
LCOE sweep and print a SETUPS block ready to paste into config.py.

  investment      = PV + battery + inverter invest [EUR]
  grid dependence = 100 - self-sufficiency [%]

Both are minimised. This is the same front as fig4 in plot_lcoe.py.
Input: bilan_KPI_global.csv (written by minigrid_LCOE_PV_Batt.py, sep=';').

Usage:
  python select_setups.py [bilan_csv] [n_setups] [--with-lcoe]

  bilan_csv    default: bilan_KPI_global.csv
  n_setups     points picked evenly along the front (by position), default 4;
               the lowest-investment and the lowest-dependence ends are always included
  --with-lcoe  also add the system with the lowest LCOE of the whole sweep
               (it is not necessarily on the front)
"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

args = [a for a in sys.argv[1:] if not a.startswith("--")]
WITH_LCOE = "--with-lcoe" in sys.argv

here = Path(__file__).resolve().parent
path = Path(args[0]) if args else Path("bilan_KPI_global.csv")
if not path.exists() and (here / path).exists():
    path = here / path
n_pick = int(args[1]) if len(args) > 1 else 4

df = pd.read_csv(path, sep=";")
for c in df.columns:
    df[c] = pd.to_numeric(df[c], errors="coerce")

df["invest_eur"] = (df["CAPEX_PV_invest_EUR"] + df["CAPEX_Batt_invest_EUR"]
                    + df["CAPEX_Inv_invest_EUR"])
df["grid_dep_pct"] = 100.0 - df["Self_Sufficiency_pct"]

# Pareto front: minimise investment and grid dependence
d = df.sort_values(["invest_eur", "grid_dep_pct"]).reset_index(drop=True)
front, best_dep = [], np.inf
for _, r in d.iterrows():
    if r["grid_dep_pct"] < best_dep - 1e-9:
        front.append(r)
        best_dep = r["grid_dep_pct"]
front = pd.DataFrame(front).reset_index(drop=True)

show_cols = ["PV_nominal_power_kWp", "Battery_modules", "Inverter_units",
             "invest_eur", "grid_dep_pct", "LCOE_EUR_kWh"]
print(f"Loaded {len(df)} runs from {path}")
print("\nPareto front (investment vs grid dependence):")
print(front[show_cols].round(3).to_string(index=False))

if (front["Battery_modules"] == df["Battery_modules"].max()).any():
    print("\nNOTE: the largest battery of the sweep is on the front -> consider extending it.")
if (front["PV_nominal_power_kWp"] == df["PV_nominal_power_kWp"].max()).any():
    print("NOTE: the largest PV size of the sweep is on the front -> consider extending it.")

# evenly spaced along the front, both ends included
pos = np.unique(np.linspace(0, len(front) - 1, min(n_pick, len(front))).round().astype(int))
picks = front.loc[pos].copy()
picks["why"] = "front"
picks.loc[picks.index[0], "why"] = "front: lowest investment"
picks.loc[picks.index[-1], "why"] = "front: lowest grid dependence"

if WITH_LCOE:
    b = df.loc[df["LCOE_EUR_kWh"].idxmin()].copy()
    b["why"] = "lowest LCOE"
    same = ((picks["PV_nominal_power_kWp"] == b["PV_nominal_power_kWp"])
            & (picks["Battery_modules"] == b["Battery_modules"]))
    if same.any():
        picks.loc[same[same].index[0], "why"] += " + lowest LCOE"
    else:
        picks = pd.concat([picks, b.to_frame().T], ignore_index=True)

picks = picks.sort_values(["invest_eur", "grid_dep_pct"]).reset_index(drop=True)

print("\nSETUPS = {")
for _, r in picks.iterrows():
    kwp, m, inv = float(r["PV_nominal_power_kWp"]), int(r["Battery_modules"]), int(r["Inverter_units"])
    print(f'    "PV{kwp:g}_{m}mod": dict(pv_kwp={kwp:g}, n_modules={m}, inverters={inv}),'
          f'   # invest {r["invest_eur"]:.0f} EUR, dependence {r["grid_dep_pct"]:.1f} %, {r["why"]}')
print("}")
