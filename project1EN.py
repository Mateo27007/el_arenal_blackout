import pandas as pd
from mtress.meta_model import (
    EnergySystem, Bus, Flow, Source, Sink, GenericStorage, Model, results, views
)
import matplotlib.pyplot as plt

num_days = 3
num_blackout_days = 1

# 1. Time horizon: hourly resolution
index = pd.date_range("2025-01-01 00:00", periods=24 * num_days, freq="h")
es = EnergySystem(timeindex=index)

# Hourly profiles (kW)
village_demand = [
    4, 4, 4, 4, 5, 6,        # 00:00-05:00: night (baseload)
    10, 15, 14, 11, 10, 12,  # 06:00-11:00: morning peak
    13, 11, 10, 10, 12, 16,  # 12:00-17:00: daytime
    22, 25, 22, 16, 10, 6    # 18:00-23:00: evening peak
] * num_days
pv_profile = [0, 0, 0, 0, 0, 0, 2, 10, 25, 40, 55, 65, 70, 65, 55, 40, 25, 10, 2, 0, 0, 0, 0, 0] * num_days
battery_size = 100
battery_pmax = 20
grid_available = [1 if i < 24 * (num_days - num_blackout_days) else 0 for i in range(len(index))]

# 2. Village electricity bus (off-grid = no grid connection)
bus_el = Bus(label="electricity")
es.add(bus_el)

# 3. Village electricity demand
es.add(Sink(
    label="village_demand",
    inputs={bus_el: Flow(fix=village_demand, nominal_value=1)}
))

# 4. PV generation + curtailment (to avoid infeasibility on surplus)
es.add(Source(
    label="pv",
    outputs={bus_el: Flow(fix=pv_profile, nominal_value=1)}
))
es.add(Sink(
    label="excess_pv",
    inputs={bus_el: Flow(variable_costs=0.0)}
))

# 5. Battery (200 kWh, 50 kW max, 95% efficiency)
es.add(GenericStorage(
    label="battery",
    nominal_storage_capacity=battery_size,
    inputs={bus_el: Flow(nominal_value=battery_pmax)},
    outputs={bus_el: Flow(nominal_value=battery_pmax, variable_costs=0.3)},
    initial_storage_level=None,
    balanced=True,
))

# 5b. Grid connection (import)
es.add(Source(
    label="grid_import",
    outputs={bus_el: Flow(
        nominal_value=1000,
        max=grid_available,
        variable_costs=0.5
    )}
))

# 5c. Load shedding (unserved energy during blackout)
es.add(Source(
    label="shortage",
    outputs={bus_el: Flow(variable_costs=100.0)}  # very high cost = last resort
))

# 6. Solve with CBC
model = Model(es)
model.solve(solver="cbc")

# 7. Extract power flows and battery state of charge
res = results(model)
df_el = views.node(res, "electricity")["sequences"]
df_bat = views.node(res, "battery")["sequences"]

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