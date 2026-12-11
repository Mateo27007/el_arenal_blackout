# -*- coding: utf-8 -*-
"""
Pre-run check: prints the prices and settings that WILL be used, before any simulation.

  python precheck.py            -> check for the setups in config.SETUPS
  (imported)                    -> minigrid_LCOE_PV_Batt.py calls show(...) before the sweep
                                   and asks for confirmation; run_resilience.py calls it
                                   without asking.

What it prints:
  1. tariffs (import / export regime, what is written to the yaml as 'feed_in_subsidy')
  2. investment costs and lifetimes
  3. battery / inverter sizing rules
  4. what minigrid.yaml holds NOW versus what the sweep will write into it
  5. every system that will be simulated, with investment and annualised CAPEX
  6. warnings
"""
import os
import sys

import pandas as pd
import yaml

import config as cfg
import economics as ec

YAML_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "minigrid.yaml")


def _line(char="-", n=78):
    print(char * n)


def _header(title):
    print()
    _line("=")
    print(title)
    _line("=")


def _yaml_now():
    try:
        with open(YAML_FILE) as f:
            return yaml.safe_load(f)
    except Exception:
        return None


def _peak_load():
    try:
        import dispatch as dp
        df = dp.load_inputs()
        return float(df["load_kw"].max()), df
    except Exception as exc:
        print(f"\nWARNING: could not read the input files ({exc}).")
        print("         Peak load unknown -> inverter count is sized from PV only.")
        return 0.0, None


def show(sweep=None, peak_kw=None, ask=False):
    """
    sweep : None (use config.SETUPS) or dict(pv_values=[kWp,...], mod_values=[n,...])
    peak_kw : hourly peak load [kW]; read from the input files if None
    ask : if True, ask for confirmation before returning
    """
    warnings = []
    imp = ec.import_price_eur()
    exp_dispatch = ec.dispatch_export_price_eur()

    # ---- 1) tariffs -------------------------------------------------------------
    _header("1) TARIFFS")
    print(f"Exchange rate               : {cfg.FX_COP_PER_EUR:,.0f} COP/EUR")
    print(f"Import price                : {cfg.IMPORT_PRICE_COP:,.2f} COP/kWh = {imp:.4f} EUR/kWh")
    print(f"Export regime (EXPORT_MODE) : {cfg.EXPORT_MODE}")
    if cfg.EXPORT_MODE == "net_metering":
        print(f"  credited exports (<= monthly imports) : "
              f"{cfg.NET_METERING_CREDIT_FRACTION:.0%} of import = {ec.credit_price_eur():.4f} EUR/kWh")
        print(f"  surplus beyond monthly imports (spot) : "
              f"{cfg.SPOT_PRICE_COP:,.0f} COP/kWh = {ec.spot_price_eur():.4f} EUR/kWh")
        warnings.append("EXPORT_MODE is 'net_metering': exported PV energy EARNS money "
                        "(credit against imports). For 'no feed-in at all' set EXPORT_MODE = 'zero'.")
    elif cfg.EXPORT_MODE == "spot_only":
        print(f"  every exported kWh at spot            : "
              f"{cfg.SPOT_PRICE_COP:,.0f} COP/kWh = {ec.spot_price_eur():.4f} EUR/kWh")
        warnings.append("EXPORT_MODE is 'spot_only': exports still earn the spot price. "
                        "For 'no feed-in at all' set EXPORT_MODE = 'zero'.")
    else:
        print("  exports earn NOTHING (zero feed-in)")
    print(f"-> value written to yaml 'pv.feed_in_subsidy' (dispatch only): {exp_dispatch:.4f} EUR/kWh")
    print(f"-> value written to yaml 'energy_cost.electricity.market'     : {imp:.4f} EUR/kWh")
    if exp_dispatch > imp * cfg.EFF_IN * cfg.EFF_OUT:
        warnings.append("Export price is above the round-trip value of storing: the rule-based "
                        "dispatch in run_resilience.py is no longer cost-optimal.")

    # ---- 2) investment costs ------------------------------------------------------
    _header("2) INVESTMENT COSTS")
    inv_eur = cfg.INVERTER_COP_PER_UNIT / cfg.FX_COP_PER_EUR
    batt_kwh_cost = cfg.BATT_CAPEX_EUR_PER_MODULE / cfg.BATT_MODULE_KWH
    print(f"PV        : {cfg.PV_CAPEX_EUR_PER_KWP:,.0f} EUR/kWp, O&M {cfg.PV_OPEX_EUR_PER_KWP_YR:.1f} EUR/kWp/yr, "
          f"life {cfg.PV_LIFETIME_YR} y")
    print(f"Battery   : {cfg.BATT_CAPEX_EUR_PER_MODULE:,.0f} EUR per {cfg.BATT_MODULE_KWH} kWh module "
          f"(= {batt_kwh_cost:.0f} EUR/kWh nominal), life {cfg.BATT_LIFETIME_YR} y")
    print(f"Inverter  : {cfg.INVERTER_COP_PER_UNIT:,.0f} COP per {cfg.INVERTER_UNIT_KW:g} kW unit "
          f"= {inv_eur:,.0f} EUR (= {inv_eur / cfg.INVERTER_UNIT_KW:.0f} EUR/kW), life {cfg.INVERTER_LIFETIME_YR} y")
    print(f"Discount rate: {cfg.DISCOUNT_RATE:.1%}"
          + ("  (0 -> annual cost = investment / lifetime)" if cfg.DISCOUNT_RATE == 0 else ""))

    # ---- 3) sizing ----------------------------------------------------------------
    _header("3) BATTERY / INVERTER SIZING")
    print(f"Battery module : {cfg.BATT_MODULE_KWH} kWh nominal, {cfg.BATT_USABLE_FRACTION:.0%} usable "
          f"({cfg.BATT_MODULE_KWH * cfg.BATT_USABLE_FRACTION:.2f} kWh), {cfg.BATT_MODULE_KW} kW per module")
    print(f"Efficiency     : in {cfg.EFF_IN}, out {cfg.EFF_OUT}")
    print(f"Inverter unit  : {cfg.INVERTER_UNIT_KW:g} kW AC, max {cfg.INVERTER_MAX_PV_KWP_PER_UNIT} kWp PV per unit, "
          f"load margin x{cfg.INVERTER_LOAD_MARGIN}")
    print(f"Unit override  : {cfg.INVERTER_UNITS_OVERRIDE}  (None = automatic)")
    print("Battery power  : min(inverter kW, modules x module kW)")

    # ---- 4) yaml now vs. to be written ----------------------------------------------
    peak, _ = (peak_kw, None) if peak_kw is not None else _peak_load()
    if sweep is not None:
        _header("4) minigrid.yaml: CURRENT VALUES vs. VALUES THE SWEEP WILL WRITE")
        doc = _yaml_now()
        if doc is None:
            print(f"(could not read {YAML_FILE})")
        else:
            cur_mkt = doc.get("energy_cost", {}).get("electricity", {}).get("market")
            cur_fit = doc.get("pv", {}).get("feed_in_subsidy")
            print(f"energy_cost.electricity.market : now {cur_mkt}  ->  will be {imp:.4f}")
            print(f"pv.feed_in_subsidy             : now {cur_fit}  ->  will be {exp_dispatch:.4f}")
            print("(pv size, battery capacity and power are rewritten for every run)")
            if cur_fit is not None and abs(float(cur_fit) - exp_dispatch) > 1e-6:
                warnings.append(f"The yaml currently holds feed_in_subsidy = {cur_fit}, "
                                f"but this run will overwrite it with {exp_dispatch:.4f}.")
            for k in ("demand_rate", "eeg_levy", "slp_price", "surcharge"):
                v = doc.get("energy_cost", {}).get("electricity", {}).get(k)
                if v not in (0, 0.0, None):
                    warnings.append(f"yaml energy_cost.electricity.{k} = {v} (not zero; "
                                    f"may add to the import price inside MTRESS).")

    # ---- 5) systems to simulate -------------------------------------------------------
    _header("5) SYSTEMS THAT WILL BE SIMULATED")
    if sweep is None:
        setups = list(cfg.SETUPS.items())
        print(f"{len(setups)} setups from config.SETUPS x {len(cfg.RESERVE_LEVELS)} reserve levels "
              f"x {len(cfg.SCENARIOS)} blackout scenarios x every day")
    else:
        setups = [(f"PV{kwp:g}_{m}mod", dict(pv_kwp=float(kwp), n_modules=int(m)))
                  for m in sweep["mod_values"] for kwp in sweep["pv_values"]]
        print(f"{len(setups)} MTRESS runs  ({len(sweep['mod_values'])} battery sizes x "
              f"{len(sweep['pv_values'])} PV sizes)")
    print(f"Hourly peak load used for inverter sizing: {peak:.2f} kW")

    rows = []
    for name, s in setups:
        sd = ec.resolve_system(s, peak)
        cx = ec.capex_annual(sd)
        rows.append(dict(setup=name, PV_kWp=sd["pv_kwp"], modules=sd["n_modules"],
                         batt_nom_kWh=round(sd["nominal_kwh"], 2), batt_kW=round(sd["batt_kw"], 2),
                         inv_units=sd["inverters"], inv_kW=sd["inv_kw"],
                         invest_EUR=round(cx["invest_total_eur"]),
                         capex_EUR_yr=round(cx["capex_total_eur_yr"]),
                         PV_OM_EUR_yr=round(cx["pv_om_eur_yr"])))
    table = pd.DataFrame(rows)
    pd.set_option("display.width", 200, "display.max_columns", 20, "display.max_rows", 200)
    print(table.to_string(index=False))

    if sweep is not None and cfg.INVERTER_UNITS_OVERRIDE is None:
        steps = table.groupby("PV_kWp")["inv_units"].first()
        if steps.nunique() > 1:
            warnings.append("The inverter count changes along the PV axis "
                            f"({dict(steps)}): expect cost steps in the sweep.")

    # ---- 6) warnings ----------------------------------------------------------------------
    _header("6) THINGS TO CHECK")
    if cfg.DISCOUNT_RATE == 0:
        warnings.append("DISCOUNT_RATE = 0: no financing cost, no discounting of replacements.")
    for w in warnings:
        print(f"- {w}")
    if not warnings:
        print("(none)")
    _line("=")

    if ask and "--yes" not in sys.argv:
        try:
            ans = input("\nContinue with these settings? [y/N] ").strip().lower()
        except EOFError:
            ans = ""
        if ans not in ("y", "yes"):
            print("Aborted.")
            sys.exit(0)
    return table


if __name__ == "__main__":
    show()
