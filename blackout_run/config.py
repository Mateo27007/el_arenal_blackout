# -*- coding: utf-8 -*-
"""
Central configuration for the blackout-resilience analysis.
Edit this file only; the other scripts read everything from here.
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "results"

# ----------------------------------------------------------------------------
# 1) INPUT DATA  (hourly, one year)
# ----------------------------------------------------------------------------
# Electric load of the 12-house cluster [kW]
LOAD_FILE = BASE_DIR / "Profile_SR_scaled_12houses.csv"
LOAD_TIME_COL = "time"
LOAD_COL = "Profile_SR_12_houses"

# PV generation, normalised per installed kWp [kW/kWp]  (Renewables Ninja style)
# IMPORTANT: blackouts are at 9:00 and 18:00 LOCAL time (Colombia = UTC-5).
# Use the local-time column of the PV file (Ninja: "local_time"), or make sure the
# load profile and the PV series share the same clock.
PV_FILE = BASE_DIR / "pv_ninja.csv"
PV_TIME_COL = "local_time"
PV_COL = "electricity"

# ----------------------------------------------------------------------------
# 2) SETUPS TO COMPARE
# ----------------------------------------------------------------------------
# pv_kwp   : installed PV [kWp]   (70 m2 * 0.25 kWp/m2 = 17.5 kWp in the old sweep)
# batt_kwh : battery capacity [kWh]
# Pareto points of results_mini_grid_PV_BESS.csv all lie at 70 m2 (17.5 kWp),
# i.e. at the edge of the sweep. Run select_setups.py to regenerate this list.
SETUPS = {
    "PV17.5_B5":  dict(pv_kwp=17.5, batt_kwh=5),
    "PV17.5_B15": dict(pv_kwp=17.5, batt_kwh=15),
    "PV17.5_B25": dict(pv_kwp=17.5, batt_kwh=25),
    "PV17.5_B40": dict(pv_kwp=17.5, batt_kwh=40),
    # Optional baseline: PV only, no battery -> no grid forming -> blackout = total loss
    # "PV17.5_B0":  dict(pv_kwp=17.5, batt_kwh=0),
}

# ----------------------------------------------------------------------------
# 3) BATTERY / OPERATION
# ----------------------------------------------------------------------------
C_RATE_H = 5.0            # battery power = capacity / 5  (same as the YAML: power = cap/5)
EFF_IN = 0.98             # charging efficiency
EFF_OUT = 0.98            # discharging efficiency
SELF_DISCHARGE = 1.0e-6   # fraction of stored energy lost per hour
INITIAL_SOC_FRAC = 0.5    # starting SoC of the year simulation (washed out by warm-up pass)
WARMUP_PASSES = 1         # year is simulated (WARMUP_PASSES + 1) times, last pass is used

# Reserve strategies for NORMAL operation: the battery will not discharge below
# reserve_frac * capacity (it is topped up from the grid if it falls below).
# 0.0 = pure economic dispatch.  1.0 = battery never cycles (pure backup).
RESERVE_LEVELS = [0.0, 0.25, 0.5, 0.75, 1.0]

# During the blackout the battery may be discharged down to this SoC fraction
OUTAGE_MIN_SOC_FRAC = 0.0

# If a setup has no battery there is no grid-forming unit -> whole load is lost
GRID_FORMING_REQUIRES_BATTERY = True

# ----------------------------------------------------------------------------
# 4) BLACKOUT SCENARIOS  (start hour of day [local], duration [h])
#    Each scenario is repeated on EVERY day of the year.
# ----------------------------------------------------------------------------
SCENARIOS = {
    "09h_1h": (9, 1),
    "09h_6h": (9, 6),
    "18h_1h": (18, 1),
    "18h_6h": (18, 6),
}
# Weights for the combined resilience score (normalised internally)
SCENARIO_WEIGHTS = {
    "09h_1h": 1.0,
    "09h_6h": 1.0,
    "18h_1h": 1.0,
    "18h_6h": 1.0,
}
SURVIVAL_TOL_KWH = 1e-3   # an event counts as "survived" if unserved energy <= this

# ----------------------------------------------------------------------------
# 5) ECONOMICS  (same conventions as minigrid_LCOE_PV_Batt.py)
# ----------------------------------------------------------------------------
IMPORT_PRICE = 0.15             # EUR/kWh bought from grid   (yaml: market)
EXPORT_PRICE = 0.10             # EUR/kWh feed-in            (yaml: feed_in_subsidy)

PV_CAPEX_EUR_PER_KWP = 1000.0   # 250 EUR/m2 / 0.25 kWp/m2
PV_OPEX_EUR_PER_KWP_YR = 8.0    # 2 EUR/m2/yr / 0.25
PV_LIFETIME_YR = 25
BATT_CAPEX_EUR_PER_KWH = 400.0
BATT_LIFETIME_YR = 10
DISCOUNT_RATE = 0.0             # 0 -> simple capex/lifetime (as in the old scripts)
