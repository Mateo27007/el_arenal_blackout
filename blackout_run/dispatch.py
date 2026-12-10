# -*- coding: utf-8 -*-
"""
Core simulation functions:
  load_inputs()       read and align load and PV series
  simulate_year()     normal grid-connected operation (rule-based dispatch)
  simulate_blackout() islanded operation (grid-forming hybrid inverter + battery + PV)
  annual_costs()      annualised CAPEX + grid bill (monthly net metering) + LCOE

Rule-based dispatch: the export price is always below the round-trip value of storing,
so "charge from PV surplus, discharge to cover deficits" is cost-optimal (see
economics.check_tariffs). It is fast enough to run for every setup and reserve level.
"""
import numpy as np
import pandas as pd

import config as cfg
import economics as ec


# ----------------------------------------------------------------------------
# Inputs
# ----------------------------------------------------------------------------
def _read_series(path, time_col, val_col):
    df = pd.read_csv(path, comment="#")
    idx = pd.DatetimeIndex(pd.to_datetime(df[time_col]))
    if idx.tz is not None:
        idx = idx.tz_localize(None)          # keep local wall-clock time
    return pd.Series(df[val_col].to_numpy(dtype=float), index=idx)


def _read_pv():
    """Read the PV file -> kW per kWp on a LOCAL-time hourly index covering the calendar year."""
    df = pd.read_csv(cfg.PV_FILE, comment="#")
    idx = pd.DatetimeIndex(pd.to_datetime(df[cfg.PV_TIME_COL]))
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    idx = idx.floor("h") + pd.Timedelta(hours=cfg.PV_UTC_OFFSET_H)   # UTC -> local
    raw = pd.Series(df[cfg.PV_COL].to_numpy(dtype=float), index=idx)

    if cfg.PV_INPUT_KIND == "irradiance":
        g = raw.clip(lower=0)
        if cfg.PV_TEMP_COL:
            t_amb = pd.Series(df[cfg.PV_TEMP_COL].to_numpy(dtype=float), index=idx)
            t_cell = t_amb + (cfg.PV_NOCT_C - 20.0) / 800.0 * g
            temp_factor = 1.0 + cfg.PV_TEMP_COEFF_PER_K * (t_cell - 25.0)
            pv = g / 1000.0 * temp_factor * cfg.PV_OTHER_LOSSES
        else:
            pv = g / 1000.0 * cfg.PV_PERFORMANCE_RATIO
        print(f"PV file: annual irradiation {g.sum() / 1000:.0f} kWh/m2 "
              f"-> {pv.sum():.0f} kWh/kWp/yr")
    else:
        pv = raw

    # after the UTC->local shift a few hours at the year boundaries are missing:
    # complete the calendar year, filling gaps with the same hour of the previous day
    year = int(pd.Series(pv.index.year).mode()[0])
    full = pd.date_range(f"{year}-01-01 00:00", f"{year}-12-31 23:00", freq="h")
    pv = pv[~pv.index.duplicated()].reindex(full)
    n_missing = int(pv.isna().sum())
    if n_missing:
        pv = pv.fillna(pv.shift(24)).fillna(pv.shift(-24)).fillna(0.0)
        print(f"PV file: filled {n_missing} boundary hours after the time-zone shift.")
    return pv.clip(lower=0)


def load_inputs():
    """Return DataFrame with columns load_kw and pv_kw_per_kwp on an hourly (local) index."""
    load = _read_series(cfg.LOAD_FILE, cfg.LOAD_TIME_COL, cfg.LOAD_COL)
    pv = _read_pv()
    load.index = load.index.floor("h")

    common = load.index.intersection(pv.index)
    if len(common) >= 8000:
        df = pd.DataFrame({"load_kw": load.loc[common], "pv_kw_per_kwp": pv.loc[common]})
    else:
        n = min(len(load), len(pv))
        msg = (f"load ({load.index[0].year}) and PV ({pv.index[0].year}) are different years "
               f"-> aligned by position on {n} hours (both start at local 00:00).")
        if len(load) != len(pv):
            msg = "WARNING: " + msg + f" Lengths differ (load {len(load)}, PV {len(pv)})!"
        print(msg)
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
    cap_kwh = USABLE battery capacity, p_kw = battery power limit.
    Returns hourly arrays (grid import/export, soc at start of hour) and annual sums.
    """
    n = len(load)
    floor = reserve_frac * cap_kwh
    soc = max(cfg.INITIAL_SOC_FRAC * cap_kwh, floor)

    soc_start = np.zeros(n)
    grid_imp = np.zeros(n)
    grid_exp = np.zeros(n)
    batt_out = np.zeros(n)

    for _ in range(cfg.WARMUP_PASSES + 1):
        for t in range(n):
            soc_start[t] = soc
            soc *= (1.0 - cfg.SELF_DISCHARGE)
            imp = exp = add = b_out = 0.0

            if cap_kwh > 0 and soc < floor - 1e-9:           # top up reserve from grid
                add = min(p_kw, (floor - soc) / cfg.EFF_IN)
                soc += add * cfg.EFF_IN
                imp += add

            net = pv[t] - load[t]
            if net >= 0:
                ch = max(0.0, min(net, p_kw - add, (cap_kwh - soc) / cfg.EFF_IN))
                soc += ch * cfg.EFF_IN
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
            batt_out[t] = b_out

    return dict(soc_start=soc_start, grid_import=grid_imp, grid_export=grid_exp,
                batt_throughput_kwh=batt_out.sum(),
                pv_kwh=float(np.sum(pv)), demand_kwh=float(np.sum(load)))


# ----------------------------------------------------------------------------
# Blackout (islanded) operation
# ----------------------------------------------------------------------------
def simulate_blackout(soc0, load_w, pv_w, cap_kwh, p_kw, inv_kw):
    """
    One outage window, hour by hour. The grid is gone; the hybrid inverter (now acting as
    voltage source) balances PV, battery and load.
      - everything passes through the inverter: served power <= inv_kw
      - PV surplus charges the battery (limited by p_kw), the rest is curtailed
      - deficits are served by the battery (limited by p_kw and minimum SoC)
    """
    demand = float(np.sum(load_w))
    dur = len(load_w)

    if cfg.GRID_FORMING_REQUIRES_BATTERY and (cap_kwh <= 0 or p_kw <= 0 or inv_kw <= 0):
        return dict(unserved_kwh=demand, demand_kwh=demand, hours_supplied=0, soc_end=0.0)

    soc = soc0
    floor = cfg.OUTAGE_MIN_SOC_FRAC * cap_kwh
    unserved = 0.0
    hours_supplied = dur
    shortfall_seen = False

    for h in range(dur):
        load_eff = min(load_w[h], inv_kw)
        short = load_w[h] - load_eff                       # load above inverter rating
        pv_eff = min(pv_w[h], inv_kw)
        net = pv_eff - load_eff
        if net >= 0:
            ch = max(0.0, min(net, p_kw, (cap_kwh - soc) / cfg.EFF_IN))
            soc += ch * cfg.EFF_IN
        else:
            d = -net
            avail = max(0.0, min(p_kw, (soc - floor) * cfg.EFF_OUT))
            dis = min(d, avail)
            soc -= dis / cfg.EFF_OUT
            short += d - dis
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
def annual_costs(system, year, months):
    """Annualised CAPEX (PV, battery, inverter) + grid bill + PV O&M, and LCOE."""
    capex = ec.capex_annual(system)
    bill = ec.grid_bill(year["grid_import"], year["grid_export"], months)
    opex = capex["pv_om_eur_yr"] + bill["grid_net_cost_eur_yr"]
    total = capex["capex_total_eur_yr"] + opex
    demand = year["demand_kwh"]
    return dict(**capex, **bill,
                opex_eur_yr=opex,
                total_cost_eur_yr=total,
                lcoe_eur_kwh=total / demand,
                self_sufficiency_pct=100.0 * (1 - bill["grid_import_kwh"] / demand))
