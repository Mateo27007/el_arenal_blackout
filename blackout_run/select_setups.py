# -*- coding: utf-8 -*-
"""
Pick setups from the Pareto front (annual total cost vs CO2) of an LCOE sweep result,
e.g. results_mini_grid_PV_BESS.csv, and print a SETUPS block ready to paste in config.py.

Usage:  python select_setups.py results_mini_grid_PV_BESS.csv [n_setups]
"""
import sys
import numpy as np
import pandas as pd

KWP_PER_QM = 0.25   # same factor as in minigrid_LCOE_PV_Batt.py

path = sys.argv[1] if len(sys.argv) > 1 else "results_mini_grid_PV_BESS.csv"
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
print(front[["Storage (kWh)", "PV size (qm)", "totalCosts", "co2"]].to_string(index=False))

if front["PV size (qm)"].eq(df["PV size (qm)"].max()).all():
    print("\nNOTE: every Pareto point sits at the maximum PV size of the sweep. "
          "The true optimum may lie beyond it -> consider extending the PV range.")

pick = np.unique(np.linspace(0, len(front) - 1, min(n_pick, len(front))).round().astype(int))
print("\nSETUPS = {")
for i in pick:
    r = front.loc[i]
    kwp = r["PV size (qm)"] * KWP_PER_QM
    b = int(r["Storage (kWh)"])
    print(f'    "PV{kwp:g}_B{b}": dict(pv_kwp={kwp:g}, batt_kwh={b}),')
print("}")
