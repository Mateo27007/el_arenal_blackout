# -*- coding: utf-8 -*-

"""
SPDX-FileCopyrightText: Phillip Wendt

SPDX-License-Identifier: MIT
"""
import os
from oemof.solph import views
import pandas as pd
from mtress.run_mtress import run_mtress
from scipy import interpolate
import matplotlib.pyplot as plt
import numpy as np
import yaml
import time


## Variables to declare

# --- Photovoltaic Panels ---
# Square meters of PV panes
pv_min = 10
pv_max = 100
pv_step = 10
# cost per qm PV:
kwp_per_qm = 0.250 # this factor is required for normalizing pv production per kWp
lifetime_PV = 25 # lifetime of PV modules in years (moved here from function "opti_el_supply")
cost_per_qm = 250 + 2 * lifetime_PV # CAPEX 1000€/kWp + OPEX 16€/kWp/year
# efficiency:
pv_eff = 0.22 # Module efficiency, typically around 18-23%
PR = 0.85 # System performance ratio, incl. all losses after the module, typically around 80-90%
# -----

# --- Inverters (8 kW modular scaling) ---
dc_ac_ratio = 1.2
inverter_unit_kw = 8
inverter_unit_cost = 2500 # EUR per 8 kW inverter
lifetime_inverter = 12
# -----

# ---Electric Storage---
# Capacity in kWh
storage_min = 5
storage_max = 40
storage_step = 5
# -----


# how many days to run model?
start_day = 1
days_to_run = 365
#infer_last_interval = True
#pause before first run
pause_time = 1

# enable plots?
enable_mg_plots = False
enable_output_timeseries = True

# name of output file for analysis
# (Change if you simulate a different month! Files with identical names get overwritten!)
results_filename = 'results_mini_grid_year_0.10.csv'
# This below is the results file for the dynamic plots, uncomment it to see the flows of your chosen configuration in detail
results_filename_dyn = 'DYN_results_mini_grid_Jan.csv'
############################################

# days times hours per day,times intervals per hour
first_time_step = int(round((start_day*24)-23)) # multiply times 24 h/day IF you want to run starting from other than day 1
last_time_step = first_time_step + int(round((days_to_run * 24)))

# Hard-coded locations of input files (DO NOT CHANGE)
dir_path = os.path.dirname(os.path.realpath(__file__))
yaml_file_name = os.path.join(dir_path, "minigrid.yaml")
radiation_file = os.path.join(dir_path, "radiation_Wm-2.xls")
input_file = os.path.join(dir_path, "Profile_SR_scaled_12houses.csv")

# Functions to extract data from files and to run model

def calculate_radiation_data():
    # Interpolates the radiation data supplied in a file to 15 min intervals, adapting the data to the format used in
    # MTRESS in the process.
    radiation_data = pd.read_excel(os.path.join(dir_path, radiation_file), parse_dates=True)
    #radiation_data = pd.read_csv(radiation_file, comment='#', sep=',', parse_dates=True, skiprows=8, nrows=8760)
    radiation_data['time'] = pd.to_datetime(radiation_data['time'], format='%Y%m%d:%H11')
    # interpolate radiation data to 15min
    radiation_data = radiation_data.set_index(radiation_data['time'])#.resample('15min').interpolate(method='linear')
    radiation_data.to_csv(os.path.join(dir_path, "radiation_data.csv"))
    #timeindex= radiation_data.set_index(pd.DatetimeIndex(radiation_data['time']))
    return radiation_data #, timeindex


def get_inverter_sizing(j):
    target_ac_kw = (j * kwp_per_qm) / dc_ac_ratio
    num_inverters = max(1, int(np.ceil(target_ac_kw / inverter_unit_kw)))
    total_inverter_kw = num_inverters * inverter_unit_kw
    total_inverter_cost = num_inverters * inverter_unit_cost
    return num_inverters, total_inverter_kw, total_inverter_cost


def calulate_pv_generation(radiation_data, j):
    # calculate pv generation based on the radiation data calculated before, with respect to kwp
    _, total_inverter_kw, _ = get_inverter_sizing(j)
    pv_generation = pd.DataFrame()
    pv_generation['kW'] = (((
            radiation_data['G'] * pv_eff*j*PR/(kwp_per_qm*j*1000)))).clip(upper=total_inverter_kw/(j*kwp_per_qm)) # in kWh/kWp

    # save pv generation to csv
    pv_generation.to_csv(os.path.join(dir_path, "pv_generation.csv")) # in case you enter here the pv output from a pvlib file, it needs to be normalizec by the pv_nom (or kW-peak). M
    #TRESS multiplies it with the nom capacity according to your areas and resulting nominal power in your steps defined above
    
    with open(yaml_file_name) as p:
        doc = yaml.load(p, Loader=yaml.FullLoader)
    pvcap = j*kwp_per_qm # as kWp, used as scaling factor by mtress
    doc['pv']['nominal_power'] = pvcap
    with open(yaml_file_name, 'w') as p:
        yaml.safe_dump(doc, p, default_flow_style=False) 


def read_input_data():
    # reads the input data, changing the format to datetime 
    # in the process.
    dir_path = os.path.dirname(os.path.realpath(__file__))
    csv_data = pd.read_csv(os.path.join(dir_path, input_file), parse_dates=True)

    csv_data['time'] = pd.to_datetime(csv_data['time'])#,format='%Y%m%d:%H11')
    #csv_data = csv_data.set_index('time').resample('15min').interpolate(method='linear').drop(columns=['Time'])
    #csv_data['el_1'] = csv_data['heating'] # in kW
    #csv_data['dhw'] = csv_data['dhw'] # in kW
    csv_data.to_csv(os.path.join(dir_path, "el_demand.csv"))

    # Now reads input csv file. Aggregates demand of both heating and dhw to calculate power demand. Save results as
    # dataframe

    #csv_data = pd.read_csv(os.path.join(dir_path, "input_demand.csv"),
   # comment='#', sep=',', parse_dates=True)

    aggregated_kw = pd.DataFrame()
    aggregated_kw['Time'] = pd.to_datetime(csv_data['time'], format='mixed', utc=True, )

    aggregated_kw.set_index('Time')
    aggregated_kw['kW_el_demand'] = (csv_data['Profile_SR_12_houses']) 
    aggregated_kw['kW_th_demand'] = 0
    aggregated_kw['kW_dhw_demand'] = 0
    aggregated_kw.set_index(('Time'), inplace=True) #- commenting this line changed the error!!!
    aggregated_kw.to_csv(os.path.join(dir_path, "aggregated_demand.csv"))


def calculate_storage_cap(i):
    # calculate storage size and save it to the YAML

    with open(yaml_file_name) as f:
        doc = yaml.load(f, Loader=yaml.FullLoader)
    cap = i # in kWh
    doc['battery']['capacity'] = cap
    doc['battery']['power'] = cap/5
    with open(yaml_file_name, 'w') as f:
        yaml.safe_dump(doc, f, default_flow_style=False)


def calculate_pareto(df):
    df = df.sort_values(by=['co2', 'totalCosts'])

    # Initialize an empty list to store the Pareto front solutions.
    pareto_front = []

    # Iterate through rows and add non-dominated points to the Pareto front.
    for index, row in df.iterrows():
        non_dominated = True
        to_remove = []
        for i, existing_row in enumerate(pareto_front):
            if (
                    (row['co2'] >= existing_row['co2'] and row['totalCosts'] >= existing_row['totalCosts']) or
                    (row['co2'] > existing_row['co2'] and row['totalCosts'] > existing_row['totalCosts'])
            ):
                # The new point is dominated by an existing point.
                non_dominated = False
                break
            elif (
                    (row['co2'] <= existing_row['co2'] and row['totalCosts'] <= existing_row['totalCosts']) or
                    (row['co2'] < existing_row['co2'] and row['totalCosts'] < existing_row['totalCosts'])
            ):
                # The new point dominates an existing point.
                to_remove.append(i)

        # Remove dominated solutions.
        if to_remove:
            pareto_front = [i for j, i in enumerate(pareto_front) if j not in to_remove]

        # Add the current row to the Pareto front if it's non-dominated.
        if non_dominated:
            pareto_front.append(row)

    # Create a DataFrame from the Pareto front solutions.
    pareto_front_df = pd.DataFrame(pareto_front)

    # Reset the index of the Pareto front DataFrame for a cleaner result.
    pareto_front_df = pareto_front_df.reset_index(drop=True)

    # Now, 'pareto_front_df' contains the Pareto front solutions.
    return pareto_front_df


def calculate_storage_price():
#Calculate the storage price for the different capacities
    storage_price_unit = 2000 #$/kWh
    storage_price = (storage_counter*storage_step+storage_min)*storage_price_unit #$/kWh #calculate_storage_price()
    #storage_cost = calculate_storage_cap(i)*storage_price_unit
    return storage_price    


def run_loop(radiation_data):
    # runs a loop in which the model is run several times with different storage and photovoltaic panel sizes

    results = pd.DataFrame(columns=['Storage (kWh)', 'PV size (qm)',
                                    'totalCosts', 'co2', 'opex', 'LCOE'])
    bilan_runs = []
    os.makedirs(os.path.join(dir_path, 'output'), exist_ok=True)
    
    storage_counter = 0
    run_counter = 0
    #storage_cost = (storage_counter*storage_step+storage_min)*400 #$/kWh #calculate_storage_price()
    
    if enable_mg_plots:
        plot_str = 'Yes (Caution! Plots are generated each run!)'
    else:
        plot_str = 'No'
    print(f'\n\n---Running Loop---'
          f'\n\nParameters:'
          f'\n\nMinimum storage capacity:   {storage_min} kWh  Maximum storage capacity    {storage_max} kWh  '
          f'Step size:      {storage_step} kWh'
          f'\nMinimum PV size:              {pv_min} qm       Maximum PV size:            {pv_max} qm        '
          f'Step size:      {pv_step} qm'
          f'\n\nStart day:    {start_day}'
          f'\nDays to run:  {days_to_run}'
          f'\n\nResults will be saved as:  {results_filename}'
          f'\n\nFirst run starts in {pause_time} seconds...'
          f'\n----------------------------------------\n')
    time.sleep(pause_time)
    # run mtress with different storage sizes and PV sizes
    # counters for later use:

    for i in range(storage_min, storage_max + 1, storage_step):

        storage_cost = (storage_counter*storage_step+storage_min)*400

        calculate_storage_cap(i)
        for j in range(pv_min, pv_max + 1, pv_step):
            calulate_pv_generation(radiation_data, j)

            print(f'\nRun #{run_counter + 1} '
                  f'\n----------------------------------------'
                  f'\nParemeters:\n'
                  f'\nStorage size:             {i} kWh'
                  f'\nPV size:                  {j} qm\n'
                  f'----------------------------------------\n\n')
            meta_model, totalCosts, co2_emissions, kpis = opti_el_supply(j, storage_counter, storage_cost)
            print('\n--- Run completed, extracting results ---\n')
            
            # extracts results
            keys = meta_model.energy_system.results['main'].keys()
            dfkeys = pd.DataFrame(keys)
            dfkeys.to_csv(os.path.join(dir_path, 'model_keys'))
            
            #print (aggreg_flows = meta_model.aggregate_flows.flows) - for LCOE
                        
            el_demand = extract_result_sequence(meta_model.energy_system.results['main'], 'd_el_local')#,'b_elprod'
            el_supply_from_grid = meta_model.energy_system.results['main'][('b_el_adjacent', 'b_grid_connection_in')]['sequences']['flow']            
            el_prod_PV = meta_model.energy_system.results['main'][('t_pv','b_el_pv')]['sequences']['flow']
            el_batt_disch = meta_model.energy_system.results['main'][('s_battery','b_elprod')]['sequences']['flow']
            
            el_PV_export = meta_model.energy_system.results['main'][('b_el_pv', 'b_elxprt')]['sequences']['flow']            
            el_PV_battery = meta_model.energy_system.results['main'][('b_elprod','s_battery')]['sequences']['flow']            
            el_PV_consumed = meta_model.energy_system.results['main'][('b_elprod','b_eldist')]['sequences']['flow']            
            
            el_export_total = meta_model.energy_system.results['main'][('b_elxprt','b_grid_connection_out')]['sequences']['flow']            

            #Print results to csv file for further analysis
            if enable_output_timeseries:
                data = pd.DataFrame()

                data['Demand'] = el_demand #The time index is also obtained here
                data['Supply from grid'] = el_supply_from_grid.values
                data['PV generation'] = el_prod_PV.values
                data['Batt disch (kWh)'] = el_batt_disch.values
                data['Total generation'] = data['PV generation'] + data['Batt disch (kWh)']
                data['Consumed energy'] = el_PV_consumed.values
                data['Exported energy'] = el_export_total.values
                data.to_csv(os.path.join(dir_path, 'output', f'Output data run {run_counter + 1}.csv'))
           
            # save Total annual costs in column 1, co2 in column 2 of the dataframe
            results.loc[run_counter, 'Storage (kWh)'] = i
            results.loc[run_counter, 'PV size (qm)'] = j
            results.loc[run_counter, 'totalCosts'] = totalCosts
            results.loc[run_counter, 'co2'] = co2_emissions
            results.loc[run_counter, 'opex'] = kpis['OPEX_annual_EUR_yr']
            results.loc[run_counter, 'LCOE'] = kpis['LCOE_EUR_kWh']

            bilan_runs.append({
                'Run': run_counter + 1,
                'Storage (kWh)': i,
                'PV size (qm)': j,
                **kpis
            })

            if enable_mg_plots:
                # generating plots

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

                #plt.figure()
                #plt.plot(batt_content)
                #plt.title("Storage")
                #plt.legend(labels=['Inflow', 'Outflow'])
                plt.show()
                
            run_counter = run_counter + 1
        storage_counter = storage_counter + 1

    # creates 2 plots of the same results, one with colormap based on PV panel size in qm and one
    # with colormap based on storage size in liters

    plt.figure(figsize=(16, 6))
    plt.subplot(1, 2, 1)
    plt.scatter(results['totalCosts'], results['co2'], c=results['Storage (kWh)'],
                cmap='jet', marker='+')
    pareto_front = calculate_pareto(results)
    plt.plot(pareto_front['totalCosts'], pareto_front['co2'], marker='+', color='green', alpha = 0.1)
    cbar = plt.colorbar()
    cbar.set_label('Storage Size (kWh)')

    plt.title("CO2 Emissions vs. Annual Total Costs (Colormap by Storage size)")
    plt.xlabel("Total Costs in €/year")
    plt.ylabel("CO2 emissions in Kg")

    plt.subplot(1, 2, 2)
    plt.scatter(results['totalCosts'], results['co2'], c=results['PV size (qm)'],
                cmap='jet', marker='+')

    plt.plot(pareto_front['totalCosts'], pareto_front['co2'], marker='+', color='green', alpha = 0.1)
    plt.title("CO2 emissions vs. Annual Total Costs (Colormap by PV panel size in qm)")
    cbar = plt.colorbar()
    cbar.set_label('PV Panel Size (qm)')
    plt.xlabel("Costs in €/year")
    plt.ylabel("CO2 emissions in Kg")
    plt.show()

    # save results in file
    results.to_csv(os.path.join(dir_path, results_filename))
    df_bilan = pd.DataFrame(bilan_runs)
    df_bilan.to_csv(os.path.join(dir_path, 'bilan_KPI_global.csv'), index=False, sep=';')
    df_bilan.to_excel(os.path.join(dir_path, 'bilan_KPI_global.xlsx'), index=False)

    print('\n -- All runs completed successfully --')


def opti_el_supply(j, storage_counter, storage_cost): 
    # runs the model with the defined parameters, calculating the costs and extracting the co2 emissions. Displays
    # information about this after each run, als well as information about self-sufficiency and own consumption
    lifetime_PV = 25 # lifetime of PV modules in years
    lifetime_battery = 10 # lifetime of batteries modules in years
    meta_model = run_mtress(parameters=yaml_file_name, time_range=(first_time_step, last_time_step), solver = "cbc")
    
    num_inverters, inverter_kw, capex_inv = get_inverter_sizing(j)
    capex_inv_annual = np.around(capex_inv / lifetime_inverter, 2)

    capex_pv_annual = np.around((cost_per_qm * j) / lifetime_PV, 2)
    capex_batt_annual = np.around((storage_cost) * (lifetime_PV / lifetime_battery) / lifetime_PV, 2)
    opex = meta_model.operational_costs()
    capex_only = np.around(capex_pv_annual + capex_batt_annual + capex_inv_annual, 2)
    totalCosts = np.around(capex_only + opex, 2) # these are total costs per year
    co2_emissions = meta_model.co2_emission().sum()
    own_consumption = meta_model.own_consumption() * 100
    self_sufficiency = meta_model.self_sufficiency() * 100
    
    print('\n')
    print('KPIs')
    print("Total costs {:.2f} €".format(totalCosts))
    print("CO2 Emission: {:.0f} Kg".format(co2_emissions))
    print("Own Consumption: {:.1f} %".format(own_consumption))
    print("Self Sufficiency: {:.1f} %".format(self_sufficiency))
    print("OPEX {:.2f} €".format(opex))
    print("Capex {:.2f} €".format(capex_only))
    print('\n')
    
    el_demand = meta_model.aggregate_flows(meta_model.demand_el_flows).sum()
    LCOE = totalCosts / el_demand
    print("Electricity demand: {:6.3f}".format(el_demand))
    print("LCOE {:.2f} €/kWh".format(LCOE))

    kpis = {
        'PV_nominal_power_kWp': np.around(j * kwp_per_qm, 2),
        'Inverter_count': num_inverters,
        'Inverter_power_kW': inverter_kw,
        'DC_AC_ratio_real': np.around(j * kwp_per_qm / inverter_kw, 2),
        'Battery_power_kW': np.around((storage_counter * storage_step + storage_min) / 5, 2),
        'CAPEX_PV_invest_EUR': np.around(cost_per_qm * j, 2),
        'CAPEX_Inverter_invest_EUR': np.around(capex_inv, 2),
        'CAPEX_Batt_invest_EUR': np.around(storage_cost, 2),
        'CAPEX_PV_annual_EUR_yr': capex_pv_annual,
        'CAPEX_Inverter_annual_EUR_yr': capex_inv_annual,
        'CAPEX_Batt_annual_EUR_yr': capex_batt_annual,
        'CAPEX_total_annual_EUR_yr': capex_only,
        'OPEX_annual_EUR_yr': np.around(opex, 2),
        'totalCosts': totalCosts,
        'co2': np.around(co2_emissions, 2),
        'Own_Consumption_pct': np.around(own_consumption, 2),
        'Self_Sufficiency_pct': np.around(self_sufficiency, 2),
        'El_Demand_kWh': np.around(el_demand, 3),
        'LCOE_EUR_kWh': np.around(LCOE, 4)
    }

    return meta_model, totalCosts, co2_emissions, kpis


def extract_result_sequence(results, label, resample=None):
    """
    :param results:
    :param label:
    :param resample: resampling frequency identifier (e.g. 'D')
    :return:
    """
    sequences = views.node(results, label)['sequences']
    if resample is not None:
        sequences = sequences.resample(resample).mean()
    return sequences


if __name__ == '__main__':
    # init
    # read radiation data for pv generation
    radiation_data = calculate_radiation_data()
    # read input data, keep all in MWh - only valid if no thermal flows modeled & aggregates data to calculate power demand
    read_input_data()
    # run loop
    run_loop(radiation_data)