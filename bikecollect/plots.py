"""The five planned figures: density maps, density distributions, category and protection shares, component maps, sensitivity."""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.collections import LineCollection

CITIES = ("Amsterdam", "Copenhagen")
COLORS = {"Amsterdam": "#1b6ca8", "Copenhagen": "#c0392b"}


def _save(fig, folder, name):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return path


def density_maps(work, folder):
    grids = {c: work[c]["arrays"]["primary"]["L"].reshape(8, 8) for c in CITIES}
    vmax = max(g.max() for g in grids.values())
    fig, axes = plt.subplots(1, 2, figsize=(9, 4.3))
    for ax, c in zip(axes, CITIES):
        im = ax.imshow(grids[c], origin="lower", vmin=0, vmax=vmax, cmap="viridis", extent=(0, 8, 0, 8))
        ax.set_title(f"{c} (mean {grids[c].mean():.2f} km/km²)")
        ax.set_xlabel("km east of core corner")
        ax.set_ylabel("km north of core corner")
    fig.colorbar(im, ax=axes, label="facility length density, km per km² (common scale)", shrink=0.85)
    fig.suptitle("Mapped cycling-facility density per 1 km cell, latest valid pair. Data: OpenStreetMap contributors (ODbL)", fontsize=9)
    return _save(fig, folder, "1_density_maps.png")


def density_distributions(work, folder):
    fig, ax = plt.subplots(figsize=(6, 4))
    data = [work[c]["arrays"]["primary"]["L"] for c in CITIES]
    ax.boxplot(data, showfliers=False)
    ax.set_xticks([1, 2], CITIES)
    for i, (c, d) in enumerate(zip(CITIES, data), start=1):
        ax.scatter(np.random.RandomState(1).normal(i, 0.05, len(d)), d, s=12, color=COLORS[c], alpha=0.7)
    ax.set_ylabel("km per km² (64 cells per city)")
    ax.set_title("Cell density distributions")
    return _save(fig, folder, "2_density_distributions.png")


def category_shares(res, folder):
    cats = ["separate_path", "shared_path", "road_lane", "road_track", "crossing", "cycle_street"]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.8))
    for ax, key, labels in ((axes[0], "category", cats), (axes[1], "protection", ["P", "U", "X"])):
        bottoms = np.zeros(2)
        for lab in labels:
            vals = []
            for c in CITIES:
                s = res["cities"][c]["variants"]["primary"]
                if key == "protection":
                    vals.append(s[f"{lab}_km"])
                else:
                    vals.append(res["cities"][c]["category_km"].get(lab, 0))
            vals = np.array(vals)
            tot = np.array([res["cities"][c]["variants"]["primary"]["L_km"] for c in CITIES])
            ax.bar(CITIES, 100 * vals / tot, bottom=bottoms, label=lab)
            bottoms += 100 * vals / tot
        ax.set_ylabel("% of facility length L")
        ax.set_title("By category" if key == "category" else "By protection (P, U, X)")
        ax.legend(fontsize=7)
    return _save(fig, folder, "3_category_and_protection_shares.png")


def component_maps(work, folder):
    fig, axes = plt.subplots(1, 2, figsize=(11, 5.2))
    for ax, c in zip(axes, CITIES):
        w = work[c]
        segs, cols = [], []
        for e in w["edges"]:
            segs.append(np.array(e.line.coords))
            cols.append("#1b6ca8" if e.component == 1 else "#e67e22" if (e.component or 0) <= 5 else "#999999")
        ax.add_collection(LineCollection(segs, colors=cols, linewidths=0.6))
        a = w["area"]
        for box, st in ((a.core, "k-"), (a.context, "k--")):
            x, y = box.exterior.xy
            ax.plot(x, y, st, linewidth=0.8)
        ax.set_xlim(a.x0 - a.context_half, a.x0 + a.context_half)
        ax.set_ylim(a.y0 - a.context_half, a.y0 + a.context_half)
        ax.set_aspect("equal")
        ax.set_title(f"{c}", fontsize=11)
        ax.set_xticks([]); ax.set_yticks([])
    fig.suptitle("Facility network components (solid box = core, dashed = 1 km buffer): blue largest, orange next four, grey others", fontsize=9)
    return _save(fig, folder, "4_component_maps.png")


def sensitivity_plot(res, folder):
    rows = res["sensitivity"]
    dkeys = [k for k in rows if "density_diff" in rows[k]]
    dvals = [rows[k]["density_diff"] if not k.startswith("grid_") else rows[k]["median_diff"] for k in dkeys]
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.4), sharey=False)
    axes[0].barh(dkeys, dvals, color=["#c0392b" if v > 0 else "#1b6ca8" for v in dvals])
    axes[0].axvline(0, color="k", linewidth=0.8)
    axes[0].set_title("Density difference, Copenhagen minus Amsterdam (km/km²)\ngrid rows: difference of median cell density", fontsize=9)
    pk = [k for k in rows if rows[k].get("protection_diff_pp") is not None and k != "strict_reading"]
    axes[1].barh(pk, [rows[k]["protection_diff_pp"] for k in pk], color="#555555")
    axes[1].axvline(0, color="k", linewidth=0.8)
    axes[1].set_title("Protected share P/(P+U), Copenhagen minus Amsterdam (pp)\nstrict reading omitted: only %.0f%% / %.0f%% of length is classified"
                      % tuple(res["sensitivity"]["strict_reading"]["known_share_pct"]), fontsize=9)
    fig.tight_layout()
    return _save(fig, folder, "5_sensitivity.png")


def make_all(res, work, folder):
    for c in CITIES:
        cats = {}
        for e in work[c]["edges"]:
            for f in e.facilities:
                if f.in_length:
                    cats[f.category] = cats.get(f.category, 0) + e.core_length / 1000
        res["cities"][c]["category_km"] = cats
    return [density_maps(work, folder), density_distributions(work, folder), category_shares(res, folder),
            component_maps(work, folder), sensitivity_plot(res, folder)]
