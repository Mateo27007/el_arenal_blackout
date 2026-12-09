import pandas as pd
from mtress.meta_model import (
    EnergySystem, Bus, Flow, Source, Sink, GenericStorage, Model, results, views
)
import matplotlib.pyplot as plt
import numpy as np

num_days = 7
hour_of_blackout = 16-24 # hour from the midnight of the last day
duration = 6

# 1. Time horizon: hourly resolution
index = pd.date_range("2025-01-01 00:00", periods=24 * num_days, freq="h")

# Hourly profiles (kW)
village_demand = [
    1.953, 1.762, 1.721, 1.769, 2.025, 2.409,
    2.599, 2.488, 2.421, 2.462, 2.565, 2.648,
    2.652, 2.541, 2.441, 2.451, 2.584, 3.022,
    3.625, 4.003, 3.908, 3.545, 2.981, 2.407
] * num_days
print(len(village_demand))

panel_surface = 30
panel_efficiency = 0.23
pv_profile = [
    0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.6, 45.066,
    146.951, 280.707, 469.44, 589.933, 649.443, 720.543,
    697.812, 573.767, 344.259, 175.987, 49.827, 0.669,
    0.0, 0.0, 0.0, 0.0
] * num_days
print(len(pv_profile))
pv_profile = [i * panel_efficiency * panel_surface / 1000 for i in pv_profile]

battery_size = 10
battery_pmax = 20
condition = True
t_cut = (num_days - 1) * 24 + hour_of_blackout

grid_available = [1] * 24 * num_days
if duration == 1:
    grid_available[t_cut] = 0
elif duration == 6:
    for h in range(6):
        grid_available[t_cut + h] = 0
else:
    print("duration not good")

cost_grid = 0.1


def run_simulation(time_idx, demand, pv, grid_avail, init_soc, is_balanced):
    es = EnergySystem(timeindex=time_idx)

    # 2. Village electricity bus
    bus_el = Bus(label="electricity")
    es.add(bus_el)

    # 3. Village electricity demand
    es.add(Sink(
        label="village_demand",
        inputs={bus_el: Flow(fix=demand, nominal_value=1)}
    ))

    # 4. PV generation + curtailment
    es.add(Source(
        label="pv",
        outputs={bus_el: Flow(fix=pv, nominal_value=1)}
    ))
    es.add(Sink(
        label="excess_pv",
        inputs={bus_el: Flow(variable_costs=0.0)}
    ))

    # 5. Battery
    es.add(GenericStorage(
        label="battery",
        nominal_storage_capacity=battery_size,
        inputs={bus_el: Flow(nominal_value=battery_pmax, variable_costs=0.001)},
        outputs={bus_el: Flow(nominal_value=battery_pmax, variable_costs=0.001)},
        initial_storage_level=init_soc,
        balanced=is_balanced,
    ))

    # 5b. Grid connection (import)
    es.add(Source(
        label="grid_import",
        outputs={bus_el: Flow(
            nominal_value=1000,
            max=grid_avail,
            variable_costs=cost_grid
        )}
    ))

    # 5c. Load shedding (unserved energy during blackout)
    es.add(Source(
        label="shortage",
        outputs={bus_el: Flow(variable_costs=100.0)}
    ))

    # 6. Solve with CBC
    model = Model(es)
    model.solve(solver="cbc")

    # 7. Extract power flows and battery state of charge
    res = results(model)
    df_el = views.node(res, "electricity")["sequences"]
    df_bat = views.node(res, "battery")["sequences"]
    return df_el, df_bat


# Partie 1 : simulation sur toute la semaine sans black-out (évite l'effet de bord à t_cut)
df_el1_full, df_bat1_full = run_simulation(
    time_idx=index,
    demand=village_demand,
    pv=pv_profile,
    grid_avail=[1] * len(index),
    init_soc=None,
    is_balanced=True,
)

# On conserve uniquement la période avant le black-out
df_el1 = df_el1_full.iloc[:t_cut]

# Niveau de la batterie exactement au début du black-out (en ratio [0, 1])
storage_col = [c for c in df_bat1_full.columns if "storage_content" in c][0]
soc_at_cut_kwh = df_bat1_full[storage_col].iloc[t_cut]
soc_at_cut_ratio = max(0.0, min(1.0, float(soc_at_cut_kwh) / battery_size))

# Partie 2 : pendant et après le black-out, en partant du SoC réel à t_cut
df_el2, df_bat2 = run_simulation(
    time_idx=index[t_cut:],
    demand=village_demand[t_cut:],
    pv=pv_profile[t_cut:],
    grid_avail=grid_available[t_cut:],
    init_soc=soc_at_cut_ratio,
    is_balanced=False,
)

# Concaténation des deux parties
df_el = pd.concat([df_el1, df_el2.dropna(how="all")])

# 8. Step plot of electrical flows
fig, ax1 = plt.subplots(figsize=(10, 4))

ax1.step(df_el.index, df_el[(("pv", "electricity"), "flow")], where="post", label="PV", color="gold", linewidth=2)
ax1.step(df_el.index, df_el[(("electricity", "village_demand"), "flow")], where="post", label="Demand", color="black", linestyle="--")
ax1.step(df_el.index, df_el[(("battery", "electricity"), "flow")], where="post", label="Battery discharge", color="green")
ax1.step(df_el.index, df_el[(("grid_import", "electricity"), "flow")], where="post", label="Grid import", color="purple", linewidth=2)
ax1.step(df_el.index, df_el[(("shortage", "electricity"), "flow")], where="post", label="Load shedding (outage)", color="crimson", linestyle=":", linewidth=2.5)
ax1.step(df_el.index, -df_el[(("electricity", "battery"), "flow")], where="post", label="Battery charge (-)", color="red")

ax1.axhline(0, color="gray", linewidth=0.8)
ax1.set_ylabel("Power (kW)")
ax1.set_xlabel("Time")
ax1.set_title("Minigrid Electrical Flows")
ax1.legend()
ax1.grid(True, alpha=0.3)

plt.tight_layout()
plt.show()