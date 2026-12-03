"""Step 11: how much do the results change with the main assumptions?

Run:    python run_pipeline.py --steps s11      (full study area; the height tests use the test area)
Saves:  outputs/tables/T11_sensitivity.csv, outputs/figures/F11_sensitivity.png

One assumption is changed at a time; everything else stays at its default (config.yaml, sensitivity).
  edge strip          0.3 / 0.5 / 1.0 m                 losses 1-3 re-measured on every roof
  shade limit         5 / 10 / 20% of yearly sunlight    losses 1-3 re-measured on every roof
  area per kWp        8 / 10 / 12 m2
  building confidence 0.70 / 0.762 / 0.803               approximate: shade is not recomputed, and the extra
                                                         buildings below 0.762 get the usable share of their size class
  building heights    uncertain heights -2 m / +2 m;     test area; height model and shadows recomputed.
                      random error of 2 m on every height (A uniform shift of all heights changes nothing,
                                                         because shade depends only on height differences.)
  rooftop objects     what-if with fewer / central / more assumed objects (from step 08)
"""
from __future__ import annotations

import copy

import geopandas as gpd
import numpy as np
import pandas as pd

from src import s01_buildings
from src.common import CFG, ROOT, Timer, get_logger, load_json, paths
from src.s01_buildings import COLS, fetch_raw
from src.s04_dsm import burn, grid, write
from src.s05_shadows import SOLAR, yearly_loss
from src.s07_usable_area import measure
from src.s08_energy import energy

log = get_logger("s11")
SENS = CFG["sensitivity"]
UNCERTAIN = ("raster_low_conf", "single_storey")


def totals(usable: pd.Series, pvout: float, m2_per_kwp: float | None = None) -> dict:
    e = energy(usable, pvout, m2_per_kwp)
    return {"usable_km2": usable.sum() / 1e6, "capacity_mwp": e["kwp"].sum() / 1000, "energy_gwh_yr": e["kwh_yr"].sum() / 1e6}


def full_area_tests(pvout: float) -> list[dict]:
    p = paths("full")
    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    setback, lim = CFG["usable"]["setback_m"], CFG["usable"]["irr_loss_max"]
    base, _ = measure(b, p, "full", setback, lim)
    rows = [{"assumption": "baseline", "value": "defaults", **totals(base["after_shade_m2"], pvout)}]
    for v in SENS["setback_m"]:
        if v != setback:
            a, _ = measure(b, p, "full", v, lim)
            rows.append({"assumption": "edge strip (m)", "value": v, **totals(a["after_shade_m2"], pvout)})
    for v in SENS["irr_loss_max"]:
        if v != lim:
            a, _ = measure(b, p, "full", setback, v)
            rows.append({"assumption": "shade limit (share of sunlight lost)", "value": v, **totals(a["after_shade_m2"], pvout)})
    for v in SENS["m2_per_kwp"]:
        if v != CFG["energy"]["m2_per_kwp"]:
            rows.append({"assumption": "roof area per kWp (m2)", "value": v, **totals(base["after_shade_m2"], pvout, v)})

    # building confidence: the stricter limit keeps a subset; the looser one adds buildings
    conf = b.set_index("bldg_id")["confidence"]
    share = (base.groupby("size_class")["after_shade_m2"].sum() / base.groupby("size_class")["footprint_m2"].sum())
    raw = pd.read_csv(fetch_raw(), header=None, names=COLS)
    for v in SENS["confidence_min"]:
        if v == CFG["buildings"]["confidence_min"]:
            continue
        if v > CFG["buildings"]["confidence_min"]:
            keep = base[base["bldg_id"].map(conf) >= v]
            rows.append({"assumption": "building confidence limit", "value": v, **totals(keep["after_shade_m2"], pvout)})
        else:
            saved = copy.deepcopy(CFG["buildings"])
            CFG["buildings"]["confidence_min"] = v
            try:
                looser, _ = s01_buildings.clean(raw, "full")
            finally:
                CFG["buildings"].clear()
                CFG["buildings"].update(saved)
            extra = looser[looser["in_aoi"] & ~looser["bldg_id"].isin(base["bldg_id"])]
            extra_usable = extra["footprint_m2"] * extra["size_class"].map(share)
            rows.append({"assumption": "building confidence limit", "value": v,
                         **totals(pd.concat([base["after_shade_m2"], extra_usable], ignore_index=True), pvout)})
            log.info("confidence %.2f adds %d buildings", v, len(extra))
    return rows


def height_tests(pvout: float) -> list[dict]:
    """Recompute the height model, the shadows and losses 1-3 with changed heights (test area)."""
    tier = "tierA"
    p = paths(tier)
    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    setback, lim = CFG["usable"]["setback_m"], CFG["usable"]["irr_loss_max"]
    pos = pd.read_csv(SOLAR / "sun_positions.csv")
    diffuse = load_json(SOLAR / "solar_resource.json")["nasa_diffuse_kwh_m2_yr"]
    shape, transform = grid(tier)
    base, _ = measure(b, p, tier, setback, lim)
    rows = [{"assumption": "baseline (test area)", "value": "defaults", **totals(base["after_shade_m2"], pvout)}]
    rng = np.random.default_rng(CFG["project"]["seed"])
    floor = CFG["heights"]["min_valid_m"]
    unc = b["height_src"].isin(UNCERTAIN)
    cases = [("uncertain heights (m)", -2, np.where(unc, b["height_m"] - 2, b["height_m"])),
             ("uncertain heights (m)", 2, np.where(unc, b["height_m"] + 2, b["height_m"])),
             ("random height error, sd (m)", 2, b["height_m"] + rng.normal(0, 2, len(b)))]
    work = p["interim"] / "sensitivity"
    work.mkdir(exist_ok=True)
    for name, value, h in cases:
        b2 = b.assign(height_m=np.maximum(h, floor))
        with Timer(log, f"{name} {value:+}"):
            dsm, ids = burn(b2, shape, transform)
            analysed = np.zeros(int(ids.max()) + 1, bool)
            analysed[b2.loc[b2["in_aoi"], "bldg_id"].to_numpy()] = True
            g, _, _ = yearly_loss(dsm, analysed[ids] & (ids > 0), pos, diffuse)
            write(work / "shade_loss.tif", g, transform, nodata=-1.0)
            a, _ = measure(b2, {"interim": work}, tier, setback, lim)
        rows.append({"assumption": name, "value": value, **totals(a["after_shade_m2"], pvout)})
    (work / "shade_loss.tif").unlink(missing_ok=True)
    return rows


def figure(t: pd.DataFrame, path):
    """Tornado chart: change in yearly energy for each tested setting, largest range at the top."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    s = t[~t["assumption"].str.startswith("baseline")].copy()
    s["label"] = np.where(s["area"] == "test area", s["assumption"] + " *", s["assumption"])
    order = s.groupby("label")["energy_change_pct"].agg(lambda x: x.max() - min(x.min(), 0)).sort_values().index
    fig, ax = plt.subplots(figsize=(10, 0.55 * len(order) + 1.9))
    fig.subplots_adjust(left=0.27, right=0.97, top=0.92, bottom=0.17)
    for y, lab in enumerate(order):
        g = s[s["label"] == lab]
        if g["assumption"].iloc[0].startswith("rooftop objects"):
            # an assumed what-if, not a tested range: one hatched bar, the three cases marked on it
            low = float(g["energy_change_pct"].min())
            ax.barh(y, low, height=0.6, color="#BDBDBD", hatch="//", edgecolor="#757575", lw=0)
            for pct in g["energy_change_pct"]:
                ax.plot([pct, pct], [y - 0.3, y + 0.3], color="#424242", lw=1.2)
            text = ", ".join(f"{v} {pct:+.1f}%" for v, pct in zip(g["value"], g["energy_change_pct"]))
            ax.text(0.6, y, f"assumed objects: {text}", va="center", ha="left", fontsize=8)
            continue
        for v, pct in zip(g["value"], g["energy_change_pct"]):
            ax.barh(y, pct, height=0.6, color="#4C78A8" if pct >= 0 else "#F58518", alpha=0.85)
            ax.text(pct + (0.6 if pct >= 0 else -0.6), y, f"{v}: {pct:+.1f}%", va="center",
                    ha="left" if pct >= 0 else "right", fontsize=8)
    ax.axvline(0, color="black", lw=0.8)
    ax.set_yticks(range(len(order)), order, fontsize=9)
    lim = float(s["energy_change_pct"].abs().max()) * 1.3
    ax.set_xlim(-lim, lim)
    ax.set_xlabel("Change in yearly energy from the default (%)")
    ax.set_title("How much the yearly energy changes when one assumption changes", fontsize=11)
    fig.text(0.27, 0.03, "* test area (3 x 3 km), compared with its own default run; all other rows: full study area.\n"
             "Grey: rooftop objects are an assumed what-if, not a tested setting.", fontsize=8, color="#616161")
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, dpi=130)
    plt.close(fig)


def main() -> int:
    pvout = load_json(SOLAR / "solar_resource.json")["pvout_kwh_per_kwp_yr"]
    with Timer(log, "full-area tests"):
        rows = full_area_tests(pvout)
    cases = pd.read_csv(paths("full")["tables"] / "T8_energy_object_cases.csv")
    for c in cases[cases["case"].str.startswith("what-if")].itertuples():
        rows.append({"assumption": "rooftop objects (assumed what-if)", "value": c.case.split(": ")[1].split()[0],
                     "usable_km2": np.nan, "capacity_mwp": c.capacity_mwp, "energy_gwh_yr": c.energy_gwh_yr})
    rows += height_tests(pvout)

    t = pd.DataFrame(rows)
    t["area"] = np.where(t["assumption"].str.contains("height|test area"), "test area", "study area")
    base = t[t["assumption"].str.startswith("baseline")].set_index("area")["energy_gwh_yr"]
    t["energy_change_pct"] = 100 * (t["energy_gwh_yr"] / t["area"].map(base) - 1)
    t = t.round({"usable_km2": 3, "capacity_mwp": 1, "energy_gwh_yr": 1, "energy_change_pct": 1})
    t.to_csv(paths("full")["tables"] / "T11_sensitivity.csv", index=False)
    figure(t, paths("full")["figures"] / "F11_sensitivity.png")
    print(t.to_string(index=False))
    log.info("saved %s", (paths("full")["tables"] / "T11_sensitivity.csv").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
