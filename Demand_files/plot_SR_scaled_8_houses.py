import pandas as pd
import matplotlib.pyplot as plt

df = pd.read_csv("Profile_SR_scaled_8houses.csv")

df["time"] = pd.to_datetime(df["time"])

daily_mean_profile = (
    df.groupby(df["time"].dt.hour)["Profile_SR_8_houses"]
    .mean()
    .reset_index()
)
daily_mean_profile.columns = ["hour", "mean_kW"]
print(daily_mean_profile)
daily_mean_profile.to_csv("Daily_Mean_Profile_8houses.csv", index=False)

plt.figure(figsize=(10, 5))
plt.plot(daily_mean_profile["hour"], daily_mean_profile["mean_kW"], marker="o")
plt.title("Mean daily profil for 8 houses")
plt.xlabel("Hours")
plt.ylabel("Mean power (kW)")
plt.xticks(range(0, 24))
plt.grid(True, linestyle="--", alpha=0.6)
plt.show()