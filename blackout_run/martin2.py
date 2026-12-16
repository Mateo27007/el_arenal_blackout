from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

# ---------- Setup ----------
BASE = Path(__file__).resolve().parent              # folder containing this script
out_dir = BASE / "results" / "martin"
out_dir.mkdir(parents=True, exist_ok=True)

RESERVES = [0.0, 0.5]

SETUPS = ["Minimum_investement",
          "Best_Investment_trade-off", "Economic_Optimum", "Maximum_Autonomy"]
df = pd.read_csv(BASE / "results" / "events.csv")
available = sorted(df["setup"].unique())
unknown = [s for s in SETUPS if s not in available]
if unknown:
    raise ValueError(f"Unknown setup(s): {unknown}. Available: {available}")

df = df[df["reserve"].isin(RESERVES) & df["setup"].isin(SETUPS)].copy()
df["blackout"] = df["unserved_kwh"] > 0

setups = SETUPS                                      # keeps your order
colors = dict(zip(setups, plt.cm.viridis(np.linspace(0, 1, len(setups)))))

def pretty(sc):                                     # "18h_6h" -> "6pm_6h"
    start, dur = sc.split("_")
    h = int(start[:-1])
    return f"{h % 12 or 12}{'am' if h < 12 else 'pm'}_{dur}"


# ---------- Stats ----------
stats = (
    df.groupby(["scenario", "reserve", "setup"])
      .agg(
          blackout_prob_pct=("blackout", "mean"),
          mean_unserved_kwh=("unserved_kwh", "mean"),
          mean_unserved_if_blackout_kwh=("unserved_kwh",
                                         lambda s: s[s > 0].mean()),
      )
      .fillna(0)
      .reset_index()
)
stats["blackout_prob_pct"] *= 100
stats["scenario_label"] = stats["scenario"].map(pretty)

print(stats.to_string(index=False, float_format="%.2f"))
stats.to_csv(out_dir / "martin_blackout_stats.csv", index=False)

# ---------- Fig 1: sorted unserved energy per scenario ----------
for scenario, d_sc in df.groupby("scenario"):
    fig, axes = plt.subplots(1, len(RESERVES), sharey=True,
                             figsize=(6 * len(RESERVES), 5))
    axes = np.atleast_1d(axes)

    for ax, reserve in zip(axes, RESERVES):
        for setup in setups:
            g = d_sc[(d_sc["reserve"] == reserve) & (d_sc["setup"] == setup)]
            y = np.sort(g["unserved_kwh"].to_numpy())[::-1]   # descending
            x = np.arange(1, len(y) + 1)                      # day rank
            ax.plot(x, y, color=colors[setup], label=setup, lw=1.8)

            blackout_days = y[y > 0]
            if len(blackout_days):
                m = blackout_days.mean()
                ax.axhline(m, color=colors[setup], ls="--", lw=1, alpha=0.8)
                ax.text(365, m, f"{m:.1f} kWh", color=colors[setup],
                        ha="right", va="bottom", fontsize=8)

        ax.set_title(f"Scenario {scenario}, State of charge {reserve:.0%}")
        ax.set_xlabel("Days sorted by unserved energy")
        ax.set_xlim(1, 365)
        ax.grid(alpha=0.3)

    axes[0].set_ylabel("Unserved energy [kWh]")
    axes[0].legend(loc="upper right")
    fig.tight_layout()
    fig.savefig(out_dir / f"martin_{pretty(scenario)}.png", dpi=200)

# ---------- Fig 2: blackout prob + unserved energy, grouped by setup ----------
wanted = ["9am_1h", "9am_6h", "6pm_1h", "6pm_6h"]
order = [s for s in wanted if s in set(stats["scenario_label"])]
palette = {"9am_1h": "#9ECAE1", "9am_6h": "#3182BD",
           "6pm_1h": "#FDAE6B", "6pm_6h": "#E6550D"}
sc_colors = {sc: palette[sc] for sc in order}

metrics = [
    ("blackout_prob_pct", "Mini-grid blackout probability [% of days]", "%.1f%%"),
    ("mean_unserved_if_blackout_kwh", "Mean unserved energy\nper blackout [kWh]", "%.1f"),
]


def plot_by_setup(reserve):
    sub = stats[stats["reserve"] == reserve]
    fig, axes = plt.subplots(2, 1, sharex=True, figsize=(max(10, 3.2 * len(setups)), 8))
    n = len(order)
    w = 0.8 / n
    xs = np.arange(len(setups))

    for ax, (col, ylabel, fmt) in zip(axes, metrics):
        pivot = (sub.pivot(index="setup", columns="scenario_label", values=col)
                    .reindex(index=setups, columns=order))
        for i, sc in enumerate(order):
            bars = ax.bar(xs + (i - (n - 1) / 2) * w, pivot[sc], w,
                          color=sc_colors[sc], label=sc)
            ax.bar_label(bars, fmt=fmt, fontsize=7, padding=2)
        ax.set_ylabel(ylabel)
        ax.grid(axis="y", alpha=0.3)

    axes[0].set_title(f"Mini-grid blackout probability and unserved energy by setup, "
                      f"State of charge {reserve:.0%}")
    axes[0].set_ylim(0, 105)
    axes[0].tick_params(labelbottom=True)            # setup names under the top plot too
    axes[0].legend(title="Scenario", loc="center left",
                bbox_to_anchor=(1.01, 0.5), frameon=False)   # outside, on the right
    axes[1].margins(y=0.12)
    axes[1].set_xticks(xs)
    labels = [s.replace("_", "\n").replace(" ", "\n") for s in setups]
    axes[1].set_xticklabels(labels)
    axes[1].set_xlabel("Setup")

    fig.tight_layout()
    fig.savefig(out_dir / f"martin_blackout_by_setup_reserve{round(reserve * 100)}.png",
                dpi=200, bbox_inches="tight")        # keeps the outside legend in the PNG


for r in RESERVES:
    plot_by_setup(r)

