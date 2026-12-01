# Duration Curves
# Duration Curves of many Cities

#open the csv, create a pd dataframe, sort by magnitude, reorder index, plot

#Plays Free Bird Solo in my head!!!

import pandas as pd
import os

dir = 'temps'

files = os.listdir(dir)

def load_csv(path):
    return pd.read_csv(path, comment="#")

# %%
data = {}
for file in files:
    a = dir + '/' + file
    city = os.path.splitext(file.split("_")[-1])[0]
    df = load_csv(a)
    data[city]=df

city = "Sevilla"

df = data[city]

df["t2m"].plot()

# %%
df_sorted = df.sort_values(by="t2m", ascending=False).reset_index(drop=True)
df_sorted["t2m"].plot(title=f"Duration Curve of {city}",xlabel="time aggregate",ylabel=r"Temp $\degree$C")

# %%



