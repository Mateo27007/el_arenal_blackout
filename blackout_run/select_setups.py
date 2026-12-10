# -*- coding: utf-8 -*-
"""
Pick setups from the Pareto front (annual total cost vs CO2) of the LCOE sweep
(results_mini_grid_PV_BESS_v2.csv written by minigrid_LCOE_PV_Batt.py) and print a
SETUPS block ready to paste into config.py.

Usage:  python select_setups.py results_mini_grid_PV_BESS_v2.csv [n_setups]
"""
import sys
import numpy as np
import pandas as pd

path = sys.argv[1] if len(sys.argv) > 1 else "results_mini_grid_PV_BESS_v2.csv"
n_pick = int(sys.argv[2]) if len(sys.argv) > 2 else 4

df = pd.read_csv(path, index_col=0)

# Pareto front: minimise totalCosts and co2
df = df.sort_values(["totalCosts", "co2"]).reset_index(drop=True)
front, best_co2 = [], np.inf
for _, r in df.iterrows():
    if r["co2"] < best_co2 - 1e-9:
        front.append(r)
        best_co2 = r["co2"]
front = pd.DataFrame(front).reset_index(drop=True)

print("Pareto front (cost vs CO2):")
print(front[["Storage (modules)", "PV size (kWp)", "inverters", "totalCosts", "co2"]]
      .to_string(index=False))

edge_pv = (front["PV size (kWp)"] == df["PV size (kWp)"].max()).all()
edge_mod = (front["Storage (modules)"] == df["Storage (modules)"].max()).any()
if edge_pv:
    print("\nNOTE: every Pareto point sits at the maximum PV size of the sweep -> extend the range.")
if edge_mod:
    print("NOTE: the largest battery of the sweep is on the front -> consider extending it.")

pick = np.unique(np.linspace(0, len(front) - 1, min(n_pick, len(front))).round().astype(int))
print("\nSETUPS = {")
for i in pick:
    r = front.loc[i]
    kwp, m = float(r["PV size (kWp)"]), int(r["Storage (modules)"])
    print(f'    "PV{kwp:g}_{m}mod": dict(pv_kwp={kwp:g}, n_modules={m}),')
print("}")
