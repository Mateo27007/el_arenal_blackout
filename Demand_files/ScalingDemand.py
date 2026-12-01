#This file creates a scaling of a single hous profile in San Rafael 
# using a random number multiplier for each timestep
# and the Single house demand in BaseTotalDemand_SR as basis

import pandas as pd
import matplotlib.pyplot as plt
import numpy as np


input_file = "Demand_Single_House_kW.csv"
output_file = "Profile_SR_scaled_8houses.csv"

#Read input file and preparing the data for scaling
df = pd.read_csv(input_file, sep=";")

df.insert(
    0,
    "time",
    pd.date_range(
        start="2020-01-01 00:00:00",
        periods=len(df),
        freq="1h"
    )
)

df = df.drop(columns=["Column1"])
print(df.columns.tolist())
print(df.columns)
print(df.head())


# Generate truncated normally distributed multipliers
# Parameters
nb_houses=8
lower = 0.8
upper = 1.2
mean = 1
std = 0.2

# Generate normally distributed random multipliers
results = pd.DataFrame({"time": df["time"]})


total_8_houses = np.zeros(len(df))

for i in range(1, nb_houses + 1):
    multipliers = np.random.normal(loc=mean,
                                scale=std,
                                size=len(df)
                                )
    multipliers = np.clip(multipliers, lower, upper) 

    house_profile = df["DemandSingleHH_in_kW"] * multipliers
    total_8_houses += house_profile
results["Profile_SR_8_houses"] = total_8_houses
print(results.head())

# Save final aggregated demand for input in mtress2

output_profile = pd.DataFrame({
    "time": df["time"],
    "Profile_SR_8_houses": total_8_houses,
})

output_profile.to_csv(output_file, index=False)
