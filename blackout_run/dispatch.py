# -*- coding: utf-8 -*-
"""
Core functions:
  - load_inputs():       read and align load and PV series
  - simulate_year():     normal grid-connected operation (rule-based dispatch)
  - simulate_blackout(): islanded operation (grid-forming battery + PV) for one outage
  - annual_costs():      annualised CAPEX + net grid cost + LCOE

Why a rule-based dispatch and not a solver?
With a flat import price (0.15) above the export price (0.10), the cost-optimal
battery strategy is "self-consumption first": charge from PV surplus, discharge to
cover deficits. No arbitrage is possible, so the greedy rule gives the same dispatch
as the LP, but it is fast enough to run for every setup/reserve level.
"""
import numpy as np
import pandas as pd

import config as cfg


# ----------------------------------------------------------------------------
# Inputs
# ----------------------------------------------------------------------------
def _read_series(path, time_col, val_col):
    df = pd.read_csv(path, comment="#")
    idx = pd.DatetimeIndex(pd.to_datetime(df[time_col]))
    if idx.tz is not None:
        idx = idx.tz_localize(None)          # keep local wall-clock time
    return pd.Series(df[val_col].to_numpy(dtype=float), index=idx)


def load_inputs():
    """Return DataFrame with columns load_kw and pv_kw_per_kwp on an hourly index."""
    load = _read_series(cfg.LOAD_FILE, cfg.LOAD_TIME_COL, cfg.LOAD_COL)
    pv = _read_series(cfg.PV_FILE, cfg.PV_TIME_COL, cfg.PV_COL)

    # normalise stamps like 00:11 to the full hour
    load.index = load.index.floor("h")
    pv.index = pv.index.floor("h")

    common = load.index.intersection(pv.index)
    if len(common) >= 8000:
        df = pd.DataFrame({"load_kw": load.loc[common], "pv_kw_per_kwp": pv.loc[common]})
    else:
        n = min(len(load), len(pv))
        print(f"WARNING: load and PV timestamps do not overlap (common = {len(common)}). "
              f"Aligning by position on the first {n} hours, using the load time index. "
              f"Check that both series start at the same local hour!")
        df = pd.DataFrame({"load_kw": load.to_numpy()[:n],
                           "pv_kw_per_kwp": pv.to_numpy()[:n]}, index=load.index[:n])

    df = df[~df.index.duplicated()].sort_index()
    steps = df.index.to_series().diff().dropna()
    if not (steps == pd.Timedelta(hours=1)).all():
        print("WARNING: time index is not strictly hourly - blackout start hours may be off.")
    df["pv_kw_per_kwp"] = df["pv_kw_per_kwp"].clip(lower=0)
    return df


# ----------------------------------------------------------------------------
# Normal operation (grid connected)
# ----------------------------------------------------------------------------
def simulate_year(load, pv, cap_kwh, p_kw, reserve_frac):
    """
    Hourly dispatch of the whole year.

    load, pv : kW arrays (pv already scaled to the installed kWp)
    Returns dict with soc_start (SoC at the START of each hour, kWh) and annual energy sums.
    """
    n = len(load)
    floor = reserve_frac * cap_kwh
    soc = max(cfg.INITIAL_SOC_FRAC * cap_kwh, floor)

    soc_start = np.zeros(n)
    grid_imp = np.zeros(n)
    grid_exp = np.zeros(n)
    batt_in = np.zeros(n)       # energy flowing INTO the battery (incl. grid top-up)
    batt_out = np.zeros(n)      # energy delivered by the battery to the load

    for _ in range(cfg.WARMUP_PASSES + 1):
        for t in range(n):
            soc_start[t] = soc
            soc *= (1.0 - cfg.SELF_DISCHARGE)

            imp = 0.0
            exp = 0.0
            add = 0.0
            b_in = 0.0
            b_out = 0.0

            # top up from grid if below the reserve floor
            if cap_kwh > 0 and soc < floor - 1e-9:
                add = min(p_kw, (floor - soc) / cfg.EFF_IN)
                soc += add * cfg.EFF_IN
                imp += add
                b_in += add

            net = pv[t] - load[t]
            if net >= 0:
                ch = max(0.0, min(net, p_kw - add, (cap_kwh - soc) / cfg.EFF_IN))
                soc += ch * cfg.EFF_IN
                b_in += ch
                exp = net - ch
            else:
                d = -net
                avail = max(0.0, min(p_kw, (soc - floor) * cfg.EFF_OUT))
                dis = min(d, avail)
                soc -= dis / cfg.EFF_OUT
                b_out = dis
                imp += d - dis

            grid_imp[t] = imp
            grid_exp[t] = exp
            batt_in[t] = b_in
            batt_out[t] = b_out

    return dict(
        soc_start=soc_start,
        grid_import_kwh=grid_imp.sum(),
        grid_export_kwh=grid_exp.sum(),
        batt_throughput_kwh=batt_out.sum(),
        pv_kwh=pv.sum(),
        demand_kwh=load.sum(),
    )


# ----------------------------------------------------------------------------
# Blackout (islanded) operation
# ----------------------------------------------------------------------------
def simulate_blackout(soc0, load_w, pv_w, cap_kwh, p_kw):
    """
    Simulate one outage window hour by hour. The grid is gone; the grid-forming battery
    balances PV and load. PV surplus first charges the battery, the rest is curtailed.
    A deficit is served by the battery (limited by power and minimum SoC), anything
    else is unserved energy.
    """
    demand = float(np.sum(load_w))
    dur = len(load_w)

    if cfg.GRID_FORMING_REQUIRES_BATTERY and (cap_kwh <= 0 or p_kw <= 0):
        return dict(unserved_kwh=demand, demand_kwh=demand,
                    hours_supplied=0, soc_end=0.0)

    soc = soc0
    floor = cfg.OUTAGE_MIN_SOC_FRAC * cap_kwh
    unserved = 0.0
    hours_supplied = dur
    shortfall_seen = False

    for h in range(dur):
        net = pv_w[h] - load_w[h]
        short = 0.0
        if net >= 0:
            ch = max(0.0, min(net, p_kw, (cap_kwh - soc) / cfg.EFF_IN))
            soc += ch * cfg.EFF_IN
        else:
            d = -net
            avail = max(0.0, min(p_kw, (soc - floor) * cfg.EFF_OUT))
            dis = min(d, avail)
            soc -= dis / cfg.EFF_OUT
            short = d - dis
        soc *= (1.0 - cfg.SELF_DISCHARGE)
        if short > 1e-9:
            unserved += short
            if not shortfall_seen:
                hours_supplied = h
                shortfall_seen = True

    return dict(unserved_kwh=unserved, demand_kwh=demand,
                hours_supplied=hours_supplied, soc_end=soc)


# ----------------------------------------------------------------------------
# Costs
# ----------------------------------------------------------------------------
def _annuity(rate, years):
    if rate <= 0:
        return 1.0 / years
    return rate * (1 + rate) ** years / ((1 + rate) ** years - 1)


def annual_costs(pv_kwp, cap_kwh, year):
    """Annualised CAPEX + net grid cost (OPEX) + LCOE for one normal-operation year."""
    capex_pv = pv_kwp * cfg.PV_CAPEX_EUR_PER_KWP * _annuity(cfg.DISCOUNT_RATE, cfg.PV_LIFETIME_YR)
    capex_batt = cap_kwh * cfg.BATT_CAPEX_EUR_PER_KWH * _annuity(cfg.DISCOUNT_RATE, cfg.BATT_LIFETIME_YR)
    pv_om = pv_kwp * cfg.PV_OPEX_EUR_PER_KWP_YR
    grid_net = (year["grid_import_kwh"] * cfg.IMPORT_PRICE
                - year["grid_export_kwh"] * cfg.EXPORT_PRICE)
    opex = pv_om + grid_net
    total = capex_pv + capex_batt + opex
    return dict(
        capex_pv_eur_yr=capex_pv,
        capex_batt_eur_yr=capex_batt,
        pv_om_eur_yr=pv_om,
        grid_net_cost_eur_yr=grid_net,
        opex_eur_yr=opex,
        total_cost_eur_yr=total,
        lcoe_eur_kwh=total / year["demand_kwh"],
        self_sufficiency_pct=100.0 * (1 - year["grid_import_kwh"] / year["demand_kwh"]),
    )
