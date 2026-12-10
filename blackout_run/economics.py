# -*- coding: utf-8 -*-
"""
Economics and system sizing shared by run_resilience.py and minigrid_LCOE_PV_Batt.py,
so both analyses always use the same prices and the same inverter/battery logic.
"""
import math

import numpy as np

import config as cfg


# ----------------------------------------------------------------------------
# Prices in EUR
# ----------------------------------------------------------------------------
def import_price_eur():
    return cfg.IMPORT_PRICE_COP / cfg.FX_COP_PER_EUR


def spot_price_eur():
    return cfg.SPOT_PRICE_COP / cfg.FX_COP_PER_EUR


def credit_price_eur():
    return import_price_eur() * cfg.NET_METERING_CREDIT_FRACTION


def dispatch_export_price_eur():
    """Export price used by the dispatch optimiser (LP feed-in price)."""
    if cfg.EXPORT_MODE == "net_metering":
        return credit_price_eur()
    if cfg.EXPORT_MODE == "spot_only":
        return spot_price_eur()
    return 0.0


def check_tariffs():
    # The greedy rule "store PV surplus first" is cost-optimal only if exporting is worth
    # less than storing: export_price <= import_price * eff_in * eff_out.
    if dispatch_export_price_eur() > import_price_eur() * cfg.EFF_IN * cfg.EFF_OUT:
        print("WARNING: export price is higher than the round-trip value of storing; "
              "the rule-based dispatch is no longer cost-optimal.")


# ----------------------------------------------------------------------------
# System sizing
# ----------------------------------------------------------------------------
def resolve_system(setup, peak_load_kw):
    """Turn a setup dict (pv_kwp, n_modules, optional inverters) into physical sizes."""
    n_mod = int(setup.get("n_modules", 0))
    kwp = float(setup["pv_kwp"])
    nominal = n_mod * cfg.BATT_MODULE_KWH
    usable = nominal * cfg.BATT_USABLE_FRACTION

    if n_mod == 0:
        units, inv_kw, batt_kw = 0, 0.0, 0.0
    else:
        units = setup.get("inverters")
        if units is None:
            units = max(1,
                        math.ceil(peak_load_kw * cfg.INVERTER_LOAD_MARGIN / cfg.INVERTER_UNIT_KW),
                        math.ceil(kwp / cfg.INVERTER_MAX_PV_KWP_PER_UNIT))
        inv_kw = units * cfg.INVERTER_UNIT_KW
        batt_kw = min(inv_kw, n_mod * cfg.BATT_MODULE_KW)

    return dict(pv_kwp=kwp, n_modules=n_mod, nominal_kwh=nominal, usable_kwh=usable,
                inverters=units, inv_kw=inv_kw, batt_kw=batt_kw)


# ----------------------------------------------------------------------------
# Costs
# ----------------------------------------------------------------------------
def annuity(rate, years):
    if rate <= 0:
        return 1.0 / years
    return rate * (1 + rate) ** years / ((1 + rate) ** years - 1)


def capex_annual(system):
    r = cfg.DISCOUNT_RATE
    inverter_eur = cfg.INVERTER_COP_PER_UNIT / cfg.FX_COP_PER_EUR
    pv = system["pv_kwp"] * cfg.PV_CAPEX_EUR_PER_KWP * annuity(r, cfg.PV_LIFETIME_YR)
    batt = system["n_modules"] * cfg.BATT_CAPEX_EUR_PER_MODULE * annuity(r, cfg.BATT_LIFETIME_YR)
    inv = system["inverters"] * inverter_eur * annuity(r, cfg.INVERTER_LIFETIME_YR)
    invest = (system["pv_kwp"] * cfg.PV_CAPEX_EUR_PER_KWP
              + system["n_modules"] * cfg.BATT_CAPEX_EUR_PER_MODULE
              + system["inverters"] * inverter_eur)
    return dict(capex_pv_eur_yr=pv, capex_batt_eur_yr=batt, capex_inv_eur_yr=inv,
                capex_total_eur_yr=pv + batt + inv, invest_total_eur=invest,
                pv_om_eur_yr=system["pv_kwp"] * cfg.PV_OPEX_EUR_PER_KWP_YR)


def grid_bill(grid_import, grid_export, months):
    """
    Annual grid cost with monthly accounting (net metering).
    grid_import, grid_export : hourly kWh arrays; months : month number (1..12) per hour.
    Unused credits are NOT carried over to the next month (conservative).
    """
    months = np.asarray(months, dtype=int)
    imp_m = np.bincount(months, weights=np.asarray(grid_import, float), minlength=13)
    exp_m = np.bincount(months, weights=np.asarray(grid_export, float), minlength=13)

    if cfg.EXPORT_MODE == "net_metering":
        credited = np.minimum(imp_m, exp_m)
        surplus = exp_m - credited
        revenue = credited * credit_price_eur() + surplus * spot_price_eur()
    elif cfg.EXPORT_MODE == "spot_only":
        revenue = exp_m * spot_price_eur()
    else:
        revenue = np.zeros_like(exp_m)

    import_cost = imp_m.sum() * import_price_eur()
    return dict(grid_import_kwh=imp_m.sum(), grid_export_kwh=exp_m.sum(),
                grid_import_cost_eur_yr=import_cost,
                export_revenue_eur_yr=revenue.sum(),
                grid_net_cost_eur_yr=import_cost - revenue.sum())
