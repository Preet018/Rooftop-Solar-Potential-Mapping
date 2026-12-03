"""Step 13: city-wide scale-up to every BBMP ward.

Run:    python run_pipeline.py --steps s13
Reads:  data/raw/open_buildings_bbmp.csv   rows of Google's Bengaluru file inside the BBMP bounds (streamed once)
        data/raw/BBMP.geojson               243 wards
        data/interim/full/buildings_results.gpkg   the detailed study area, used to calibrate shade
Saves:  data/interim/city/buildings_city.parquet   every building: footprint, usable area, kWp, kWh, ward
        data/interim/city/wards_city.gpkg           wards and H3 hexagons with totals and cluster labels
        outputs/tables/T13_calibration.csv          the city method against the detailed model, by size class
        outputs/tables/T13_city_summary.csv         city totals by size class
        outputs/tables/T13_city_confidence.csv      city totals at the three confidence limits
        outputs/tables/T13_wards.csv                every ward, ranked by yearly electricity
        outputs/tables/T13_city_moran.csv           Moran's I for wards and hexagons, two neighbour rules
        outputs/tables/T13_city_clusters.csv        number of wards in each LISA and Gi* class

Method. The detailed model (steps 01-08) needs a height for every building and a shadow sweep at 255 sun
positions, which is too slow for 1.5 million buildings. City-wide every rule is kept except the shadows:
  1 the same building filters: confidence >= 0.762, area >= 20 m2, centre inside a BBMP ward
  2 the same edge strip (0.5 m) and panel-fit test (2 m x 1 m, either way) on the same 0.5 m grid
  3 shade: in the detailed study area, shade removes a measured share of the area left after 2, which
    depends on building size and on how built-up the surroundings are. Those shares are applied city-wide,
    by size class and by the roof cover of the surrounding hexagon. Where the city is more built-up than any
    part of the study area, the share of the most built-up band is used, so shade there may be underestimated.
  4 the same energy rules (10 m2 per kWp, 540 W panels); PV output from Global Solar Atlas on a 4 x 4 grid
    over the city, nearest point
Hotspots: the variable is yearly electricity per km2 of land. Units: the 243 wards (queen neighbours,
8 nearest as a check) and H3 resolution 8 hexagons (about 0.7 km2) as a scale check. 999 permutations;
local results corrected with the false discovery rate (5%).
"""
from __future__ import annotations

import gzip
import math
import time
import warnings
from multiprocessing import Pool
from pathlib import Path

import geopandas as gpd
import h3
import numpy as np
import pandas as pd
import requests
import shapely
from rasterio.features import rasterize
from rasterio.transform import from_origin
from scipy.spatial import cKDTree
from shapely.geometry import Polygon

from src import sources
from src.common import CFG, CRS, ROOT, WGS84, get_logger, load_json, paths, save_json
from src.s01_buildings import COLS, largest_polygon
from src.s07_usable_area import SUB, fits_panel
from src.s08_energy import energy
from src.s09_spatial_stats import global_moran, local_stats, weights

log = get_logger("s13")
CONF_KEEP = 0.70          # rows below this are never used (the lowest limit in the sensitivity test)
PAD = 0.002               # degrees around the BBMP bounds
TILE = 1000               # metres: buildings are processed in 1 km tiles, by the tile that holds their centre
CLASSES = list(CFG["buildings"]["size_classes"])
COVER_BANDS = [0, 15, 25, 30, 100]   # roof cover of the surrounding H3 res 9 hexagon, %, for the shade shares
CITY = ROOT / "data" / "interim" / "city"


# ---------------------------------------------------------------- data

def fetch_city() -> Path:
    """Stream Google's Bengaluru file once and keep the rows inside the BBMP bounds."""
    dest = sources.RAW / "open_buildings_bbmp.csv"
    if dest.exists():
        return dest
    west, south, east, north = gpd.read_file(sources.RAW / "BBMP.geojson").total_bounds
    west, south, east, north = west - PAD, south - PAD, east + PAD, north + PAD
    tmp = dest.with_name(dest.name + ".part")
    total = kept = 0
    log.info("streaming the Bengaluru building file (569 MB), keeping rows inside the BBMP bounds ...")
    with requests.get(CFG["data"]["open_buildings_url"], stream=True, timeout=120) as r:
        r.raise_for_status()
        with gzip.GzipFile(fileobj=r.raw) as gz, open(tmp, "wb") as out:
            for line in gz:
                total += 1
                i = line.find(b",")
                lat = float(line[:i])
                if south <= lat <= north:
                    j = line.find(b",", i + 1)
                    if west <= float(line[i + 1:j]) <= east:
                        k = line.find(b",", j + 1)
                        m = line.find(b",", k + 1)
                        if float(line[k + 1:m]) >= CONF_KEEP:
                            out.write(line)
                            kept += 1
                if total % 1_000_000 == 0:
                    log.info("  %d million rows read, %d kept", total // 1_000_000, kept)
    tmp.replace(dest)
    log.info("read %d rows, kept %d", total, kept)
    return dest


def load_wards() -> gpd.GeoDataFrame:
    w = gpd.read_file(sources.RAW / "BBMP.geojson").to_crs(CRS)
    geoms = shapely.make_valid(w.geometry.values)
    geoms = [shapely.union_all([p for p in shapely.get_parts(g) if p.geom_type in ("Polygon", "MultiPolygon")]) for g in geoms]
    w = w.set_geometry(gpd.GeoSeries(geoms, index=w.index, crs=CRS))
    w["ward_no"] = w["KGISWardNo"].astype(int)
    w["ward"] = w["KGISWardName"].str.replace(r"\s+Ward$", "", regex=True).str.strip()
    w["area_km2"] = w.geometry.area / 1e6
    return w[["ward_no", "ward", "area_km2", "geometry"]].sort_values("ward_no").reset_index(drop=True)


def load_city(path: Path, wards: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    """The same cleaning as step 01, for every building whose centre is inside a ward."""
    raw = pd.read_csv(path, header=None, names=COLS)
    n0 = len(raw)
    g = gpd.GeoDataFrame(raw.drop(columns="geometry"), geometry=shapely.from_wkt(raw["geometry"].values), crs=WGS84).to_crs(CRS)
    del raw
    g = g[g.geometry.notna() & ~g.geometry.is_empty]
    geoms = g.geometry.values.copy()
    bad = ~shapely.is_valid(geoms)
    geoms[bad] = shapely.make_valid(geoms[bad])
    multi = shapely.get_type_id(geoms) != 3          # 3 = Polygon
    geoms[multi] = [largest_polygon(x) for x in geoms[multi]]
    g = g.set_geometry(gpd.GeoSeries(geoms, index=g.index, crs=CRS))
    g = g[g.geometry.notna()]
    g = g[~pd.Series(shapely.to_wkb(g.geometry.values), index=g.index).duplicated()]
    g["footprint_m2"] = g.geometry.area
    g = g[g["footprint_m2"] >= CFG["buildings"]["area_min_m2"]]
    c = g.geometry.centroid
    g["cx"], g["cy"] = c.x.round(2).values, c.y.round(2).values
    pts = gpd.GeoDataFrame({"i": np.arange(len(g))}, geometry=gpd.points_from_xy(g["cx"], g["cy"]), crs=CRS)
    j = gpd.sjoin(pts, wards[["ward_no", "geometry"]], predicate="within", how="inner").drop_duplicates("i")
    g = g.iloc[j["i"].to_numpy()].assign(ward_no=j["ward_no"].to_numpy())
    bins = [v[0] for v in CFG["buildings"]["size_classes"].values()] + [np.inf]
    g["size_class"] = pd.cut(g["footprint_m2"], bins=bins, labels=CLASSES, right=False).astype(str)
    g = g.reset_index(drop=True)
    g.insert(0, "bldg_id", np.arange(1, len(g) + 1))
    log.info("%d rows read (confidence >= %.2f); %d buildings of at least %d m2 with their centre in a ward",
             n0, CONF_KEEP, len(g), CFG["buildings"]["area_min_m2"])
    return g[["bldg_id", "confidence", "footprint_m2", "size_class", "ward_no", "cx", "cy", "geometry"]]


# ---------------------------------------------------------------- losses 1 and 3, no shade

def _tile(args):
    """Edge strip and panel fit for the buildings of one tile, on the 0.5 m grid (as in step 07)."""
    wkb = args
    geoms = shapely.from_wkb(wkb)
    x0, y0, x1, y1 = shapely.total_bounds(geoms)
    x0, y0, x1, y1 = math.floor(x0) - 2, math.floor(y0) - 2, math.ceil(x1) + 2, math.ceil(y1) + 2
    shape = (int(round((y1 - y0) / SUB)), int(round((x1 - x0) / SUB)))
    n = len(geoms)
    keep = ~shapely.is_empty(geoms)
    shapes = [(gm, k) for gm, k, ok in zip(geoms, range(1, n + 1), keep) if ok]
    if not shapes:
        return np.zeros(n, np.int64), np.zeros(n, np.int64)
    ids = rasterize(shapes, out_shape=shape, transform=from_origin(x0, y1, SUB, SUB), fill=0, dtype="int32")
    free = ids > 0
    kept = fits_panel(free)
    return np.bincount(ids[free], minlength=n + 1)[1:], np.bincount(ids[kept], minlength=n + 1)[1:]


def usable_no_shade(b: gpd.GeoDataFrame, setback: float | None = None, processes: int = 4) -> pd.DataFrame:
    """Area left after the edge strip and the panel-fit test, without shade, for every building."""
    setback = CFG["usable"]["setback_m"] if setback is None else setback
    inner = shapely.buffer(b.geometry.values, -setback)
    inner_m2 = np.where(shapely.is_empty(inner), 0.0, shapely.area(inner))
    tx = np.floor(b["cx"].to_numpy() / TILE).astype(int)
    ty = np.floor(b["cy"].to_numpy() / TILE).astype(int)
    order = np.lexsort((tx, ty))
    keys = ty[order] * 100000 + tx[order]
    cuts = np.flatnonzero(np.diff(keys)) + 1
    groups = np.split(order, cuts)
    jobs = [shapely.to_wkb(inner[g]) for g in groups]
    n_inner = np.zeros(len(b), np.int64)
    n_kept = np.zeros(len(b), np.int64)
    t0 = time.time()
    with Pool(processes) as pool:
        for g, (ni, nk) in zip(groups, pool.imap(_tile, jobs, chunksize=4)):
            n_inner[g], n_kept[g] = ni, nk
    log.info("edge strip and panel fit for %d buildings in %d tiles: %.0f s", len(b), len(groups), time.time() - t0)
    with np.errstate(invalid="ignore", divide="ignore"):
        narrow_share = np.where(n_inner > 0, (n_inner - n_kept) / n_inner, 1.0)
    narrow_m2 = inner_m2 * narrow_share
    return pd.DataFrame({"setback_m2": b["footprint_m2"].to_numpy() - inner_m2, "narrow_m2": narrow_m2,
                         "no_shade_m2": inner_m2 - narrow_m2}, index=b.index)


# ---------------------------------------------------------------- shade calibration

def hex_cover(b: pd.DataFrame, res: int = 9, counted: np.ndarray | None = None) -> np.ndarray:
    """Roof cover (%) of the H3 hexagon that holds each building's centre, from the buildings marked counted."""
    lon, lat = gpd.GeoSeries(gpd.points_from_xy(b["cx"], b["cy"]), crs=CRS).to_crs(WGS84).pipe(lambda s: (s.x, s.y))
    cells = np.array([h3.latlng_to_cell(y, x, res) for x, y in zip(lon, lat)])
    counted = np.ones(len(b), bool) if counted is None else counted
    roof = pd.Series(b["footprint_m2"].to_numpy()[counted]).groupby(cells[counted]).sum()
    area = {c: h3.cell_area(c, unit="m^2") for c in roof.index}
    cover = 100 * roof / pd.Series(area)
    return cover.reindex(cells).fillna(0).to_numpy()


def cover_band(cover: np.ndarray) -> np.ndarray:
    labels = [f"{a}-{b}%" for a, b in zip(COVER_BANDS[:-1], COVER_BANDS[1:])]
    return np.array(labels)[np.clip(np.digitize(cover, COVER_BANDS[1:-1]), 0, len(labels) - 1)]


def calibrate(processes: int = 4) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Shade shares from the detailed study area, by size class and roof-cover band, and a building-level check."""
    d = gpd.read_file(paths("full")["interim"] / "buildings_results.gpkg")
    d["no_shade_m2"] = usable_no_shade(d, processes=processes)["no_shade_m2"]
    d["cover_pct"] = hex_cover(d)
    d["band"] = cover_band(d["cover_pct"].to_numpy())
    d["detailed_m2"] = d["after_shade_m2"]                       # after edge strip, shade and panel fit
    rows = []
    for (c, band), g in d.groupby(["size_class", "band"]):
        rows.append({"size_class": c, "band": band, "buildings": len(g), "no_shade_m2": g["no_shade_m2"].sum(),
                     "detailed_m2": g["detailed_m2"].sum()})
    for c, g in d.groupby("size_class"):
        rows.append({"size_class": c, "band": "all", "buildings": len(g), "no_shade_m2": g["no_shade_m2"].sum(),
                     "detailed_m2": g["detailed_m2"].sum()})
    rows.append({"size_class": "all", "band": "all", "buildings": len(d), "no_shade_m2": d["no_shade_m2"].sum(),
                 "detailed_m2": d["detailed_m2"].sum()})
    t = pd.DataFrame(rows)
    t["shade_share_pct"] = (100 * (1 - t["detailed_m2"] / t["no_shade_m2"])).round(2)
    return t, d


def apply_shade(b: pd.DataFrame, cal: pd.DataFrame) -> np.ndarray:
    """Share of the no-shade area kept after shade, for each building."""
    keep = {(r.size_class, r.band): r.detailed_m2 / r.no_shade_m2 for r in cal.itertuples()
            if r.band != "all" and r.size_class != "all" and r.buildings >= 30}
    fallback = {r.size_class: r.detailed_m2 / r.no_shade_m2 for r in cal.itertuples() if r.band == "all" and r.size_class != "all"}
    return np.array([keep.get((c, band), fallback[c]) for c, band in zip(b["size_class"], b["band"])])


# ---------------------------------------------------------------- PV output

def gsa_city(wards: gpd.GeoDataFrame) -> pd.DataFrame:
    """Global Solar Atlas PV output on a 4 x 4 grid over the city."""
    path = sources.RAW / "gsa_city.json"
    if path.exists():
        return pd.DataFrame(load_json(path))
    w, s, e, n = wards.to_crs(WGS84).total_bounds
    out = []
    for lat in np.linspace(s + 0.03, n - 0.03, 4):
        for lon in np.linspace(w + 0.03, e - 0.03, 4):
            r = requests.get(CFG["data"]["gsa_api"], params={"loc": f"{lat:.5f},{lon:.5f}"}, timeout=60)
            r.raise_for_status()
            d = r.json()["annual"]["data"]
            out.append({"lon": round(lon, 5), "lat": round(lat, 5), "pvout": d["PVOUT_csi"], "ghi": d["GHI"]})
            time.sleep(0.5)
    save_json(out, path)
    return pd.DataFrame(out)


def pvout_nearest(b: pd.DataFrame, gsa: pd.DataFrame) -> np.ndarray:
    pts = gpd.GeoSeries(gpd.points_from_xy(gsa["lon"], gsa["lat"]), crs=WGS84).to_crs(CRS)
    _, i = cKDTree(np.c_[pts.x, pts.y]).query(np.c_[b["cx"], b["cy"]])
    return gsa["pvout"].to_numpy()[i]


# ---------------------------------------------------------------- aggregation and statistics

def ward_table(b: pd.DataFrame, wards: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    t = b.groupby("ward_no").agg(buildings=("bldg_id", "size"), viable=("viable", "sum"), roof_m2=("footprint_m2", "sum"),
                                 usable_m2=("usable_m2", "sum"), kwp=("kwp", "sum"), panels=("panels", "sum"),
                                 kwh=("kwh_yr", "sum"), xl_kwh=("xl_kwh", "sum"))
    g = wards.merge(t, left_on="ward_no", right_index=True, how="left").fillna(0)
    g["inside_km2"] = g["area_km2"]
    g["gwh_per_km2"] = g["kwh"] / 1e6 / g["area_km2"]
    g["roof_cover_pct"] = 100 * g["roof_m2"] / (g["area_km2"] * 1e6)
    g["capacity_mwp"] = g["kwp"] / 1000
    g["energy_gwh_yr"] = g["kwh"] / 1e6
    g["share_of_city_pct"] = 100 * g["kwh"] / g["kwh"].sum()
    return g


def hex_table(b: pd.DataFrame, wards: gpd.GeoDataFrame, res: int) -> gpd.GeoDataFrame:
    city = shapely.union_all(wards.geometry.values)
    outline = gpd.GeoSeries([city.buffer(500)], crs=CRS).to_crs(WGS84).iloc[0]
    polys = shapely.get_parts(outline)
    cells = set()
    for p in polys:
        cells |= set(h3.polygon_to_cells(h3.LatLngPoly([(y, x) for x, y in p.exterior.coords]), res))
    cells = sorted(cells)
    hexes = gpd.GeoDataFrame({"cell": cells}, geometry=[Polygon([(lon, lat) for lat, lon in h3.cell_to_boundary(c)]) for c in cells],
                             crs=WGS84).to_crs(CRS)
    hexes["inside_km2"] = hexes.geometry.intersection(city).area / 1e6
    hexes = hexes[hexes["inside_km2"] >= 0.5 * hexes.geometry.area / 1e6].reset_index(drop=True)
    lon, lat = gpd.GeoSeries(gpd.points_from_xy(b["cx"], b["cy"]), crs=CRS).to_crs(WGS84).pipe(lambda s: (s.x, s.y))
    cell = np.array([h3.latlng_to_cell(y, x, res) for x, y in zip(lon, lat)])
    t = pd.DataFrame({"cell": cell, "kwh": b["kwh_yr"].to_numpy(), "roof": b["footprint_m2"].to_numpy()}).groupby("cell").agg(
        buildings=("kwh", "size"), kwh=("kwh", "sum"), roof_m2=("roof", "sum"))
    hexes = hexes.merge(t, left_on="cell", right_index=True, how="left").fillna(0)
    hexes["gwh_per_km2"] = hexes["kwh"] / 1e6 / hexes["inside_km2"]
    hexes["roof_cover_pct"] = 100 * hexes["roof_m2"] / (hexes["inside_km2"] * 1e6)
    return hexes


def summary(b: pd.DataFrame) -> pd.DataFrame:
    g = b.groupby("size_class")
    t = pd.DataFrame({"buildings": g.size(), "viable_buildings": g["viable"].sum(), "roof_m2": g["footprint_m2"].sum(),
                      "usable_m2": g["usable_m2"].sum(), "capacity_mwp": g["kwp"].sum() / 1000, "panels": g["panels"].sum(),
                      "energy_gwh_yr": g["kwh_yr"].sum() / 1e6}).reindex(CLASSES)
    t.loc["all"] = t.sum()
    t["usable_share_pct"] = 100 * t["usable_m2"] / t["roof_m2"]
    t["share_of_energy_pct"] = 100 * t["energy_gwh_yr"] / t.loc["all", "energy_gwh_yr"]
    return t.round(1).reset_index().rename(columns={"index": "size_class"})


def object_cases(b: pd.DataFrame) -> pd.DataFrame:
    """What-if: the assumed rooftop objects of the study area (step 07), applied city-wide as shares by size class."""
    d = gpd.read_file(paths("full")["interim"] / "buildings_results.gpkg", ignore_geometry=True)
    e = energy(b["usable_m2"], 1.0)
    rows = [{"case": "technical potential (rooftop objects not removed)", "capacity_mwp": e["kwp"].sum() / 1000,
             "energy_gwh_yr": (e["kwp"] * b["pvout"]).sum() / 1e6}]
    for case in ("low", "central", "high"):
        g = d.groupby("size_class")
        ratio = g[f"usable_{case}_objects_m2"].sum() / g["usable_m2"].sum()
        e = energy(b["usable_m2"] * b["size_class"].map(ratio), 1.0)
        rows.append({"case": f"what-if: {case} assumed objects", "capacity_mwp": e["kwp"].sum() / 1000,
                     "energy_gwh_yr": (e["kwp"] * b["pvout"]).sum() / 1e6})
    t = pd.DataFrame(rows)
    t["change_pct"] = 100 * (t["energy_gwh_yr"] / t["energy_gwh_yr"].iloc[0] - 1)
    return t.round(1)


# ---------------------------------------------------------------- map

def map_city(wg: gpd.GeoDataFrame, moran: pd.DataFrame, path):
    from matplotlib.patches import Patch
    import matplotlib.pyplot as plt
    from src import s12_figures as F

    aoi = F.aoi_gdf("full")
    cls = F.classify(wg["gwh_per_km2"], F.DENSITY_BREAKS)
    gi_col = {"hot spot": F.HOT, "cold spot": F.COLD, "not significant": F.NEUTRAL}
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 8.2))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.88, bottom=0.13, wspace=0.03)
    wg.plot(ax=ax1, color=np.array(F.RAMP)[cls], edgecolor="white", lw=0.4)
    wg.plot(ax=ax2, color=wg["gi"].map(gi_col), edgecolor="white", lw=0.4)
    outline = gpd.GeoSeries([shapely.union_all(wg.geometry.values).buffer(30).buffer(-30)], crs=CRS)
    view = wg.total_bounds + np.array([-1500, -3500, 1500, 800])
    for ax in (ax1, ax2):
        outline.boundary.plot(ax=ax, color=F.INK, lw=0.8)
        aoi.boundary.plot(ax=ax, color=F.INK, lw=1.4, linestyle=(0, (4, 2)))
        F.mark_iiitb(ax, size=110)
        F.frame(ax, view)
        F.scale_bar(ax, 5000, loc=(0.05, 0.03))
    x0, y0, x1, y1 = aoi.total_bounds
    ax1.annotate("detailed study area", (x1, y1), xytext=(6, 2), textcoords="offset points", fontsize=9, path_effects=F.HALO)
    F.north_arrow(ax1, loc=(0.95, 0.92))
    ax1.set_title("a) Potential per ward", loc="left", fontsize=11)
    ax2.set_title("b) Getis-Ord Gi* hot and cold spots (false discovery rate 5%)", loc="left", fontsize=11)
    counts = pd.Series(cls).value_counts()
    labels = F.class_labels(F.DENSITY_BREAKS)
    ax1.legend(handles=[Patch(color=F.RAMP[i], label=f"{labels[i]} ({counts.get(i, 0)})") for i in range(len(F.RAMP))],
               loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=5, frameon=False, fontsize=9,
               title="GWh per km² of land per year (number of wards)", title_fontsize=9.5)
    gc = wg["gi"].value_counts()
    ax2.legend(handles=[Patch(color=gi_col[k], label=f"{k} ({gc.get(k, 0)})") for k in gi_col],
               loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=3, frameon=False, fontsize=9,
               title="Gi* class (number of wards)", title_fontsize=9.5)
    m = moran.iloc[0]
    fig.suptitle(f"Across Bengaluru's 243 wards, rooftop solar potential is clustered: Moran's I = {m['morans_i']:.2f} "
                 f"(p = {m['p_perm']:.3f})", x=0.01, ha="left", fontsize=13, fontweight="bold")
    F.footer(fig, "City-wide estimate: the detailed model's edge strip and panel-fit rules for every building; shade applied as the shares "
                  "measured in the detailed study area. Technical potential before rooftop objects.\nQueen neighbours, 999 permutations. "
                  "Data: Google Open Buildings v3, Global Solar Atlas, BBMP wards (DataMeet). Projection: UTM zone 43N (EPSG:32643).")
    fig.savefig(path, dpi=F.DPI)
    plt.close(fig)


# ---------------------------------------------------------------- main

def build_buildings(wards: gpd.GeoDataFrame, cal: pd.DataFrame) -> gpd.GeoDataFrame:
    cache = CITY / "buildings_city.parquet"
    if cache.exists():
        return gpd.read_parquet(cache)
    b = load_city(fetch_city(), wards)
    b = b.join(usable_no_shade(b))
    b["cover_pct"] = hex_cover(b, counted=(b["confidence"] >= CFG["buildings"]["confidence_min"]).to_numpy())
    b["band"] = cover_band(b["cover_pct"].to_numpy())
    b.to_parquet(cache)
    return b


def main() -> int:
    pf = paths("full")
    CITY.mkdir(parents=True, exist_ok=True)
    wards = load_wards()
    cal, d = calibrate()
    cal.round(1).to_csv(pf["tables"] / "T13_calibration.csv", index=False)
    print(cal.round(2).to_string(index=False))
    b = build_buildings(wards, cal)

    # building-level check in the study area: city method (no shade, shares applied) against the detailed model
    d["city_m2"] = d["no_shade_m2"] * apply_shade(d, cal)
    r = np.corrcoef(d["city_m2"], d["detailed_m2"])[0, 1]
    rel = (d["city_m2"] - d["detailed_m2"]).abs() / d["detailed_m2"].where(d["detailed_m2"] > 10)
    log.info("check in the study area: r = %.3f, median difference %.1f%% per building, totals %.0f vs %.0f m2",
             r, 100 * rel.median(), d["city_m2"].sum(), d["detailed_m2"].sum())

    gsa = gsa_city(wards)
    log.info("PV output over the city: %.0f-%.0f kWh/kWp/yr (16 points)", gsa["pvout"].min(), gsa["pvout"].max())
    b["pvout"] = pvout_nearest(b, gsa)
    b["usable_m2"] = b["no_shade_m2"] * apply_shade(b, cal)
    b["shade_m2"] = b["no_shade_m2"] - b["usable_m2"]
    main_b = b[b["confidence"] >= CFG["buildings"]["confidence_min"]].copy()
    e = energy(main_b["usable_m2"], 1.0)
    main_b["viable"], main_b["kwp"], main_b["panels"] = e["viable"], e["kwp"], e["panels"]
    main_b["kwh_yr"] = main_b["kwp"] * main_b["pvout"]
    main_b["xl_kwh"] = np.where(main_b["size_class"] == "XL", main_b["kwh_yr"], 0.0)

    rows = []
    for lim in CFG["sensitivity"]["confidence_min"]:
        x = b[b["confidence"] >= lim]
        ex = energy(x["usable_m2"], 1.0)
        rows.append({"confidence_min": lim, "buildings": len(x), "capacity_mwp": round(ex["kwp"].sum() / 1000, 1),
                     "energy_gwh_yr": round((ex["kwp"] * x["pvout"]).sum() / 1e6, 1)})
    conf = pd.DataFrame(rows)
    conf.to_csv(pf["tables"] / "T13_city_confidence.csv", index=False)
    print(conf.to_string(index=False))

    s = summary(main_b)
    s.to_csv(pf["tables"] / "T13_city_summary.csv", index=False)
    print(s.to_string(index=False))

    wg = ward_table(main_b, wards)
    hx = hex_table(main_b, wards, CFG["spatial"]["h3_res_alt"])
    moran = []
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        moran.append(global_moran(wg, weights(wg, "queen"), "BBMP wards (243)", "queen"))
        moran.append(global_moran(wg, weights(wg, "knn"), "BBMP wards (243)", f"{CFG['spatial']['knn_k']} nearest"))
        moran.append(global_moran(hx, weights(hx, "queen"), f"H3 res {CFG['spatial']['h3_res_alt']} (~0.7 km2)", "queen"))
        wg = local_stats(wg, weights(wg, "queen"))
        hx = local_stats(hx, weights(hx, "queen"))
    moran = pd.DataFrame(moran)
    moran.to_csv(pf["tables"] / "T13_city_moran.csv", index=False)
    print(moran.to_string(index=False))
    counts = pd.concat([wg["lisa"].value_counts().rename("wards").to_frame().assign(method="LISA"),
                        wg["gi"].value_counts().rename("wards").to_frame().assign(method="Gi*")]).reset_index(names="class")
    counts.to_csv(pf["tables"] / "T13_city_clusters.csv", index=False)
    print(counts.to_string(index=False))

    cols = ["ward_no", "ward", "area_km2", "buildings", "viable", "roof_cover_pct", "usable_m2", "capacity_mwp", "panels",
            "energy_gwh_yr", "gwh_per_km2", "share_of_city_pct", "lisa", "gi"]
    wt = wg[cols].sort_values("energy_gwh_yr", ascending=False)
    wt.round(2).to_csv(pf["tables"] / "T13_wards.csv", index=False)
    print(wt.head(10).round(1).to_string(index=False))

    keep = ["ward_no", "ward", "area_km2", "buildings", "viable", "roof_m2", "usable_m2", "capacity_mwp", "panels",
            "energy_gwh_yr", "gwh_per_km2", "roof_cover_pct", "share_of_city_pct", "lisa", "lisa_p", "gi", "gi_z", "gi_p", "geometry"]
    wg[keep].to_file(CITY / "wards_city.gpkg", layer="wards", driver="GPKG")
    hx.to_file(CITY / "wards_city.gpkg", layer="hexagons_res8", driver="GPKG")
    main_b.drop(columns="geometry").to_parquet(CITY / "results_city.parquet")
    oc = object_cases(main_b)
    oc.to_csv(pf["tables"] / "T13_city_object_cases.csv", index=False)
    print(oc.to_string(index=False))
    map_city(wg, moran, pf["maps"] / "M5_city_potential.png")

    from src import s12_figures
    s12_figures.package(gpd.read_file(pf["interim"] / "buildings_results.gpkg"))
    a = s.iloc[-1]
    log.info("city: %d buildings, %d viable; %.0f MWp, %d panels, %.0f GWh per year (technical potential, before rooftop objects)",
             a["buildings"], a["viable_buildings"], a["capacity_mwp"], a["panels"], a["energy_gwh_yr"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
