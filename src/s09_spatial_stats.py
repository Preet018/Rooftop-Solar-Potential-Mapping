"""Step 09: where is the potential concentrated? Hexagon grid, Moran's I, LISA, Gi* and a ward summary (RQ3).

Run:    python run_pipeline.py --tier full --steps s09
Reads:  data/interim/<tier>/buildings_results.gpkg; data/raw/BBMP.geojson
Saves:  data/interim/<tier>/hex_res9.gpkg          hexagons with totals, cluster and hot-spot labels
        outputs/tables/T9_moran.csv                global Moran's I at three grid scales and two neighbour rules
        outputs/tables/T9_clusters.csv             number of hexagons in each LISA and Gi* class
        outputs/tables/T9_hotspot_profile.csv      what hot spots have in common
        outputs/tables/T9_wards.csv                the BBMP wards that overlap the study area
        outputs/figures/F9_hotspots.png

Unit: H3 hexagons at resolution 9 (about 0.1 km2 each), all the same size. A building belongs to the
hexagon that holds its centre. Hexagons less than half inside the study area are left out.
Variable: yearly electricity per km2 of land (GWh/km2), so hexagons cut by the edge are not penalised.
Neighbours: hexagons sharing an edge (queen contiguity, row-standardised); checked against the
8 nearest neighbours. Significance: 999 random permutations; local results are corrected for testing
hundreds of hexagons at once (false discovery rate, 5%). Scale check (MAUP): H3 resolution 8 (about
0.7 km2) and a 250 m square grid.
"""
from __future__ import annotations

import warnings

import esda
import geopandas as gpd
import h3
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from libpysal.weights import KNN, Queen  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
from shapely.geometry import Point, Polygon, box  # noqa: E402

from src.common import CFG, CRS, ROOT, WGS84, aoi_gdf, get_logger, get_tier, paths  # noqa: E402

log = get_logger("s09")
SP = CFG["spatial"]
SEED = CFG["project"]["seed"]
MIN_INSIDE = 0.5


# ---------------------------------------------------------------- grids

def h3_grid(tier: str, res: int) -> gpd.GeoDataFrame:
    aoi = aoi_gdf(tier, crs=WGS84).geometry.iloc[0].buffer(0.01)  # a margin, so edge cells are complete
    ring = [(lat, lon) for lon, lat in aoi.exterior.coords]
    cells = h3.polygon_to_cells(h3.LatLngPoly(ring), res)
    polys = [Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(c)]) for c in cells]
    return gpd.GeoDataFrame({"cell": list(cells)}, geometry=polys, crs=WGS84).to_crs(CRS)


def square_grid(tier: str, size: float) -> gpd.GeoDataFrame:
    x0, y0, x1, y1 = aoi_gdf(tier).total_bounds
    xs, ys = np.arange(x0, x1, size), np.arange(y0, y1, size)
    cells = [box(x, y, x + size, y + size) for x in xs for y in ys]
    return gpd.GeoDataFrame({"cell": [f"sq{i}" for i in range(len(cells))]}, geometry=cells, crs=CRS)


def aggregate(grid: gpd.GeoDataFrame, b: gpd.GeoDataFrame, tier: str) -> gpd.GeoDataFrame:
    """Totals per cell, for cells at least half inside the study area."""
    aoi = aoi_gdf(tier).geometry.iloc[0]
    g = grid.copy()
    g["inside_km2"] = g.geometry.intersection(aoi).area / 1e6
    g = g[g["inside_km2"] >= MIN_INSIDE * g.geometry.area / 1e6].reset_index(drop=True)
    pts = gpd.GeoDataFrame(b.drop(columns="geometry"), geometry=gpd.points_from_xy(b["cx"], b["cy"]), crs=CRS)
    j = gpd.sjoin(pts, g[["cell", "geometry"]], predicate="within", how="inner")
    t = j.groupby("cell").agg(buildings=("bldg_id", "size"), roof_m2=("footprint_m2", "sum"), usable_m2=("usable_m2", "sum"),
                              kwp=("kwp", "sum"), kwh=("kwh_yr", "sum"), xl_kwh=("kwh_yr", lambda s: s[j.loc[s.index, "size_class"] == "XL"].sum()))
    g = g.merge(t, left_on="cell", right_index=True, how="left").fillna({c: 0 for c in t.columns})
    g["gwh_per_km2"] = g["kwh"] / 1e6 / g["inside_km2"]
    g["roof_cover_pct"] = 100 * g["roof_m2"] / (g["inside_km2"] * 1e6)
    return g


# ---------------------------------------------------------------- statistics

def weights(g: gpd.GeoDataFrame, kind: str = "queen"):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        w = Queen.from_dataframe(g, use_index=True) if kind == "queen" else KNN.from_dataframe(g, k=SP["knn_k"])
    w.transform = "r"
    return w


def global_moran(g, w, label, kind) -> dict:
    np.random.seed(SEED)
    mi = esda.Moran(g["gwh_per_km2"].to_numpy(), w, permutations=SP["permutations"])
    return {"grid": label, "neighbours": kind, "cells": int(w.n), "islands": len(w.islands), "morans_i": round(mi.I, 3),
            "expected_i": round(mi.EI, 4), "z_perm": round(mi.z_sim, 2), "p_perm": round(mi.p_sim, 4)}


def local_stats(g: gpd.GeoDataFrame, w) -> gpd.GeoDataFrame:
    y = g["gwh_per_km2"].to_numpy()
    lisa = esda.Moran_Local(y, w, permutations=SP["permutations"], seed=SEED)
    gi = esda.G_Local(y, w, star=True, permutations=SP["permutations"], seed=SEED)
    a = SP["alpha"]
    lim_lisa, lim_gi = esda.fdr(lisa.p_sim, a), esda.fdr(gi.p_sim, a)
    quad = {1: "High-High", 2: "Low-High", 3: "Low-Low", 4: "High-Low"}
    g = g.copy()
    g["lisa_p"], g["gi_z"], g["gi_p"] = lisa.p_sim, gi.Zs, gi.p_sim
    g["lisa"] = np.where(lisa.p_sim <= lim_lisa, pd.Series(lisa.q).map(quad), "not significant")
    g["gi"] = np.where(gi.p_sim <= lim_gi, np.where(gi.Zs > 0, "hot spot", "cold spot"), "not significant")
    log.info("FDR limits (largest p still counted): LISA %.4f, Gi* %.4f", lim_lisa, lim_gi)
    return g


def wards(b: gpd.GeoDataFrame, tier: str) -> pd.DataFrame:
    w = gpd.read_file(ROOT / "data" / "raw" / "BBMP.geojson").to_crs(CRS)
    aoi = aoi_gdf(tier).geometry.iloc[0]
    w = w[w.intersects(aoi)].copy()
    w["inside_km2"] = w.geometry.intersection(aoi).area / 1e6
    w = w[w["inside_km2"] > 0.1]
    pts = gpd.GeoDataFrame(b.drop(columns="geometry"), geometry=gpd.points_from_xy(b["cx"], b["cy"]), crs=CRS)
    j = gpd.sjoin(pts, w[["KGISWardName", "geometry"]], predicate="within", how="inner")
    t = j.groupby("KGISWardName").agg(buildings=("bldg_id", "size"), usable_m2=("usable_m2", "sum"),
                                      capacity_mwp=("kwp", lambda s: s.sum() / 1000), energy_gwh_yr=("kwh_yr", lambda s: s.sum() / 1e6))
    t = w.set_index("KGISWardName")[["KGISWardNo", "inside_km2"]].join(t)
    t["gwh_per_km2"] = t["energy_gwh_yr"] / t["inside_km2"]
    t.loc["outside the BBMP wards"] = [None, aoi.area / 1e6 - t["inside_km2"].sum(), len(b) - t["buildings"].sum(),
                                       b["usable_m2"].sum() - t["usable_m2"].sum(), b["kwp"].sum() / 1000 - t["capacity_mwp"].sum(),
                                       b["kwh_yr"].sum() / 1e6 - t["energy_gwh_yr"].sum(), np.nan]
    last = t.index[-1]
    t.loc[last, "gwh_per_km2"] = t.loc[last, "energy_gwh_yr"] / t.loc[last, "inside_km2"]
    return t.round(2).reset_index().rename(columns={"KGISWardName": "ward"})


# ---------------------------------------------------------------- figure

def figure(g: gpd.GeoDataFrame, tier: str, path):
    aoi = aoi_gdf(tier)
    iiitb = gpd.GeoSeries([Point(*CFG["aoi"]["iiitb_point"])], crs=WGS84).to_crs(CRS)
    fig, axes = plt.subplots(1, 3, figsize=(17, 6.2), constrained_layout=True)
    g.plot(column="gwh_per_km2", ax=axes[0], cmap="YlOrRd", legend=True, linewidth=0.1, edgecolor="white",
           legend_kwds={"label": "GWh per km² per year", "shrink": 0.7})
    axes[0].set_title("Yearly rooftop solar potential per hexagon")
    lisa_col = {"High-High": "#d7191c", "Low-Low": "#2c7bb6", "High-Low": "#fdae61", "Low-High": "#abd9e9", "not significant": "#eeeeee"}
    gi_col = {"hot spot": "#d7191c", "cold spot": "#2c7bb6", "not significant": "#eeeeee"}
    for ax, col, pal, title in ((axes[1], "lisa", lisa_col, "LISA clusters (FDR 5%)"), (axes[2], "gi", gi_col, "Gi* hot and cold spots (FDR 5%)")):
        g.plot(color=g[col].map(pal), ax=ax, linewidth=0.1, edgecolor="white")
        counts = g[col].value_counts()
        ax.legend(handles=[Patch(color=c, label=f"{k} ({counts.get(k, 0)})") for k, c in pal.items()], loc="lower left", fontsize=8, frameon=True)
        ax.set_title(title)
    for ax in axes:
        aoi.boundary.plot(ax=ax, color="black", lw=0.8)
        iiitb.plot(ax=ax, color="black", marker="*", markersize=120)
        ax.annotate("IIIT-B", iiitb.iloc[0].coords[0], xytext=(6, 6), textcoords="offset points", fontsize=9)
        ax.set_axis_off()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------- main

def main() -> int:
    tier = get_tier()
    p = paths(tier)
    b = gpd.read_file(p["interim"] / "buildings_results.gpkg")
    grids = {f"H3 res {SP['h3_res']} (~0.1 km2)": h3_grid(tier, SP["h3_res"]),
             f"H3 res {SP['h3_res_alt']} (~0.7 km2)": h3_grid(tier, SP["h3_res_alt"]),
             f"{SP['grid_alt_m']} m squares": square_grid(tier, SP["grid_alt_m"])}
    rows, main_g = [], None
    for label, grid in grids.items():
        g = aggregate(grid, b, tier)
        rows.append(global_moran(g, weights(g, "queen"), label, "queen"))
        if main_g is None:
            main_g = g
            rows.append(global_moran(g, weights(g, "knn"), label, f"{SP['knn_k']} nearest"))
    moran = pd.DataFrame(rows)
    moran.to_csv(p["tables"] / "T9_moran.csv", index=False)
    print(moran.to_string(index=False))

    g = local_stats(main_g, weights(main_g, "queen"))
    counts = pd.concat([g["lisa"].value_counts().rename("hexagons").to_frame().assign(method="LISA"),
                        g["gi"].value_counts().rename("hexagons").to_frame().assign(method="Gi*")]).reset_index(names="class")
    counts.to_csv(p["tables"] / "T9_clusters.csv", index=False)
    print(counts.to_string(index=False))

    # what hot spots have in common
    prof = g.groupby("gi").agg(hexagons=("cell", "size"), buildings=("buildings", "sum"), energy_gwh=("kwh", lambda s: s.sum() / 1e6),
                               mean_gwh_per_km2=("gwh_per_km2", "mean"), roof_cover_pct=("roof_cover_pct", "mean"),
                               xl_share_pct=("xl_kwh", "sum"))
    prof["xl_share_pct"] = 100 * prof["xl_share_pct"] / (prof["energy_gwh"] * 1e6)
    prof["mean_building_m2"] = g.groupby("gi")["roof_m2"].sum() / prof["buildings"]
    prof["share_of_energy_pct"] = 100 * prof["energy_gwh"] / prof["energy_gwh"].sum()
    prof["share_of_area_pct"] = 100 * g.groupby("gi")["inside_km2"].sum() / g["inside_km2"].sum()
    prof = prof.round(2).reset_index()
    prof.to_csv(p["tables"] / "T9_hotspot_profile.csv", index=False)
    print(prof.to_string(index=False))

    wt = wards(b, tier)
    wt.to_csv(p["tables"] / "T9_wards.csv", index=False)
    print(wt.to_string(index=False))

    g.to_file(p["interim"] / f"hex_res{SP['h3_res']}.gpkg", layer="hexagons", driver="GPKG")
    figure(g, tier, p["figures"] / "F9_hotspots.png")
    log.info("saved %s and F9_hotspots.png", (p["interim"] / f"hex_res{SP['h3_res']}.gpkg").relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
