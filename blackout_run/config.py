# -*- coding: utf-8 -*-
"""
Central configuration, shared by the resilience analysis (run_resilience.py)
and the LCOE sweep (minigrid_LCOE_PV_Batt.py). Edit this file only.
"""
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
OUT_DIR = BASE_DIR / "results"

# ----------------------------------------------------------------------------
# 1) INPUT DATA  (hourly, one year)
# ----------------------------------------------------------------------------
LOAD_FILE = BASE_DIR / "Profile_SR_scaled_12houses.csv"   # electric load [kW]
LOAD_TIME_COL = "time"
LOAD_COL = "Profile_SR_12_houses"

# PV input. Renewables.ninja *weather* export: hourly irradiance in W/m2 and time in UTC.
# The loader converts it to kW per kWp and shifts it to LOCAL time (blackouts are at
# 9:00 / 18:00 local; Colombia = UTC-5, no daylight saving).
PV_FILE = BASE_DIR / "pv_ninja.csv"
PV_TIME_COL = "time"
PV_COL = "swgdn"
PV_INPUT_KIND = "irradiance"    # "irradiance" [W/m2]  or  "kw_per_kwp" (already normalised)
PV_UTC_OFFSET_H = -5            # local = UTC + offset; use 0 if the file is already local

# Irradiance -> kW/kWp:   kW/kWp = G/1000 x (temperature factor) x (other losses)
# Option A (default): one lumped performance ratio (temperature, soiling, wiring,
#                     mismatch, inverter all included).
PV_PERFORMANCE_RATIO = 0.80
# Option B: if the file also has ambient temperature (download var_t2m), set PV_TEMP_COL
#           (e.g. "t2m"); then a cell-temperature model is used and PV_PERFORMANCE_RATIO
#           is replaced by PV_OTHER_LOSSES (soiling x mismatch/wiring x inverter x availability).
PV_TEMP_COL = "t2m"
PV_OTHER_LOSSES = 0.88
PV_TEMP_COEFF_PER_K = -0.0035   # crystalline silicon, per K above 25 C cell temperature
PV_NOCT_C = 45.0

# ----------------------------------------------------------------------------
# 2) SETUPS TO COMPARE
# ----------------------------------------------------------------------------
# pv_kwp    : installed PV [kWp]
# n_modules : number of 5.12 kWh battery modules (0 = no battery -> no grid forming)
# inverters : (optional) number of hybrid inverter units; default = automatic sizing
SETUPS = {
    "Minimum_investement": dict(pv_kwp=7.5,  n_modules=1, inverters=1),
    "Best_Investment_trade-off": dict(pv_kwp=12.5,  n_modules=7, inverters=1),
    "Economic_Optimum": dict(pv_kwp=20,  n_modules=8, inverters=2),
    "Maximum_Autonomy":  dict(pv_kwp=30.0, n_modules=8, inverters=3),

}

#This setup is recommended by the program, but we can set manual configurations
#SETUPS = {
#    "PV7.5_1mod": dict(pv_kwp=7.5, n_modules=1, inverters=1),   # invest 11093 EUR, dependence 59.7 %, front: lowest investment
#    "PV12.5_7mod": dict(pv_kwp=12.5, n_modules=7, inverters=1),   # invest 22693 EUR, dependence 24.0 %, front
#    "PV20_8mod": dict(pv_kwp=20, n_modules=8, inverters=2),   # invest 33787 EUR, dependence 7.1 %, lowest LCOE
#    "PV30_8mod": dict(pv_kwp=30, n_modules=8, inverters=3),   # invest 46280 EUR, dependence 2.8 %, front: lowest grid dependence
#}


# ----------------------------------------------------------------------------
# 3) BATTERY AND INVERTER (physical)
# ----------------------------------------------------------------------------
BATT_MODULE_KWH = 5.12        # nominal energy per module
BATT_USABLE_FRACTION = 0.9    # usable share of nominal (classmate: 0.8, datasheets ~0.9)
BATT_MODULE_KW = 2.3          # continuous power per module (classmate 2.24, LUNA 5 kWh 2.5)
EFF_IN = 0.98
EFF_OUT = 0.98
SELF_DISCHARGE = 1.0e-6       # per hour

# Hybrid inverter (Deye 8 kW class)
INVERTER_UNIT_KW = 8.0
INVERTER_MAX_PV_KWP_PER_UNIT = 12.8   # PV input limit of one 8 kW unit
INVERTER_LOAD_MARGIN = 1.5            # hourly peak load x margin must fit in the inverter
# (hourly data hides sub-hourly peaks and start-up surges)
INVERTER_UNITS_OVERRIDE = None        # e.g. 1 -> force that many units in every setup/sweep run
# Number of units (if not set per setup, and no override) =
#   max(1, ceil(peak_load * margin / unit_kW), ceil(pv_kwp / max_pv_per_unit))

# ----------------------------------------------------------------------------
# 4) OPERATION AND BLACKOUT SCENARIOS
# ----------------------------------------------------------------------------
INITIAL_SOC_FRAC = 0.5
WARMUP_PASSES = 1

# Reserve held in NORMAL operation (share of usable capacity; 0 = economic dispatch)
RESERVE_LEVELS = [0.0, 0.25, 0.5, 0.75, 1.0]
OUTAGE_MIN_SOC_FRAC = 0.0
GRID_FORMING_REQUIRES_BATTERY = True

SCENARIOS = {            # name: (start hour local, duration h); repeated on every day
    "09h_1h": (9, 1),
    "09h_6h": (9, 6),
    "18h_1h": (18, 1),
    "18h_6h": (18, 6),
}
SCENARIO_WEIGHTS = {k: 1.0 for k in SCENARIOS}
SURVIVAL_TOL_KWH = 1e-3

# ----------------------------------------------------------------------------
# 5) TARIFFS  (COP, converted with ONE exchange rate)
# ----------------------------------------------------------------------------
FX_COP_PER_EUR = 3770.0          # 4 Dec 2026; volatile (about 3,500-4,200 during 2026)
IMPORT_PRICE_COP = 991.0        # EPM stratum 4 (full tariff), Oct 2026

# Export regime (CREG 174/2021, small-scale self-generation):
#   "net_metering": exports are credited against imports of the same month at
#                   CREDIT_FRACTION x import price; surplus beyond imports at spot price
#   "spot_only"   : every exported kWh at spot price
#   "zero"        : exports earn nothing (classmate's assumption)
EXPORT_MODE = "zero"
NET_METERING_CREDIT_FRACTION = 0.90   # ASSUMPTION: ~10 % commercialization charge, verify
SPOT_PRICE_COP = 100.0                # early-2026 level, volatile (El Niño risk)

# ----------------------------------------------------------------------------
# 6) INVESTMENT COSTS (EUR unless noted)
# ----------------------------------------------------------------------------
# NOTE: PV price is assumed WITHOUT inverter

PV_CAPEX_EUR_PER_KWP = 1000.0
PV_OPEX_EUR_PER_KWP_YR = 8.0
PV_LIFETIME_YR = 25

BATT_CAPEX_EUR_PER_MODULE = 1100.0    # ~1,200 USD per 5.12 kWh
BATT_LIFETIME_YR = 10                 # classmate: 20; kept from the old scripts

INVERTER_COP_PER_UNIT = 9_400_000     # 8 kW hybrid, Colombian retail 7.7-11.5 M COP
INVERTER_LIFETIME_YR = 12             # 10-15 y range

DISCOUNT_RATE = 0.0                   # 0 -> capex/lifetime
