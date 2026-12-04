"""Draw the audit-only detection curves from the seed-block estimates."""
import csv
from pathlib import Path
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

source = Path(sys.argv[1])
output = Path(sys.argv[2])
rows = list(csv.DictReader(source.open()))
styles = {
    "model_conflicts": ("Model-derived", "#0072B2", "-"),
    "random": ("Random", "#D55E00", "--"),
    "canonical_independence": ("Sleep-set DFS", "#009E73", "-."),
    "nominal": ("Nominal", "#53565A", ":"),
}
plt.rcParams.update({"font.size": 9, "pdf.fonttype": 42,
                     "axes.spines.top": False, "axes.spines.right": False})
fig, ax = plt.subplots(figsize=(4.5, 2.85), layout="constrained")
for key, (label, color, style) in styles.items():
    data = [r for r in rows if r["method"] == key]
    x = [int(r["budget"]) for r in data]
    values = lambda name: [100*int(r[name])/int(r["trials"]) for r in data]
    ax.fill_between(x, values("low"), values("high"), color=color, alpha=.14)
    ax.plot(x, values("detected"), label=label, color=color, linestyle=style,
            linewidth=1.5)
ax.set(xlabel="Completed replays", ylabel="Qualified trials detected (%)",
       xlim=(1,16), ylim=(0,103), xticks=[1,2,4,8,12,16],
       yticks=[0,25,50,75,100])
ax.grid(axis="y", linewidth=.4, alpha=.45)
ax.legend(loc="lower right", frameon=False, fontsize=8)
fig.savefig(output)
