# -*- coding: utf-8 -*-
"""
Blackout resilience analysis.

For every setup (PV + battery) and every reserve strategy:
  1. simulate the normal grid-connected year once  -> SoC at every hour + annual cost
  2. for every blackout scenario (start hour, duration) and EVERY day of the year,
     start from the SoC at that moment and simulate the islanded outage
  3. aggregate: survival probability, unserved energy, served fraction, + cost metrics

Outputs (folder results/):
  events.csv   one row per blackout event
  summary.csv  per setup x reserve x scenario
  overall.csv  per setup x reserve: combined resilience score + cost metrics
"""
import numpy as np
import pandas as pd

import config as cfg
import dispatch as dp


def main():
    cfg.OUT_DIR.mkdir(exist_ok=True)

    df = dp.load_inputs()
    idx = df.index
    n = len(df)
    load = df["load_kw"].to_numpy()
    pv_norm = df["pv_kw_per_kwp"].to_numpy()
    hour_of_day = idx.hour.to_numpy()

    print(f"Input: {n} hourly steps, {idx[0]} -> {idx[-1]}")
    print(f"Annual demand: {load.sum():.0f} kWh, mean load {load.mean():.2f} kW, "
          f"peak {load.max():.2f} kW")
    print(f"PV yield: {pv_norm.sum():.0f} kWh/kWp/yr\n")

    events = []
    annual_rows = []

    for name, s in cfg.SETUPS.items():
        kwp, cap = s["pv_kwp"], s["batt_kwh"]
        p_kw = cap / cfg.C_RATE_H
        pv = pv_norm * kwp
        reserves = cfg.RESERVE_LEVELS if cap > 0 else [0.0]

        for r in reserves:
            year = dp.simulate_year(load, pv, cap, p_kw, r)
            costs = dp.annual_costs(kwp, cap, year)
            annual_rows.append(dict(setup=name, pv_kwp=kwp, batt_kwh=cap, batt_kw=p_kw,
                                    reserve=r,
                                    grid_import_kwh=year["grid_import_kwh"],
                                    grid_export_kwh=year["grid_export_kwh"],
                                    **costs))

            soc_start = year["soc_start"]
            for scen, (h0, dur) in cfg.SCENARIOS.items():
                starts = np.where(hour_of_day == h0)[0]
                starts = starts[starts + dur <= n]          # window must fit in the data
                for t in starts:
                    res = dp.simulate_blackout(soc_start[t], load[t:t + dur],
                                               pv[t:t + dur], cap, p_kw)
                    events.append(dict(
                        setup=name, reserve=r, scenario=scen,
                        start_time=idx[t],
                        soc_start_frac=(soc_start[t] / cap) if cap > 0 else 0.0,
                        demand_kwh=res["demand_kwh"],
                        unserved_kwh=res["unserved_kwh"],
                        served_frac=1.0 - res["unserved_kwh"] / res["demand_kwh"],
                        survived=res["unserved_kwh"] <= cfg.SURVIVAL_TOL_KWH,
                        hours_supplied=res["hours_supplied"],
                    ))
            print(f"done: {name:12s} reserve={r:4.2f}  total cost {costs['total_cost_eur_yr']:8.1f} EUR/yr")

    ev = pd.DataFrame(events)
    annual = pd.DataFrame(annual_rows)

    # ---- per scenario summary -------------------------------------------------
    grp = ev.groupby(["setup", "reserve", "scenario"])
    summary = grp.agg(
        n_events=("survived", "size"),
        survival_prob=("survived", "mean"),
        mean_unserved_kwh=("unserved_kwh", "mean"),
        p95_unserved_kwh=("unserved_kwh", lambda x: np.percentile(x, 95)),
        max_unserved_kwh=("unserved_kwh", "max"),
        mean_served_frac=("served_frac", "mean"),
        min_served_frac=("served_frac", "min"),
        mean_soc_start_frac=("soc_start_frac", "mean"),
    ).reset_index()

    # ---- combined score per setup x reserve + cost ----------------------------
    w = summary["scenario"].map(cfg.SCENARIO_WEIGHTS)
    summary["_w"] = w / w.groupby([summary["setup"], summary["reserve"]]).transform("sum")
    overall = (summary.assign(sp=summary["survival_prob"] * summary["_w"],
                              sf=summary["mean_served_frac"] * summary["_w"],
                              eu=summary["mean_unserved_kwh"] * summary["_w"])
               .groupby(["setup", "reserve"])[["sp", "sf", "eu"]].sum()
               .rename(columns={"sp": "survival_prob_weighted",
                                "sf": "served_frac_weighted",
                                "eu": "mean_unserved_kwh_weighted"})
               .reset_index())
    summary = summary.drop(columns="_w")

    overall = overall.merge(annual, on=["setup", "reserve"])

    # ---- cost of the reserve strategy vs pure economic dispatch ----------------
    base = (overall[overall["reserve"] == 0.0]
            .set_index("setup")[["total_cost_eur_yr", "survival_prob_weighted", "served_frac_weighted"]]
            .add_suffix("_econ"))
    overall = overall.merge(base, left_on="setup", right_index=True)
    overall["extra_cost_eur_yr"] = overall["total_cost_eur_yr"] - overall["total_cost_eur_yr_econ"]
    overall["extra_cost_pct"] = 100 * overall["extra_cost_eur_yr"] / overall["total_cost_eur_yr_econ"]
    overall["delta_survival_pp"] = 100 * (overall["survival_prob_weighted"]
                                          - overall["survival_prob_weighted_econ"])
    with np.errstate(divide="ignore", invalid="ignore"):
        overall["eur_per_pp_survival"] = np.where(overall["delta_survival_pp"] > 0,
                                                  overall["extra_cost_eur_yr"] / overall["delta_survival_pp"],
                                                  np.nan)
    overall = overall.drop(columns=[c for c in overall.columns if c.endswith("_econ")])

    ev.to_csv(cfg.OUT_DIR / "events.csv", index=False)
    summary.to_csv(cfg.OUT_DIR / "summary.csv", index=False)
    overall.to_csv(cfg.OUT_DIR / "overall.csv", index=False)

    pd.set_option("display.width", 200, "display.max_columns", 30)
    print("\n=== Per scenario (reserve = 0, pure economic dispatch) ===")
    print(summary[summary["reserve"] == 0.0]
          [["setup", "scenario", "survival_prob", "mean_unserved_kwh",
            "p95_unserved_kwh", "mean_served_frac"]].round(3).to_string(index=False))
    print("\n=== Overall (weighted over scenarios) ===")
    print(overall[["setup", "reserve", "total_cost_eur_yr", "lcoe_eur_kwh",
                   "survival_prob_weighted", "served_frac_weighted",
                   "extra_cost_eur_yr", "eur_per_pp_survival"]].round(3).to_string(index=False))
    print(f"\nSaved to {cfg.OUT_DIR}")


if __name__ == "__main__":
    main()
