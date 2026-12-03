"""Step 08: capacity, number of panels and yearly electricity for every building.

Run:    python run_pipeline.py --tier full --steps s08
Reads:  data/interim/<tier>/buildings_usable.csv, buildings_height.gpkg; data/interim/solar/solar_resource.json
Saves:  data/interim/<tier>/buildings_results.gpkg   outline + every result (used by the maps and statistics)
        outputs/tables/buildings_results.csv          one row per analysed building, with longitude and latitude
        outputs/tables/T8_energy_summary.csv          totals by size class

Rules (all values are in config.yaml):
  kWp          = usable m2 / 10   (MNRE: about 10 m2 of shadow-free roof per kWp, spacing included)
                 roofs with less than 10 m2 usable (under 1 kWp) are counted as not viable and get 0
  panels       = floor(kWp x 1000 / 540)   (whole 540 W panels only)
  kWh per year = kWp x PV output per kWp from Global Solar Atlas (1,602 kWh/kWp/yr at IIIT-B, 4.39 per day)
No extra shading factor is applied to the energy, because shaded roof area was already removed.
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import Transformer

from src.common import CFG, CRS, ROOT, WGS84, get_logger, get_tier, load_json, paths

log = get_logger("s08")
SOLAR = ROOT / "data" / "interim" / "solar"
CLASSES = list(CFG["buildings"]["size_classes"])


def energy(usable_m2: pd.Series, pvout: float, m2_per_kwp: float | None = None) -> pd.DataFrame:
    """kWp, panels and kWh per year from usable roof area."""
    e = CFG["energy"]
    m2_per_kwp = m2_per_kwp or e["m2_per_kwp"]
    viable = usable_m2 >= e["min_usable_m2"]
    kwp = np.where(viable, usable_m2 / m2_per_kwp, 0.0)
    return pd.DataFrame({"viable": viable, "kwp": kwp,
                         "panels": np.floor(kwp * 1000 / e["panel_w"]).astype(int),
                         "kwh_yr": kwp * pvout}, index=usable_m2.index)


def summary(r: pd.DataFrame) -> pd.DataFrame:
    g = r.groupby("size_class")
    t = pd.DataFrame({
        "buildings": g.size(),
        "viable_buildings": g["viable"].sum(),
        "usable_m2": g["usable_m2"].sum().round(0),
        "capacity_mwp": (g["kwp"].sum() / 1000).round(2),
        "panels": g["panels"].sum(),
        "energy_gwh_yr": (g["kwh_yr"].sum() / 1e6).round(2),
        "co2_avoided_kt_yr": (g["co2_t_yr"].sum() / 1000).round(2),
    }).reindex(CLASSES)
    t.loc["all"] = t.sum()
    t["median_kwp_viable"] = [round(float(r.loc[(r["size_class"] == c) & r["viable"], "kwp"].median()), 1) for c in CLASSES] + \
                             [round(float(r.loc[r["viable"], "kwp"].median()), 1)]
    t["share_of_energy_pct"] = (100 * t["energy_gwh_yr"] / t.loc["all", "energy_gwh_yr"]).round(1)
    return t.reset_index().rename(columns={"index": "size_class"})


def main() -> int:
    tier = get_tier()
    p = paths(tier)
    sol = load_json(SOLAR / "solar_resource.json")
    pvout = sol["pvout_kwh_per_kwp_yr"]
    u = pd.read_csv(p["interim"] / "buildings_usable.csv")
    r = pd.concat([u, energy(u["usable_m2"], pvout)], axis=1)
    r["co2_t_yr"] = r["kwh_yr"] / 1000 * CFG["energy"]["grid_ef_t_per_mwh"]
    source = r["objects_source"].iloc[0]

    b = gpd.read_file(p["interim"] / "buildings_height.gpkg")[["bldg_id", "plus_code", "confidence", "floors_est", "cx", "cy", "geometry"]]
    g = b.merge(r, on="bldg_id", how="inner")
    lon, lat = Transformer.from_crs(CRS, WGS84, always_xy=True).transform(g["cx"].to_numpy(), g["cy"].to_numpy())
    g["lon"], g["lat"] = np.round(lon, 6), np.round(lat, 6)
    num = g.select_dtypes("number").columns.difference(["lon", "lat", "bldg_id", "panels"])
    g[num] = g[num].round(2)
    g.to_file(p["interim"] / "buildings_results.gpkg", layer="buildings", driver="GPKG")
    cols = ["bldg_id", "lon", "lat", "plus_code", "size_class", "footprint_m2", "height_m", "height_src", "floors_est",
            "setback_m2", "shade_m2", "narrow_m2", "objects_m2", "object_shade_m2", "usable_m2", "objects_source",
            "viable", "kwp", "panels", "kwh_yr", "co2_t_yr"]
    g[cols].to_csv(p["tables"] / "buildings_results.csv", index=False)

    t = summary(r)
    t.to_csv(p["tables"] / "T8_energy_summary.csv", index=False)
    print(t.to_string(index=False))
    a = t.iloc[-1]
    e = CFG["energy"]
    label = {"pending": "BEFORE rooftop objects (marking pending)", "assumed": "with ASSUMED rooftop objects (not measured)"}
    log.info("%s: %d of %d buildings viable; %.1f MWp, %d panels, %.1f GWh per year (%.0f kWh/kWp/yr)",
             label.get(source, "after all losses (objects measured on marked roofs)"),
             a["viable_buildings"], a["buildings"], a["capacity_mwp"], a["panels"], a["energy_gwh_yr"], pvout)
    if "usable_low_objects_m2" in u:
        rng = {c: energy(u[f"usable_{c}_objects_m2"], pvout) for c in ("low", "high")}
        rows = [{"case": c, "capacity_mwp": round(x["kwp"].sum() / 1000, 1), "panels": int(x["panels"].sum()),
                 "energy_gwh_yr": round(x["kwh_yr"].sum() / 1e6, 1)} for c, x in rng.items()]
        rows.insert(1, {"case": "central", "capacity_mwp": round(a["capacity_mwp"], 1), "panels": int(a["panels"]),
                        "energy_gwh_yr": round(a["energy_gwh_yr"], 1)})
        cases = pd.DataFrame(rows)
        cases.to_csv(p["tables"] / "T8_energy_object_cases.csv", index=False)
        log.info("range over the assumed object cases (fewer / central / more objects): %s GWh per year",
                 " / ".join(f"{v:.0f}" for v in cases["energy_gwh_yr"]))
    log.info("checks: panels cover %.0f%% of usable area (the rest is spacing and walkways); PV output is %.0f%% of the yearly sunlight on a flat roof",
             100 * a["panels"] * e["panel_area_m2"] / a["usable_m2"], 100 * pvout / sol["nasa_total_kwh_m2_yr"])
    log.info("saved %s and %s", (p["interim"] / "buildings_results.gpkg").relative_to(ROOT),
             (p["tables"] / "buildings_results.csv").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
