"""Step 12: maps, charts and the interactive web map for the report and the slides.

Run:    python run_pipeline.py --steps s12      (always the full study area; the roof close-up uses the test area grids)
Reads:  results of steps 03-11
Saves:  outputs/maps/M1_study_area.png        where the study area is, buildings, wards, test area
        outputs/maps/M2_building_energy.png   yearly electricity of every building, with a close-up of IIIT-B
        outputs/maps/M3_campus_roofs.png      shade loss and usable cells on the IIIT-B roofs
        outputs/maps/M4_hotspots.png          potential per hexagon and Gi* hot and cold spots
        outputs/figures/F0_workflow.png       the method as a diagram
        outputs/figures/F3_monthly_sunlight.png
        outputs/figures/F7_area_losses.png
        outputs/figures/F8_energy_by_size.png
        outputs/web/index.html                one self-contained file: opens offline; the basemap loads when online
        outputs/rooftop_solar_buildings.gpkg  final GeoPackage for QGIS: layers 'buildings' (all fields) and 'hexagons'

Colours: categories use three hues that pass a colour-blind check in every pair (blue, orange, aqua) plus grey;
magnitudes use one light-to-dark yellow-orange-red ramp with fixed, rounded class breaks; hot and cold spots use
red and blue around a neutral grey.
"""
from __future__ import annotations

import json
import textwrap

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.patheffects as pe  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402
from matplotlib.patches import FancyBboxPatch, Patch  # noqa: E402
from rasterio.features import rasterize  # noqa: E402
from rasterio.transform import from_origin  # noqa: E402
from shapely.geometry import Point, box  # noqa: E402

from src.common import CFG, CRS, ROOT, WGS84, aoi_gdf, get_logger, load_json, paths  # noqa: E402
from src.s07_usable_area import SUB, measure  # noqa: E402

log = get_logger("s12")
DPI = 200
BLUE, ORANGE, AQUA, GREY, LIGHT = "#257de0", "#f47230", "#00b894", "#bdbdbd", "#d9d9d9"
HOT, COLD, NEUTRAL = "#ec4647", "#257de0", "#efefef"
INK, INK2 = "#191919", "#666666"
RAMP = ["#fed976", "#feb24c", "#fd8d3c", "#f03b20", "#bd0026"]   # ColorBrewer YlOrRd, light to dark
ENERGY_BREAKS = [10, 20, 50, 200]          # MWh per building per year
DENSITY_BREAKS = [10, 20, 30, 45]          # GWh per km2 per year
SOURCE = ("Data: Google Open Buildings v3 and 2.5D Temporal (2023), Global Solar Atlas, NASA POWER, "
          "BBMP wards (DataMeet). Projection: UTM zone 43N (EPSG:32643).")
SIZE_NAMES = {"S": "Small (20–60 m²)", "M": "Medium (60–150 m²)", "L": "Large (150–500 m²)",
              "XL": "Very large (over 500 m²)", "all": "All buildings"}
HALO = [pe.withStroke(linewidth=3, foreground="white")]
CITY_GPKG = ROOT / "data" / "interim" / "city" / "wards_city.gpkg"

plt.rcParams.update({"font.size": 10, "axes.edgecolor": "#999999", "axes.labelcolor": INK, "xtick.color": INK2,
                     "ytick.color": INK2, "axes.titlesize": 12, "axes.titleweight": "bold", "figure.facecolor": "white"})


# ---------------------------------------------------------------- helpers

def class_labels(breaks: list, fmt=lambda v: f"{v:g}") -> list[str]:
    return ([f"under {fmt(breaks[0])}"] + [f"{fmt(a)}–{fmt(b)}" for a, b in zip(breaks[:-1], breaks[1:])]
            + [f"{fmt(breaks[-1])} or more"])


def classify(values, breaks) -> np.ndarray:
    """Class index 0 .. len(breaks); a value equal to a break goes to the class above it."""
    return np.digitize(np.asarray(values, float), breaks)


def scale_bar(ax, length_m: float, loc=(0.04, 0.04)):
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    x, y = x0 + (x1 - x0) * loc[0], y0 + (y1 - y0) * loc[1]
    ax.plot([x, x + length_m], [y, y], color=INK, lw=3, solid_capstyle="butt", zorder=10)
    ax.plot([x, x + length_m / 2], [y, y], color="white", lw=1.2, solid_capstyle="butt", zorder=11)
    label = f"{length_m / 1000:g} km" if length_m >= 1000 else f"{length_m:g} m"
    ax.text(x + length_m / 2, y + (y1 - y0) * 0.015, label, ha="center", va="bottom", fontsize=9, zorder=10,
            path_effects=HALO)


def north_arrow(ax, loc=(0.95, 0.88)):
    x, y = loc
    ax.annotate("", xy=(x, y), xytext=(x, y - 0.07), xycoords="axes fraction",
                arrowprops={"arrowstyle": "-|>", "color": INK, "lw": 1.5}, zorder=10)
    ax.text(x, y + 0.015, "N", transform=ax.transAxes, ha="center", va="bottom", fontsize=11, fontweight="bold",
            path_effects=HALO, zorder=10)


def frame(ax, bounds):
    ax.set_xlim(bounds[0], bounds[2])
    ax.set_ylim(bounds[1], bounds[3])
    ax.set_aspect("equal")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_xlabel("")
    ax.set_ylabel("")
    for s in ax.spines.values():
        s.set_edgecolor("#bbbbbb")


def iiitb_point() -> Point:
    return gpd.GeoSeries([Point(*CFG["aoi"]["iiitb_point"])], crs=WGS84).to_crs(CRS).iloc[0]


def mark_iiitb(ax, label="IIIT-B", size=160):
    c = iiitb_point()
    ax.scatter([c.x], [c.y], marker="*", s=size, color="white", edgecolor=INK, linewidth=1.2, zorder=12)
    ax.annotate(label, (c.x, c.y), xytext=(8, 6), textcoords="offset points", fontsize=10, fontweight="bold",
                path_effects=HALO, zorder=12)


def footer(fig, text=SOURCE):
    fig.text(0.01, 0.008, text, fontsize=7.5, color=INK2, ha="left", va="bottom")


# ---------------------------------------------------------------- maps

def map_study_area(hb: gpd.GeoDataFrame, path):
    aoi, tier_a = aoi_gdf("full"), aoi_gdf("tierA")
    poly = aoi.geometry.iloc[0]
    wards = gpd.read_file(ROOT / "data" / "raw" / "BBMP.geojson").to_crs(CRS)
    near = wards[wards.intersects(poly)].copy()
    near = near[near.geometry.intersection(poly).area > 1e5]
    view = aoi.buffer(CFG["aoi"]["shadow_buffer_m"] + 50).total_bounds

    fig = plt.figure(figsize=(12.5, 9))
    ax = fig.add_axes([0.01, 0.04, 0.70, 0.88])
    hb[~hb["in_aoi"]].plot(ax=ax, color=LIGHT, lw=0)
    hb[hb["in_aoi"]].plot(ax=ax, color="#6b6b6b", lw=0)
    near.boundary.plot(ax=ax, color=BLUE, lw=1.3)
    placed = []
    pts = [(w.KGISWardName, w.geometry.intersection(poly).representative_point()) for w in near.itertuples()]
    for name, pt in sorted(pts, key=lambda t: -t[1].y):
        x, y = pt.x, pt.y
        while any(abs(x - px) < 1300 and abs(y - py) < 180 for px, py in placed):
            y -= 220                                   # keep ward names from overlapping
        placed.append((x, y))
        ax.text(x, y, name, color="#0f4a96", fontsize=9, ha="center", fontweight="bold", path_effects=HALO)
    aoi.boundary.plot(ax=ax, color=INK, lw=1.8)
    tier_a.boundary.plot(ax=ax, color=INK, lw=1.1, ls="--")
    tx0, _, _, ty1 = tier_a.total_bounds
    ax.text(tx0 + 60, ty1 - 60, "Test area (3 km × 3 km)", fontsize=9, va="top", path_effects=HALO)
    mark_iiitb(ax, "IIIT Bangalore")
    frame(ax, view)
    scale_bar(ax, 1000)
    north_arrow(ax)
    ax.set_title("Study area: 36 km² around IIIT Bangalore and Electronic City", loc="left")

    ins = fig.add_axes([0.73, 0.50, 0.25, 0.38])
    city = gpd.GeoSeries([wards.geometry.make_valid().buffer(5).union_all().buffer(-5)], crs=CRS)  # some ward shapes are invalid
    city.plot(ax=ins, color="#f0f0f0", edgecolor="#777777", lw=0.8)
    aoi.plot(ax=ins, color=HOT, edgecolor=HOT)
    ins.set_aspect("equal")
    ins.set_xticks([])
    ins.set_yticks([])
    ins.set_xlabel("")
    ins.set_ylabel("")
    ins.set_title("Where it is: Bengaluru (BBMP limits)", fontsize=10)
    for s in ins.spines.values():
        s.set_edgecolor("#bbbbbb")
    handles = [Patch(color="#6b6b6b", label=f"Analysed buildings ({int(hb['in_aoi'].sum()):,})"),
               Patch(color=LIGHT, label=f"Buffer buildings, cast shade only ({int((~hb['in_aoi']).sum()):,})"),
               Line2D([], [], color=INK, lw=1.8, label="Study area (6 km × 6 km)"),
               Line2D([], [], color=INK, lw=1.1, ls="--", label="Test area"),
               Line2D([], [], color=BLUE, lw=1.3, label="BBMP ward boundary"),
               Patch(color=HOT, label="Study area (inset)")]
    fig.legend(handles=handles, loc="upper left", bbox_to_anchor=(0.725, 0.46), frameon=False, fontsize=9.5)
    fig.text(0.73, 0.18, textwrap.fill("62% of the study area lies outside the BBMP ward limits, so the hotspot "
                                       "analysis uses equal hexagons instead of wards.", 46), fontsize=9, color=INK2)
    footer(fig)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def map_building_energy(b: gpd.GeoDataFrame, path):
    aoi = aoi_gdf("full")
    mwh = b["kwh_yr"] / 1000
    cls = classify(mwh, ENERGY_BREAKS)
    colours = np.where(b["kwp"] > 0, np.array(RAMP)[cls], LIGHT)
    c = iiitb_point()
    zoom = (c.x - 500, c.y - 450, c.x + 500, c.y + 550)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 7.9), gridspec_kw={"width_ratios": [1, 1]})
    fig.subplots_adjust(left=0.01, right=0.99, top=0.88, bottom=0.15, wspace=0.03)
    b.plot(ax=ax1, color=colours, lw=0)
    aoi.boundary.plot(ax=ax1, color=INK, lw=1)
    ax1.add_patch(plt.Rectangle(zoom[:2], zoom[2] - zoom[0], zoom[3] - zoom[1], fill=False, ec=INK, lw=1.4))
    frame(ax1, aoi.total_bounds + np.array([-60, -420, 60, 60]))   # room below for the scale bar
    scale_bar(ax1, 1000, loc=(0.04, 0.015))
    north_arrow(ax1)
    ax1.set_title("Every building in the study area", loc="left", fontsize=11)

    sel = b.intersects(box(*zoom)).to_numpy()
    b[sel].plot(ax=ax2, color=colours[sel], edgecolor="white", lw=0.25)
    mark_iiitb(ax2)
    frame(ax2, zoom)
    scale_bar(ax2, 200)
    ax2.set_title("Close-up: 1 km × 1 km around IIIT-B (box on the left)", loc="left", fontsize=11)

    counts = pd.Series(np.where(b["kwp"] > 0, cls, -1)).value_counts()
    labels = class_labels(ENERGY_BREAKS)
    handles = [Patch(color=RAMP[i], label=f"{labels[i]} MWh ({counts.get(i, 0):,})") for i in range(len(RAMP))]
    handles.append(Patch(color=LIGHT, label=f"not viable, under 10 m² usable ({counts.get(-1, 0):,})"))
    fig.legend(handles=handles, loc="lower center", bbox_to_anchor=(0.5, 0.03), ncol=6, frameon=False, fontsize=9.5,
               title="Electricity per building per year (number of buildings)", title_fontsize=10)
    fig.suptitle(f"Yearly electricity each roof could generate: {b['kwh_yr'].sum() / 1e6:,.0f} GWh in total "
                 "(technical potential, before rooftop objects)", x=0.01, ha="left", fontsize=13, fontweight="bold")
    footer(fig)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def map_campus_roofs(path) -> dict:
    """Shade loss and the cells left after losses 1-3, on the IIIT-B roofs (test area grids)."""
    tier = "tierA"
    p = paths(tier)
    hb = gpd.read_file(p["interim"] / "buildings_height.gpkg")
    setback, lim = CFG["usable"]["setback_m"], CFG["usable"]["irr_loss_max"]
    a, g = measure(hb, p, tier, setback, lim)
    c = iiitb_point()
    half_w, half_h = 230, 170
    wx0, wy1 = round(c.x - half_w), round(c.y + half_h)
    w, h = 2 * half_w, 2 * half_h

    r1, c1 = int(g["y1"] - wy1), int(wx0 - g["x0"])                    # 1 m grid
    loss = g["loss1"][r1:r1 + h, c1:c1 + w].astype(float)
    loss[loss < 0] = np.nan
    r2, c2 = int((g["y1"] - wy1) / SUB), int((wx0 - g["x0"]) / SUB)    # 0.5 m grid
    n2h, n2w = int(h / SUB), int(w / SUB)
    ids = g["ids"][r2:r2 + n2h, c2:c2 + n2w]
    kept = g["kept"][r2:r2 + n2h, c2:c2 + n2w]
    shaded = np.repeat(np.repeat(np.nan_to_num(loss, nan=0) > lim, 2, axis=0), 2, axis=1)
    win = box(wx0, wy1 - h, wx0 + w, wy1)
    roofs = a[a.intersects(win)]
    foot = rasterize(((geom, 1) for geom in roofs.geometry), out_shape=ids.shape,
                     transform=from_origin(wx0, wy1, SUB, SUB), fill=0, dtype="uint8").astype(bool)
    inner = ids > 0
    cat = np.zeros(ids.shape, np.uint8)
    cat[foot & ~inner] = 1                         # edge strip
    cat[inner & shaded] = 2                        # shade over the limit
    cat[inner & ~shaded & ~kept] = 3               # too narrow for a panel
    cat[kept] = 4                                  # usable
    rgb = {0: "#ffffff", 1: GREY, 2: ORANGE, 3: AQUA, 4: BLUE}
    img = np.array([matplotlib.colors.to_rgb(rgb[i]) for i in range(5)])[cat]
    extent = (wx0, wx0 + w, wy1 - h, wy1)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(15, 6.6))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.86, bottom=0.17, wspace=0.03)
    breaks = [0.02, 0.05, 0.10, 0.20]
    shade_cols = ["#f2f0f7", "#cbc9e2", "#9e9ac8", "#756bb1", "#54278f"]   # ColorBrewer Purples
    lc = classify(np.nan_to_num(loss, nan=0), breaks)
    limg = np.array([matplotlib.colors.to_rgba(x) for x in shade_cols])[lc]
    limg[np.isnan(loss)] = (1, 1, 1, 0)
    ax1.imshow(limg, extent=extent, interpolation="nearest")
    roofs.boundary.plot(ax=ax1, color="#555555", lw=0.5)
    ax1.set_title("a) Share of yearly sunlight lost to shade (1 m cells)", loc="left", fontsize=11)
    ax2.imshow(img, extent=extent, interpolation="nearest")
    roofs.boundary.plot(ax=ax2, color="#555555", lw=0.5)
    ax2.set_title("b) What is left for panels (0.5 m cells)", loc="left", fontsize=11)
    for ax in (ax1, ax2):
        frame(ax, (extent[0], extent[2], extent[1], extent[3]))
        scale_bar(ax, 50)
        mark_iiitb(ax, size=120)
    north_arrow(ax1)
    shade_labels = class_labels([v * 100 for v in breaks], fmt=lambda v: f"{v:g}%")
    l1 = [Patch(facecolor=col, edgecolor="#999999", lw=0.5, label=lab) for col, lab in zip(shade_cols, shade_labels)]
    l2 = [Patch(color=BLUE, label="usable"), Patch(color=GREY, label=f"edge strip ({setback:g} m)"),
          Patch(color=ORANGE, label=f"shade: over {lim:.0%} of sunlight lost"), Patch(color=AQUA, label="too narrow for a 2 m × 1 m panel")]
    ax1.legend(handles=l1, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=5, frameon=False, fontsize=9)
    ax2.legend(handles=l2, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=2, frameon=False, fontsize=9)
    sel = roofs["footprint_m2"].sum()
    share = {k: float(v) for k, v in {
        "edge": roofs["setback_m2"].sum() / sel, "shade": roofs["shade_m2"].sum() / sel,
        "narrow": roofs["narrow_m2"].sum() / sel, "usable": roofs["after_shade_m2"].sum() / sel}.items()}
    fig.suptitle(f"How usable roof area is found, on the IIIT-B campus ({w} m × {h} m): "
                 f"{share['usable']:.0%} of these roofs is usable", x=0.01, ha="left", fontsize=13, fontweight="bold")
    footer(fig, "Height model from Open Buildings 2.5D (2023); 255 sun positions weighted by NASA POWER sunlight "
                "(2015–2024). Projection: UTM zone 43N (EPSG:32643).")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return {"buildings": len(roofs), **share}


def map_hotspots(path):
    pf = paths("full")
    g = gpd.read_file(pf["interim"] / "hex_res9.gpkg")
    aoi = aoi_gdf("full")
    moran = pd.read_csv(pf["tables"] / "T9_moran.csv").iloc[0]
    cls = classify(g["gwh_per_km2"], DENSITY_BREAKS)
    gi_col = {"hot spot": HOT, "cold spot": COLD, "not significant": NEUTRAL}

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(14.5, 7.6))
    fig.subplots_adjust(left=0.01, right=0.99, top=0.86, bottom=0.14, wspace=0.03)
    g.plot(ax=ax1, color=np.array(RAMP)[cls], edgecolor="white", lw=0.5)
    g.plot(ax=ax2, color=g["gi"].map(gi_col), edgecolor="white", lw=0.5)
    view = g.total_bounds + np.array([-80, -450, 500, 80])          # room for the scale bar and north arrow
    for ax in (ax1, ax2):
        aoi.boundary.plot(ax=ax, color=INK, lw=1)
        mark_iiitb(ax, size=130)
        frame(ax, view)
        scale_bar(ax, 1000, loc=(0.04, 0.015))
    north_arrow(ax1, loc=(0.965, 0.9))
    ax1.set_title("a) Potential per hexagon (about 0.1 km² each)", loc="left", fontsize=11)
    ax2.set_title("b) Getis-Ord Gi* hot and cold spots (false discovery rate 5%)", loc="left", fontsize=11)
    counts = pd.Series(cls).value_counts()
    labels = class_labels(DENSITY_BREAKS)
    ax1.legend(handles=[Patch(color=RAMP[i], label=f"{labels[i]} ({counts.get(i, 0)})") for i in range(len(RAMP))],
               loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=5, frameon=False, fontsize=9,
               title="GWh per km² of land per year (number of hexagons)", title_fontsize=9.5)
    gc = g["gi"].value_counts()
    ax2.legend(handles=[Patch(color=gi_col[k], label=f"{k} ({gc.get(k, 0)})") for k in gi_col],
               loc="upper center", bbox_to_anchor=(0.5, -0.01), ncol=3, frameon=False, fontsize=9,
               title="Gi* class (number of hexagons)", title_fontsize=9.5)
    fig.suptitle(f"Rooftop solar potential is clustered: Moran's I = {moran['morans_i']:.2f} "
                 f"(p = {moran['p_perm']:.3f}, 999 permutations)", x=0.01, ha="left", fontsize=13, fontweight="bold")
    footer(fig, "H3 hexagons at resolution 9 with at least half their area in the study area; queen neighbours. "
                "Projection: UTM zone 43N (EPSG:32643).")
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


# ---------------------------------------------------------------- charts

def chart_area_losses(path):
    t = pd.read_csv(paths("full")["tables"] / "T7_area_losses.csv").set_index("size_class")
    order = ["S", "M", "L", "XL", "all"]
    segs = [("usable_pct", "Usable", BLUE, "white"), ("setback_pct", "Edge strip (0.5 m)", GREY, INK),
            ("shade_pct", "Shade (over 10% of sunlight lost)", ORANGE, INK), ("narrow_pct", "Too narrow for a panel", AQUA, INK)]
    fig, ax = plt.subplots(figsize=(11, 4.8))
    fig.subplots_adjust(left=0.2, right=0.8, top=0.8, bottom=0.12)
    for y, k in enumerate(order):
        left = 0.0
        for col, lab, colour, txt in segs:
            v = float(t.loc[k, col])
            ax.barh(y, v, left=left, height=0.62, color=colour, edgecolor="white", lw=1.5, label=lab if y == 0 else None)
            if v >= 5:
                ax.text(left + v / 2, y, f"{v:.0f}%", ha="center", va="center", fontsize=10, color=txt,
                        fontweight="bold" if col == "usable_pct" else "normal")
            left += v
        ax.text(101.5, y, f"shade {t.loc[k, 'shade_pct']:.1f}%, too narrow {t.loc[k, 'narrow_pct']:.1f}%",
                va="center", fontsize=9, color=INK2)
    ax.set_yticks(range(len(order)), [f"{SIZE_NAMES[k]}\n{int(t.loc[k, 'buildings']):,} buildings" for k in order])
    ax.get_yticklabels()[-1].set_fontweight("bold")
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xticks([0, 25, 50, 75, 100], ["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("Share of roof (footprint) area")
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.02), ncol=4, frameon=False, fontsize=9.5)
    ax.set_title("Where roof area is lost: the edge strip costs small houses the most", loc="left", pad=34)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def chart_energy_by_size(path):
    t = pd.read_csv(paths("full")["tables"] / "T8_energy_summary.csv").set_index("size_class")
    order = ["S", "M", "L", "XL"]
    nb = t.loc[order, "buildings"] / t.loc["all", "buildings"] * 100
    ne = t.loc[order, "share_of_energy_pct"]
    x = np.arange(len(order))
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.subplots_adjust(left=0.08, right=0.98, top=0.8, bottom=0.14)
    for off, vals, colour, lab in ((-0.2, nb, BLUE, "Share of buildings"), (0.2, ne, ORANGE, "Share of yearly electricity")):
        ax.bar(x + off, vals, width=0.38, color=colour, edgecolor="white", lw=1.5, label=lab)
        for xi, v in zip(x + off, vals):
            ax.text(xi, v + 0.8, f"{v:.0f}%", ha="center", va="bottom", fontsize=10, color=INK)
    ax.set_xticks(x, [SIZE_NAMES[k] for k in order])
    ax.set_ylabel("Percent")
    ax.set_ylim(0, max(nb.max(), ne.max()) * 1.18)
    ax.yaxis.grid(True, color="#eeeeee")
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False)
    ax.set_title(f"{nb['XL']:.0f}% of buildings (roofs over 500 m²) could give {ne['XL']:.0f}% of the electricity",
                 loc="left", pad=28)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def chart_monthly_sunlight(path):
    t = pd.read_csv(paths("full")["tables"] / "T4_solar_resource.csv")
    m = t[t["month"].astype(str) != "year"].copy()
    m["month"] = m["month"].astype(int)
    yr = t[t["month"].astype(str) == "year"].iloc[0]
    sol = load_json(ROOT / "data" / "interim" / "solar" / "solar_resource.json")
    names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    fig, ax = plt.subplots(figsize=(10, 5))
    fig.subplots_adjust(left=0.08, right=0.98, top=0.8, bottom=0.16)
    ax.bar(m["month"], m["nasa_direct_kwh_m2"], color=ORANGE, edgecolor="white", lw=1.5, width=0.7, label="Direct sunlight")
    ax.bar(m["month"], m["nasa_diffuse_kwh_m2"], bottom=m["nasa_direct_kwh_m2"], color=BLUE, edgecolor="white", lw=1.5,
           width=0.7, label="Diffuse sky light (not blocked by buildings in this model)")
    for mm, tot in zip(m["month"], m["nasa_total_kwh_m2"]):
        ax.text(mm, tot + 2, f"{tot:.0f}", ha="center", va="bottom", fontsize=9, color=INK)
    ax.axvspan(5.5, 9.5, color="#f5f5f5", zorder=0)
    ax.text(7.5, float(m["nasa_total_kwh_m2"].max()) * 1.08, "monsoon", ha="center", fontsize=9, color=INK2)
    ax.set_xticks(range(1, 13), names)
    ax.set_ylabel("kWh per m² per month (flat surface)")
    ax.set_ylim(0, float(m["nasa_total_kwh_m2"].max()) * 1.15)
    ax.spines[["top", "right"]].set_visible(False)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=2, frameon=False, fontsize=9.5)
    ax.set_title("Monthly sunlight at IIIT-B: direct sunlight falls by more than half in the monsoon", loc="left", pad=28)
    fig.text(0.08, 0.02, f"NASA POWER {sol['nasa_years'][0]}–{sol['nasa_years'][1]}: {yr['nasa_total_kwh_m2']:,.0f} kWh per m² "
             f"per year ({yr['direct_share_of_total']:.0%} direct). Yearly PV output used: "
             f"{sol['pvout_kwh_per_kwp_yr']:,.0f} kWh per kWp (Global Solar Atlas).", fontsize=8.5, color=INK2)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


def chart_workflow(path):
    fig = plt.figure(figsize=(14, 7.2))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    cols = {"data": 0.115, "model": 0.385, "analysis": 0.655, "out": 0.885}
    widths = {"data": 0.2, "model": 0.25, "analysis": 0.2, "out": 0.17}
    heads = {"data": "Open data", "model": "Model (every building)", "analysis": "Analysis", "out": "Outputs"}
    colours = {"data": "#e8f1fc", "model": "#fdeee6", "analysis": "#e3f6f1", "out": "#f2f2f2"}
    edges = {"data": BLUE, "model": ORANGE, "analysis": AQUA, "out": "#9e9e9e"}
    boxes = {}

    def add(key, col, y, text, h=0.095):
        x, w = cols[col], widths[col]
        ax.add_patch(FancyBboxPatch((x - w / 2, y - h / 2), w, h, boxstyle="round,pad=0.006,rounding_size=0.012",
                                    facecolor=colours[col], edgecolor=edges[col], lw=1.4))
        ax.text(x, y, text, ha="center", va="center", fontsize=11.5, color=INK, linespacing=1.25)
        boxes[key] = (x, y, w, h)

    def arrow(a, b, side_a="right", side_b="left"):
        xa, ya, wa, ha = boxes[a]
        xb, yb, wb, hb = boxes[b]
        pa = {"right": (xa + wa / 2 + 0.006, ya), "bottom": (xa, ya - ha / 2 - 0.006)}[side_a]
        pb = {"left": (xb - wb / 2 - 0.006, yb), "top": (xb, yb + hb / 2 + 0.006)}[side_b]
        ax.annotate("", xy=pb, xytext=pa, arrowprops={"arrowstyle": "-|>", "color": "#777777", "lw": 1.2,
                                                      "shrinkA": 0, "shrinkB": 0})

    for k, x in cols.items():
        ax.text(x, 0.955, heads[k], ha="center", va="center", fontsize=14, fontweight="bold", color=INK)
    ys = [0.85, 0.71, 0.57, 0.43, 0.29, 0.15]
    add("d1", "data", ys[0], "Building outlines\nGoogle Open Buildings v3")
    add("d2", "data", ys[1], "Building heights\nOpen Buildings 2.5D (2023)")
    add("d3", "data", ys[2], "Hourly sunlight\nNASA POWER 2015–2024")
    add("d6", "data", ys[5], "PV output per kWp\nGlobal Solar Atlas")
    add("m1", "model", ys[0], "1  Clean outlines\nconfidence ≥ 0.762, area ≥ 20 m²")
    add("m2", "model", ys[1], "2  Height for each building\n(3-level fallback)")
    add("m3", "model", ys[2], "3  255 sun positions,\nweighted by sunlight")
    add("m4", "model", ys[3], "4  1 m height model and\nshadow casting → yearly shade loss")
    add("m5", "model", ys[4], "5  Usable area: edge strip,\nshade, too-narrow strips")
    add("m6", "model", ys[5], "6  kWp (10 m² per kWp), 540 W\npanels, kWh per year")
    ay = [0.85, 0.675, 0.5, 0.325, 0.15]
    add("a1", "analysis", ay[0], "Hotspots: Moran's I,\nLISA, Gi* on H3 hexagons", h=0.11)
    add("a2", "analysis", ay[1], "Accuracy: comparison\nwith Google Solar API", h=0.11)
    add("a3", "analysis", ay[2], "Sensitivity: one\nassumption at a time", h=0.11)
    add("a4", "analysis", ay[3], "Whole city: all 243\nBBMP wards", h=0.11)
    add("a5", "analysis", ay[4], "Cost, subsidy and\npayback per building", h=0.11)
    add("o1", "out", 0.71, "Building GeoPackage\nand results table", h=0.11)
    add("o2", "out", 0.5, "Maps and charts", h=0.09)
    add("o3", "out", 0.29, "Interactive web map", h=0.09)
    for d, m in (("d1", "m1"), ("d2", "m2"), ("d3", "m3"), ("d6", "m6")):
        arrow(d, m)
    for a, b in (("m1", "m2"), ("m2", "m3"), ("m3", "m4"), ("m4", "m5"), ("m5", "m6")):
        arrow(a, b, "bottom", "top")
    for a in ("a1", "a2", "a3", "a4", "a5"):
        arrow("m6", a)
    bus = (cols["analysis"] + widths["analysis"] / 2 + cols["out"] - widths["out"] / 2) / 2
    ax.plot([bus, bus], [ay[-1], ay[0]], color="#777777", lw=1.2)
    for a in ("a1", "a2", "a3", "a4", "a5"):
        xa, ya, wa, _ = boxes[a]
        ax.plot([xa + wa / 2 + 0.006, bus], [ya, ya], color="#777777", lw=1.2)
    for o in ("o1", "o2", "o3"):
        xo, yo, wo, _ = boxes[o]
        ax.annotate("", xy=(xo - wo / 2 - 0.006, yo), xytext=(bus, yo),
                    arrowprops={"arrowstyle": "-|>", "color": "#777777", "lw": 1.2, "shrinkA": 0, "shrinkB": 0})
    ax.text(0.5, 0.03, "All calculations in metres (UTM 43N). Every setting is in config.yaml; each step is one script "
            "(src/s01 … s14).", ha="center", fontsize=10.5, color=INK2)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)


# ---------------------------------------------------------------- web map

HEIGHT_CODES = ["raster", "raster_low_conf", "single_storey", "knn_fill"]
HEIGHT_NAMES = ["2.5D layer", "2.5D layer, weak detection", "assumed single storey", "neighbours' median"]


def web_map(b: gpd.GeoDataFrame, path):
    pf = paths("full")
    geo = b.geometry.simplify(0.3).to_crs(WGS84).values
    code = {k: i for i, k in enumerate(HEIGHT_CODES)}
    has_econ = "payback_yr" in b
    rows = []
    for r, g in zip(b.itertuples(), geo):
        if g.geom_type != "Polygon":
            g = max(g.geoms, key=lambda x: x.area)
        xy = np.round(np.asarray(g.exterior.coords)[:-1] * 1e6).astype(np.int64)
        flat = np.vstack([xy[:1], np.diff(xy, axis=0)]).ravel().tolist()
        rows.append([int(r.bldg_id), r.size_class, round(r.footprint_m2), round(r.setback_m2), round(r.shade_m2),
                     round(r.usable_m2), round(r.kwp, 1), int(r.panels), round(r.kwh_yr / 1000, 1), round(r.co2_t_yr, 1),
                     round(r.height_m, 1), code.get(r.height_src, 0)]
                    + ([round(r.cost_inr), round(r.subsidy_inr), round(r.saving_inr_yr),
                        None if pd.isna(r.payback_yr) else round(r.payback_yr, 1)] if has_econ else [])
                    + [flat])
    hexes = gpd.read_file(pf["interim"] / "hex_res9.gpkg").to_crs(WGS84)
    hexes = hexes[["gwh_per_km2", "buildings", "roof_cover_pct", "gi", "geometry"]].round({"gwh_per_km2": 1, "roof_cover_pct": 1})
    hexes["geometry"] = hexes.geometry.set_precision(1e-6)
    aoi = aoi_gdf("full").to_crs(WGS84)
    x0, y0, x1, y1 = aoi.total_bounds
    city = None
    if CITY_GPKG.exists():
        w = gpd.read_file(CITY_GPKG, layer="wards").to_crs(WGS84)
        w = w[["ward_no", "ward", "area_km2", "buildings", "capacity_mwp", "energy_gwh_yr", "gwh_per_km2", "roof_cover_pct",
               "share_of_city_pct", "gi", "geometry"]].round(2)
        w["geometry"] = w.geometry.simplify(0.0001).set_precision(1e-5)
        cs = pd.read_csv(pf["tables"] / "T13_city_summary.csv").iloc[-1]
        city = {"wards": json.loads(w.to_json()), "buildings": int(cs["buildings"]), "mwp": round(float(cs["capacity_mwp"])),
                "gwh": round(float(cs["energy_gwh_yr"]))}
    data = {
        "city": city,
        "bounds": [[y0, x0], [y1, x1]],
        "iiitb": [CFG["aoi"]["iiitb_point"][1], CFG["aoi"]["iiitb_point"][0]],
        "aoi": json.loads(aoi.to_json()),
        "hex": json.loads(hexes.to_json()),
        "b": rows,
        "height_src": HEIGHT_NAMES,
        "energy": {"breaks": ENERGY_BREAKS, "colours": RAMP, "none": LIGHT, "labels": class_labels(ENERGY_BREAKS)},
        "density": {"breaks": DENSITY_BREAKS, "colours": RAMP, "labels": class_labels(DENSITY_BREAKS)},
        "gi": {"hot spot": "#a50f15", "cold spot": "#08519c"},   # darker than on the static map: drawn as outlines over the hexagons
        "econ": {"tariff": CFG["economics"]["tariff_inr_per_kwh"], "cost": CFG["economics"]["cost_inr_per_kwp"]} if has_econ else None,
        "totals": {"buildings": len(b), "mwp": round(b["kwp"].sum() / 1000), "gwh": round(b["kwh_yr"].sum() / 1e6)},
        "source": "Data: Google Open Buildings v3 and 2.5D, Global Solar Atlas, NASA POWER. DAS 703 GIS project, IIIT Bangalore.",
    }
    payload = json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    web = ROOT / "src" / "web"
    vendor = web / "vendor" / "leaflet-1.9.4"
    html = (web / "map_template.html").read_text()
    html = html.replace("/*LEAFLET_CSS*/", (vendor / "leaflet.css").read_text())
    html = html.replace("/*LEAFLET_JS*/", (vendor / "leaflet.js").read_text())
    html = html.replace("/*DATA*/", payload)
    path.write_text(html)
    return path.stat().st_size


# ---------------------------------------------------------------- main

def main() -> int:
    pf = paths("full")
    for d in (pf["maps"], pf["figures"], pf["web"]):
        d.mkdir(parents=True, exist_ok=True)
    hb = gpd.read_file(pf["interim"] / "buildings_height.gpkg")
    b = gpd.read_file(pf["interim"] / "buildings_results.gpkg")

    map_study_area(hb, pf["maps"] / "M1_study_area.png")
    map_building_energy(b, pf["maps"] / "M2_building_energy.png")
    campus = map_campus_roofs(pf["maps"] / "M3_campus_roofs.png")
    log.info("campus close-up: %d roofs; edge strip %.1f%%, shade %.1f%%, too narrow %.1f%%, usable %.1f%%",
             campus["buildings"], 100 * campus["edge"], 100 * campus["shade"], 100 * campus["narrow"], 100 * campus["usable"])
    map_hotspots(pf["maps"] / "M4_hotspots.png")
    chart_workflow(pf["figures"] / "F0_workflow.png")
    chart_monthly_sunlight(pf["figures"] / "F3_monthly_sunlight.png")
    chart_area_losses(pf["figures"] / "F7_area_losses.png")
    chart_energy_by_size(pf["figures"] / "F8_energy_by_size.png")
    package(b)
    log.info("saved 4 maps in %s and 4 charts in %s", pf["maps"].relative_to(ROOT), pf["figures"].relative_to(ROOT))
    return 0


def package(b: gpd.GeoDataFrame):
    """The final GeoPackage and the web map; city layers are added once step 13 has run."""
    pf = paths("full")
    econ = pf["interim"] / "buildings_econ.csv"
    if econ.exists():                       # step 14: cost, subsidy, saving and payback
        b = b.merge(pd.read_csv(econ), on="bldg_id", how="left")
    gpkg = pf["out"] / "rooftop_solar_buildings.gpkg"
    gpkg.unlink(missing_ok=True)
    b.to_file(gpkg, layer="buildings", driver="GPKG")
    gpd.read_file(pf["interim"] / "hex_res9.gpkg").to_file(gpkg, layer="hexagons", driver="GPKG")
    if CITY_GPKG.exists():
        for layer, name in (("wards", "city_wards"), ("hexagons_res8", "city_hexagons_res8")):
            gpd.read_file(CITY_GPKG, layer=layer).to_file(gpkg, layer=name, driver="GPKG")
    log.info("GeoPackage: %s (%d buildings, %.1f MB)", gpkg.relative_to(ROOT), len(b), gpkg.stat().st_size / 1e6)
    size = web_map(b, pf["web"] / "index.html")
    log.info("web map: %s (%.1f MB)", (pf["web"] / "index.html").relative_to(ROOT), size / 1e6)


if __name__ == "__main__":
    raise SystemExit(main())
