"""Live demonstration of the project, step by step, for showing the work in class.

Everything here is recomputed on the spot from files in this repository
(outputs/rooftop_solar_buildings.gpkg and the code in src/), so the numbers on the
slides can be checked live. Press Enter to move to the next part.

    python demo.py                     all parts, pausing between them
    python demo.py --no-pause          run straight through
    python demo.py --part 4            one part only (1 to 7)
    python demo.py --building 12345    walk through another building (part 4)
    python demo.py --no-plots          do not open the shadow picture (part 3)

Part 7 needs internet; the other parts work offline.
"""
from __future__ import annotations

import argparse
import sys
import time
import warnings

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore")

from src.common import CFG, ROOT  # noqa: E402

GPKG = ROOT / "outputs" / "rooftop_solar_buildings.gpkg"
E, ECO = CFG["energy"], CFG["economics"]
PVOUT = 1602  # kWh per kWp per year at IIIT-B, Global Solar Atlas (checked live in part 7)


def header(n: int, title: str, pause: bool):
    if pause and n > 1:
        input("\n  [Enter] for the next part ")
    print("\n" + "=" * 72 + f"\n  PART {n}. {title}\n" + "=" * 72)


def row(label: str, value, note: str = ""):
    print(f"  {label:<44} {value:>14}  {note}")


def buildings():
    import geopandas as gpd
    return gpd.read_file(GPKG, layer="buildings")


# ---------------------------------------------------------------- 1. the data

def part_data(b):
    print("  Source: Google Open Buildings v3 outlines + 2.5D heights, cleaned in src/s01 and src/s02.")
    row("Buildings analysed in the 6 km x 6 km area", f"{len(b):,}", "(slide 4: 33,927)")
    row("Lowest detection confidence kept", f"{b['confidence'].min():.2f}", "(limit 0.762; stored to 2 decimals)")
    row("Smallest footprint kept (m2)", f"{b['footprint_m2'].min():.1f}", "(limit 20 m2)")
    row("Total roof footprint (km2)", f"{b['footprint_m2'].sum() / 1e6:.2f}")
    print("\n  Where each building's height comes from (slide 6):")
    for src, share in (b["height_src"].value_counts(normalize=True) * 100).items():
        row(f"    {src}", f"{share:.1f}%")
    print("\n  Buildings by size class:")
    for c, n in b["size_class"].value_counts().reindex(["S", "M", "L", "XL"]).items():
        row(f"    {c}", f"{n:,}")


# ---------------------------------------------------------------- 2. the sun

def part_sun():
    import pvlib
    s = CFG["sun"]
    lon, lat = CFG["aoi"]["iiitb_point"]
    loc = pvlib.location.Location(lat, lon, tz=CFG["project"]["timezone"])
    rows = []
    for m in range(1, 13):
        day = pd.Timestamp(year=2023, month=m, day=s["day_of_month"]).date()
        t = pd.date_range(f"{day} {s['start_time']}", f"{day} {s['end_time']}",
                          freq=f"{s['step_minutes']}min", tz=CFG["project"]["timezone"])
        sp = loc.get_solarposition(t)
        rows.append(pd.DataFrame({"time": t, "elevation": sp["apparent_elevation"].values,
                                  "azimuth": sp["azimuth"].values}))
    p = pd.concat(rows, ignore_index=True)
    up = p[p["elevation"] > s["min_elevation_deg"]]
    print(f"  Sun position computed live with pvlib for IIIT-B ({lat}, {lon}).")
    print(f"  Rule: the {s['day_of_month']}st of every month, every {s['step_minutes']} min, "
          f"{s['start_time']} to {s['end_time']}, sun above {s['min_elevation_deg']} degrees.")
    row("Times sampled", len(p))
    row("Sun positions used", len(up), "(slide 6: 255)")
    print("\n  Highest sun on three key days:")
    for label, month in (("21 March (equinox)", 3), ("21 June (longest day)", 6), ("21 December (shortest)", 12)):
        d = up[up["time"].dt.month == month]
        top = d.loc[d["elevation"].idxmax()]
        row(f"    {label}", f"{top['elevation']:.1f} deg", f"at {top['time']:%H:%M}")
    t4 = pd.read_csv(ROOT / "outputs" / "tables" / "T4_solar_resource.csv")
    print("\n  Monthly sunlight from NASA POWER, 2015-2024 (outputs/tables/T4_solar_resource.csv, slide 6 chart):")
    print("  " + "  ".join(f"{calendar_abbr(int(m))} {v:.0f}" for m, v in zip(t4["month"], t4["nasa_total_kwh_m2"])
                           if str(m).isdigit()))


def calendar_abbr(m: int) -> str:
    import calendar
    return calendar.month_abbr[m]


# ---------------------------------------------------------------- 3. the shadow model

def part_shadows(plots: bool):
    from src.s05_shadows import geometry_check, shadow_mask
    print("  Running the real shadow kernel from src/s05_shadows.py on test blocks.")
    t0 = time.time()
    res = geometry_check()
    print(f"  (first run compiles the kernel: {time.time() - t0:.1f} s)\n")
    row("10 m block, sun at 45 deg in the south", f"{res['sun in the south']} m", "shadow (expected 10)")
    row("10 m block, sun at 45 deg in the east", f"{res['sun in the east']} m", "shadow (expected 10)")
    row("10 m block, sun at 45 deg in the north-west", f"{res['sun in the north-west']} m", "shadow (expected 10)")
    row("Shadow on a 4 m roof next to the block", f"{res['on a 4 m roof']} m", "(expected 6)")
    row("Flat roof shading itself", f"{res['flat roof shading itself (cells)']} cells", "(expected 0)")
    row("Geometry test", "PASSED" if res["ok"] else "FAILED")
    if plots:
        import matplotlib.pyplot as plt
        n = 120
        dsm = np.zeros((n, n), np.float32)
        dsm[50:70, 50:70] = 10.0      # 10 m tall block
        dsm[50:70, 20:50] = 4.0       # 4 m house next to it
        fig, axes = plt.subplots(1, 3, figsize=(13, 4.6))
        for ax, (az, el, title) in zip(axes, ((180, 45, "Sun in the south, 45 deg"),
                                              (90, 45, "Sun in the east, 45 deg"),
                                              (135, 20, "Sun in the south-east, 20 deg (winter morning)"))):
            m = shadow_mask(dsm, az, el)
            img = np.where(dsm > 0, 0.55, 1.0)
            img = np.where(m, 0.2, img)
            ax.imshow(img, cmap="gray", vmin=0, vmax=1, origin="upper")
            ax.set_title(title, fontsize=10)
            ax.set_xticks([]); ax.set_yticks([])
        fig.suptitle("Shadow kernel live: grey = buildings (10 m block, 4 m house), black = shadow; north is up; 1 cell = 1 m",
                     fontsize=11)
        fig.tight_layout()
        print("\n  A picture window opened; close it to continue.")
        plt.show()


# ---------------------------------------------------------------- 4. one building

def pick_building(b, bldg_id):
    """The building asked for, or else the largest one near the IIIT-B point."""
    if bldg_id is not None:
        return b[b["bldg_id"] == bldg_id].iloc[0]
    from shapely.geometry import Point
    import geopandas as gpd
    lon, lat = CFG["aoi"]["iiitb_point"]
    pt = gpd.GeoSeries([Point(lon, lat)], crs="EPSG:4326").to_crs(b.crs).iloc[0]
    near = b[b.distance(pt) < 150]
    return near.loc[near["footprint_m2"].idxmax()]


def part_building(b, bldg_id):
    r = pick_building(b, bldg_id)
    if bldg_id is None:
        print("  Default: the largest building within 150 m of the IIIT-B point.")
    print(f"  Building {r['bldg_id']} (plus code {r['plus_code']}), size class {r['size_class']}, "
          f"height {r['height_m']:.1f} m ({r['height_src']}).")
    print(f"  Google Maps: https://www.google.com/maps?q={r['lat']:.6f},{r['lon']:.6f}\n")
    row("Footprint (m2)", f"{r['footprint_m2']:,.1f}")
    row("  minus 0.5 m edge strip", f"-{r['setback_m2']:,.1f}")
    row("  minus cells losing over 10% of sunlight", f"-{r['shade_m2']:,.1f}")
    row("  minus strips too narrow for a 2 x 1 m panel", f"-{r['narrow_m2']:,.1f}")
    row("= Usable roof area (m2)", f"{r['usable_m2']:,.1f}",
        f"({r['usable_m2'] / r['footprint_m2'] * 100:.0f}% of the roof)")
    print("\n  Recomputing the energy with the formulas on slide 9:")
    kwp = r["usable_m2"] / E["m2_per_kwp"]
    panels = int(kwp * 1000 // E["panel_w"])
    kwh = kwp * PVOUT
    row(f"kWp = usable / {E['m2_per_kwp']}", f"{kwp:,.2f}", f"stored: {r['kwp']:,.2f}")
    row(f"Panels = kWp x 1000 / {E['panel_w']} W", f"{panels:,}", f"stored: {int(r['panels']):,}")
    row(f"kWh per year = kWp x {PVOUT}", f"{kwh:,.0f}", f"stored: {r['kwh_yr']:,.0f}")
    print(f"  (stored value uses the Global Solar Atlas figure at this exact spot: "
          f"{r['kwh_yr'] / r['kwp']:,.2f} kWh per kWp)")
    print("\n  Cost and payback (slide 13):")
    row(f"Cost = kWp x Rs {ECO['cost_inr_per_kwp']:,}", f"Rs {r['cost_inr']:,.0f}")
    row("PM Surya Ghar subsidy", f"Rs {r['subsidy_inr']:,.0f}",
        "(only buildings under 500 m2)" if r["subsidy_inr"] == 0 else "")
    row(f"Saving per year = kWh x Rs {ECO['tariff_inr_per_kwh']}", f"Rs {r['saving_inr_yr']:,.0f}")
    row("Simple payback (years)", f"{r['payback_yr']:.1f}")


# ---------------------------------------------------------------- 5. totals

def part_totals(b):
    v = b[b["viable"]]
    print("  Recomputed from all buildings in outputs/rooftop_solar_buildings.gpkg:\n")
    row("Roofs that can take panels", f"{len(v):,} of {len(b):,}", "(slide 9: 33,602)")
    row("Panels of 540 W", f"{int(v['panels'].sum()):,}", "(slide 9: 871,369)")
    row("Capacity (MWp)", f"{v['kwp'].sum() / 1e3:,.0f}", "(slide 9: 480)")
    row("Energy (GWh per year)", f"{v['kwh_yr'].sum() / 1e6:,.0f}", "(slide 9: 768)")
    row("Median system per roof (kWp)", f"{v['kwp'].median():.1f}", "(slide 9: 7.8)")
    fp = b["footprint_m2"].sum()
    print()
    row("Usable share of roof area", f"{b['usable_m2'].sum() / fp * 100:.1f}%", "(slide 10: 84%)")
    row("Lost to the edge strip", f"{b['setback_m2'].sum() / fp * 100:.1f}%")
    row("Lost to shade", f"{b['shade_m2'].sum() / fp * 100:.1f}%", "(slide 10: 2.3%)")
    row("Lost to narrow strips", f"{b['narrow_m2'].sum() / fp * 100:.1f}%")
    xl = b["size_class"] == "XL"
    print()
    row("Roofs over 500 m2: share of buildings", f"{xl.mean() * 100:.1f}%", "(slide 10: 5%)")
    row("Roofs over 500 m2: share of energy", f"{v.loc[v['size_class'] == 'XL', 'kwh_yr'].sum() / v['kwh_yr'].sum() * 100:.1f}%",
        "(slide 10: 37%)")
    home = v[v["size_class"] == "S"]
    row("Median payback, small houses (years)", f"{home['payback_yr'].median():.1f}", "(slide 13: 2.5)")


# ---------------------------------------------------------------- 6. clustering

def part_moran():
    import geopandas as gpd
    import esda
    from libpysal.weights import Queen
    h = gpd.read_file(GPKG, layer="hexagons")
    w = Queen.from_dataframe(h, use_index=True, silence_warnings=True)
    w.transform = "r"
    np.random.seed(CFG["project"]["seed"])
    t0 = time.time()
    mi = esda.Moran(h["gwh_per_km2"].to_numpy(), w, permutations=999)
    print(f"  Global Moran's I on {len(h)} H3 hexagons, queen neighbours, 999 random shuffles "
          f"({time.time() - t0:.1f} s):\n")
    row("Moran's I", f"{mi.I:.3f}", "(slide 11: 0.48)")
    row("Expected if random", f"{mi.EI:.3f}")
    row("p-value from shuffles", f"{mi.p_sim:.3f}", "(slide 11: 0.001)")
    better = int((mi.sim >= mi.I).sum())
    row("Shuffles that beat the real map", f"{better} of 999")
    print()
    for label, n in h["gi"].value_counts().items():
        row(f"Gi* {label}", n)
    hot = h["gi"].astype(str).str.lower().str.contains("hot")
    row("Hot spots: share of energy", f"{h.loc[hot, 'kwh'].sum() / h['kwh'].sum() * 100:.1f}%", "(slide 11: 5.2%)")
    row("Hot spots: share of land", f"{h.loc[hot, 'inside_km2'].sum() / h['inside_km2'].sum() * 100:.1f}%",
        "(slide 11: 3.4%)")


# ---------------------------------------------------------------- 7. live sources

def part_sources():
    from src.s00_check_sources import CHECKS
    print("  Contacting every data source live (needs internet).\n")
    for name, fn in CHECKS:
        t0 = time.time()
        try:
            status, detail = fn()
        except Exception as e:
            status, detail = "FAIL", f"{type(e).__name__}: {str(e)[:100]}"
        if name == "Google Solar API" and status != "OK":
            detail = "skipped here: the API key is not stored on this laptop (see T0_source_check.csv)"
            status = "SKIP"
        print(f"  {status:<5} {name:<34} {time.time() - t0:4.1f}s  {detail}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--part", type=int, choices=range(1, 8))
    ap.add_argument("--building", type=int)
    ap.add_argument("--no-pause", action="store_true")
    ap.add_argument("--no-plots", action="store_true")
    a = ap.parse_args()
    pause = not a.no_pause and a.part is None
    want = (lambda n: a.part in (None, n))
    b = buildings() if any(want(n) for n in (1, 4, 5)) else None
    print("\nRooftop Solar Potential Mapping of Bengaluru - live demonstration")
    steps = [
        (1, "The data: buildings, heights, confidence", lambda: part_data(b)),
        (2, "The sun: 255 sun positions computed now", part_sun),
        (3, "The shadow model: geometry test", lambda: part_shadows(not a.no_plots)),
        (4, "One building, step by step", lambda: part_building(b, a.building)),
        (5, "Study-area totals recomputed", lambda: part_totals(b)),
        (6, "Clustering: Moran's I recomputed", part_moran),
        (7, "Data sources contacted live", part_sources),
    ]
    for n, title, fn in steps:
        if want(n):
            header(n, title, pause)
            fn()
    print("\nDone.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
