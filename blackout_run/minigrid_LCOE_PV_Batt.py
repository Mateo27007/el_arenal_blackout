# -*- coding: utf-8 -*-

"""
SPDX-FileCopyrightText: Phillip Wendt

SPDX-License-Identifier: MIT

Sweep of PV size x battery modules with MTRESS (cost / CO2 / LCOE).

Changes vs. the previous version (all economics now live in config.py + economics.py,
shared with run_resilience.py):
  * battery sized in 5.12 kWh MODULES, usable capacity = nominal x BATT_USABLE_FRACTION
  * battery power = min(inverter power, modules x BATT_MODULE_KW)   (was capacity / 5)
  * hybrid inverter cost added (fixed units, auto-sized from peak load and PV size)
  * tariffs in COP converted with one exchange rate, written into the YAML
  * grid cost computed from the hourly import/export flows with monthly net-metering
    accounting, NOT from meta_model.operational_costs() (flat feed-in)
  * PV series (kW/kWp) and load come from the same files as the resilience analysis
    (the old G*eff*PR/(kwp_per_qm*1000) normalisation mixed 0.17 and 0.25 and gave
     ~32 % less PV than G/1000*PR)
  * PV sweep is in kWp (was m2) and its range is extended
"""
import os
import sys
import time
import warnings

# oemof.solph (inside site-packages) triggers a harmless pandas FutureWarning on every run;
# hide only that specific message so other warnings stay visible.
warnings.filterwarnings("ignore", category=FutureWarning,
                        message="Series.__getitem__ treating keys as positions")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml
from oemof.solph import views
from mtress.run_mtress import run_mtress

import config as cfg
import dispatch as dp
import economics as ec
import precheck

## Sweep definition ------------------------------------------------------------
pv_min_kwp, pv_max_kwp, pv_step_kwp = 7.5, 30.0, 2.5     # installed PV [kWp]
mod_min, mod_max = 1, 8                                  # battery modules (5.12 kWh each)

start_day = 1
days_to_run = 365
pause_time = 1

enable_mg_plots = False
enable_output_timeseries = True

results_filename = 'results_mini_grid_PV_BESS_v2.csv'
confirm_before_run = True   # print prices/settings and ask before the sweep (skip with --yes)
############################################

first_time_step = int(round((start_day * 24) - 23))
last_time_step = first_time_step + int(round((days_to_run * 24)))

dir_path = os.path.dirname(os.path.realpath(__file__))
yaml_file_name = os.path.join(dir_path, "minigrid.yaml")


# Functions ---------------------------------------------------------------------

def prepare_inputs():
    """Write the CSVs MTRESS reads (PV per kWp and aggregated demand) from the shared inputs."""
    df = dp.load_inputs()

    pv = pd.DataFrame({'kW': df['pv_kw_per_kwp'].to_numpy()}, index=df.index)
    pv.index.name = 'time'
    pv.to_csv(os.path.join(dir_path, "pv_generation.csv"))   # kW per kWp, MTRESS scales it

    agg = pd.DataFrame({'kW_el_demand': df['load_kw'].to_numpy(),
                        'kW_th_demand': 0,
                        'kW_dhw_demand': 0},
                       index=pd.DatetimeIndex(df.index).tz_localize('UTC'))
    agg.index.name = 'Time'
    agg.to_csv(os.path.join(dir_path, "aggregated_demand.csv"))
    return df


def set_yaml(system):
    """Write PV size, battery and prices of this run into minigrid.yaml."""
    with open(yaml_file_name) as f:
        doc = yaml.load(f, Loader=yaml.FullLoader)
    doc['pv']['nominal_power'] = float(system['pv_kwp'])      # kWp, scaling factor for MTRESS
    doc['pv']['feed_in_subsidy'] = float(ec.dispatch_export_price_eur())
    doc['battery']['capacity'] = float(system['usable_kwh'])  # usable kWh
    doc['battery']['power'] = float(system['batt_kw'])
    doc['energy_cost']['electricity']['market'] = float(ec.import_price_eur())
    with open(yaml_file_name, 'w') as f:
        yaml.safe_dump(doc, f, default_flow_style=False)


def calculate_pareto(df):
    df = df.sort_values(by=['co2', 'totalCosts'])
    pareto_front = []
    for index, row in df.iterrows():
        non_dominated = True
        to_remove = []
        for i, existing_row in enumerate(pareto_front):
            if ((row['co2'] >= existing_row['co2'] and row['totalCosts'] >= existing_row['totalCosts']) or
                    (row['co2'] > existing_row['co2'] and row['totalCosts'] > existing_row['totalCosts'])):
                non_dominated = False
                break
            elif ((row['co2'] <= existing_row['co2'] and row['totalCosts'] <= existing_row['totalCosts']) or
                  (row['co2'] < existing_row['co2'] and row['totalCosts'] < existing_row['totalCosts'])):
                to_remove.append(i)
        if to_remove:
            pareto_front = [i for j, i in enumerate(pareto_front) if j not in to_remove]
        if non_dominated:
            pareto_front.append(row)
    return pd.DataFrame(pareto_front).reset_index(drop=True)


def extract_result_sequence(results, label, resample=None):
    sequences = views.node(results, label)['sequences']
    if resample is not None:
        sequences = sequences.resample(resample).mean()
    return sequences


def opti_el_supply(system):
    """Run MTRESS for one configuration and compute costs/KPIs with the shared economics."""
    meta_model = run_mtress(parameters=yaml_file_name,
                            time_range=(first_time_step, last_time_step), solver="cbc")
    res = meta_model.energy_system.results['main']

    # hourly grid flows [kWh per hour]; the last row of MTRESS flow series is NaN
    imp = res[('b_el_adjacent', 'b_grid_connection_in')]['sequences']['flow'].dropna()
    exp = res[('b_elxprt', 'b_grid_connection_out')]['sequences']['flow'].reindex(imp.index).fillna(0)
    months = imp.index.month.to_numpy()

    bill = ec.grid_bill(imp.to_numpy(), exp.to_numpy(), months)
    capex = ec.capex_annual(system)
    opex = capex['pv_om_eur_yr'] + bill['grid_net_cost_eur_yr']
    totalCosts = np.around(capex['capex_total_eur_yr'] + opex, 2)

    co2_emissions = meta_model.co2_emission().sum()
    own_consumption = meta_model.own_consumption() * 100
    self_sufficiency = meta_model.self_sufficiency() * 100
    el_demand = meta_model.aggregate_flows(meta_model.demand_el_flows).sum()
    LCOE = totalCosts / el_demand

    print('\nKPIs')
    print("Total costs {:.2f} EUR/yr".format(totalCosts))
    print("  CAPEX PV {:.0f} | battery {:.0f} | inverter {:.0f} EUR/yr".format(
        capex['capex_pv_eur_yr'], capex['capex_batt_eur_yr'], capex['capex_inv_eur_yr']))
    print("  PV O&M {:.0f} | grid net {:.0f} EUR/yr (import {:.0f}, export revenue {:.0f})".format(
        capex['pv_om_eur_yr'], bill['grid_net_cost_eur_yr'],
        bill['grid_import_cost_eur_yr'], bill['export_revenue_eur_yr']))
    print("CO2 Emission: {:.0f} Kg".format(co2_emissions))
    print("Own Consumption: {:.1f} %  Self Sufficiency: {:.1f} %".format(own_consumption, self_sufficiency))
    print("Electricity demand: {:6.3f} kWh   LCOE {:.4f} EUR/kWh".format(el_demand, LCOE))

    kpis = {
        'PV_nominal_power_kWp': system['pv_kwp'],
        'Battery_modules': system['n_modules'],
        'Battery_nominal_kWh': system['nominal_kwh'],
        'Battery_usable_kWh': np.around(system['usable_kwh'], 2),
        'Battery_power_kW': np.around(system['batt_kw'], 2),
        'Inverter_units': system['inverters'],
        'Inverter_kW': system['inv_kw'],
        'CAPEX_PV_invest_EUR': np.around(system['pv_kwp'] * cfg.PV_CAPEX_EUR_PER_KWP, 2),
        'CAPEX_Batt_invest_EUR': np.around(system['n_modules'] * cfg.BATT_CAPEX_EUR_PER_MODULE, 2),
        'CAPEX_Inv_invest_EUR': np.around(system['inverters'] * cfg.INVERTER_COP_PER_UNIT / cfg.FX_COP_PER_EUR, 2),
        'CAPEX_PV_annual_EUR_yr': np.around(capex['capex_pv_eur_yr'], 2),
        'CAPEX_Batt_annual_EUR_yr': np.around(capex['capex_batt_eur_yr'], 2),
        'CAPEX_Inv_annual_EUR_yr': np.around(capex['capex_inv_eur_yr'], 2),
        'CAPEX_total_annual_EUR_yr': np.around(capex['capex_total_eur_yr'], 2),
        'PV_OM_EUR_yr': np.around(capex['pv_om_eur_yr'], 2),
        'Grid_import_cost_EUR_yr': np.around(bill['grid_import_cost_eur_yr'], 2),
        'Export_revenue_EUR_yr': np.around(bill['export_revenue_eur_yr'], 2),
        'OPEX_annual_EUR_yr': np.around(opex, 2),
        'OPEX_mtress_flat_EUR_yr': np.around(meta_model.operational_costs(), 2),  # reconciliation
        'totalCosts': totalCosts,
        'co2': np.around(co2_emissions, 2),
        'Own_Consumption_pct': np.around(own_consumption, 2),
        'Self_Sufficiency_pct': np.around(self_sufficiency, 2),
        'El_Demand_kWh': np.around(el_demand, 3),
        'LCOE_EUR_kWh': np.around(LCOE, 4),
    }
    return meta_model, totalCosts, co2_emissions, kpis


def sweep_values():
    pv_values = np.round(np.arange(pv_min_kwp, pv_max_kwp + 1e-9, pv_step_kwp), 3)
    mod_values = list(range(mod_min, mod_max + 1))
    return pv_values, mod_values


def run_loop(df_inputs):
    results = pd.DataFrame(columns=['Storage (modules)', 'Storage (kWh nominal)', 'PV size (kWp)',
                                    'inverters', 'totalCosts', 'co2', 'opex', 'LCOE'])
    bilan_runs = []
    os.makedirs(os.path.join(dir_path, 'output'), exist_ok=True)
    peak = float(df_inputs['load_kw'].max())
    ec.check_tariffs()

    pv_values, mod_values = sweep_values()
    run_counter = 0

    print(f'\n\n---Running Loop---\n'
          f'\nBattery modules: {mod_min}..{mod_max} x {cfg.BATT_MODULE_KWH} kWh'
          f'\nPV: {pv_min_kwp}..{pv_max_kwp} kWp, step {pv_step_kwp}'
          f'\nRuns: {len(pv_values) * len(mod_values)}   Days: {days_to_run}'
          f'\nImport {ec.import_price_eur():.3f} EUR/kWh, export mode {cfg.EXPORT_MODE}'
          f'\nResults: {results_filename}\n')
    time.sleep(pause_time)

    for n_mod in mod_values:
        for kwp in pv_values:
            system = ec.resolve_system(dict(pv_kwp=float(kwp), n_modules=n_mod), peak)
            set_yaml(system)

            print(f'\nRun #{run_counter + 1}\n----------------------------------------'
                  f'\nBattery: {n_mod} modules = {system["nominal_kwh"]:.2f} kWh nominal, '
                  f'{system["usable_kwh"]:.2f} kWh usable, {system["batt_kw"]:.1f} kW'
                  f'\nPV: {kwp} kWp   Inverter: {system["inverters"]} x {cfg.INVERTER_UNIT_KW} kW'
                  f'\n----------------------------------------\n')
            meta_model, totalCosts, co2_emissions, kpis = opti_el_supply(system)
            print('\n--- Run completed, extracting results ---\n')

            res = meta_model.energy_system.results['main']
            pd.DataFrame(res.keys()).to_csv(os.path.join(dir_path, 'model_keys'))

            el_demand = extract_result_sequence(res, 'd_el_local')
            el_supply_from_grid = res[('b_el_adjacent', 'b_grid_connection_in')]['sequences']['flow']
            el_prod_PV = res[('t_pv', 'b_el_pv')]['sequences']['flow']
            el_batt_disch = res[('s_battery', 'b_elprod')]['sequences']['flow']
            el_PV_export = res[('b_el_pv', 'b_elxprt')]['sequences']['flow']
            el_PV_battery = res[('b_elprod', 's_battery')]['sequences']['flow']
            el_PV_consumed = res[('b_elprod', 'b_eldist')]['sequences']['flow']
            el_export_total = res[('b_elxprt', 'b_grid_connection_out')]['sequences']['flow']

            if enable_output_timeseries:
                data = pd.DataFrame()
                data['Demand'] = el_demand
                data['Supply from grid'] = el_supply_from_grid.values
                data['PV generation'] = el_prod_PV.values
                data['Batt disch (kWh)'] = el_batt_disch.values
                data['Total generation'] = data['PV generation'] + data['Batt disch (kWh)']
                data['Consumed energy'] = el_PV_consumed.values
                data['Exported energy'] = el_export_total.values
                data.to_csv(os.path.join(dir_path, 'output', f'Output data run {run_counter + 1}.csv'))

            results.loc[run_counter, 'Storage (modules)'] = n_mod
            results.loc[run_counter, 'Storage (kWh nominal)'] = system['nominal_kwh']
            results.loc[run_counter, 'PV size (kWp)'] = kwp
            results.loc[run_counter, 'inverters'] = system['inverters']
            results.loc[run_counter, 'totalCosts'] = totalCosts
            results.loc[run_counter, 'co2'] = co2_emissions
            results.loc[run_counter, 'opex'] = kpis['OPEX_annual_EUR_yr']
            results.loc[run_counter, 'LCOE'] = kpis['LCOE_EUR_kWh']

            bilan_runs.append({'Run': run_counter + 1, **kpis})

            if enable_mg_plots:
                plt.figure()
                plt.plot(el_demand)
                plt.plot(el_prod_PV)
                plt.plot(el_supply_from_grid)
                plt.title("Demand supplied")
                plt.legend(labels=["El demand", 'PV prod', 'Electr. from grid'])

                plt.figure()
                plt.plot(el_demand)
                plt.plot(el_PV_consumed)
                plt.plot(el_batt_disch)
                plt.plot(el_supply_from_grid)
                plt.title("Demand supplied")
                plt.legend(labels=["El demand", 'PV to demand', 'Battery discharge', 'El from grid'])

                plt.figure()
                plt.plot(el_prod_PV)
                plt.plot(el_PV_export)
                plt.plot(el_PV_consumed)
                plt.plot(el_PV_battery)
                plt.title("PV_Energy flows")
                plt.legend(labels=["PV Production", 'PV Export', 'PV consumed', 'PV Battery'])
                plt.show()

            run_counter += 1

    # Two plots of the same results: colour by storage size and by PV size
    plt.figure(figsize=(16, 6))
    plt.subplot(1, 2, 1)
    plt.scatter(results['totalCosts'], results['co2'], c=results['Storage (kWh nominal)'].astype(float),
                cmap='jet', marker='+')
    pareto_front = calculate_pareto(results.astype(float))
    plt.plot(pareto_front['totalCosts'], pareto_front['co2'], marker='+', color='green', alpha=0.1)
    plt.colorbar().set_label('Battery nominal capacity (kWh)')
    plt.title("CO2 Emissions vs. Annual Total Costs (colour: battery size)")
    plt.xlabel("Total Costs in EUR/year")
    plt.ylabel("CO2 emissions in Kg")

    plt.subplot(1, 2, 2)
    plt.scatter(results['totalCosts'], results['co2'], c=results['PV size (kWp)'].astype(float),
                cmap='jet', marker='+')
    plt.plot(pareto_front['totalCosts'], pareto_front['co2'], marker='+', color='green', alpha=0.1)
    plt.title("CO2 emissions vs. Annual Total Costs (colour: PV size)")
    plt.colorbar().set_label('PV size (kWp)')
    plt.xlabel("Total Costs in EUR/year")
    plt.ylabel("CO2 emissions in Kg")
    plt.show()

    results.to_csv(os.path.join(dir_path, results_filename))
    df_bilan = pd.DataFrame(bilan_runs)
    df_bilan.to_csv(os.path.join(dir_path, 'bilan_KPI_global.csv'), index=False, sep=';')
    df_bilan.to_excel(os.path.join(dir_path, 'bilan_KPI_global.xlsx'), index=False)
    print('\n -- All runs completed successfully --')


if __name__ == '__main__':
    df_inputs = prepare_inputs()
    pv_vals, mod_vals = sweep_values()
    precheck.show(sweep=dict(pv_values=pv_vals, mod_values=mod_vals),
                  peak_kw=float(df_inputs['load_kw'].max()),
                  ask=confirm_before_run)
    run_loop(df_inputs)
