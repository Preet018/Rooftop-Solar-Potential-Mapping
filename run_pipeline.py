"""Run the pipeline steps in order.

Examples:
    python run_pipeline.py --list
    python run_pipeline.py --tier tierA --steps s00
    python run_pipeline.py --tier full --from s03 --to s05

--tier tierA runs on the 3 km x 3 km test area, --tier full on the whole 6 km x 6 km area.
Steps whose code is not written yet are skipped with a message.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.util
import os
import sys
import time

STEPS = [
    ("s00_check_sources", "Check that every data source is reachable"),
    ("s01_buildings", "Download, clean and filter building outlines"),
    ("s02_heights", "Add building heights from the 2.5D layer"),
    ("s03_solar_resource", "Sun positions and sunlight weights"),
    ("s04_dsm", "Build the 1 m height model"),
    ("s05_shadows", "Cast shadows and compute yearly shade loss"),
    ("s06_sample_roofs", "Draw the sample of roofs for QGIS"),
    ("s07_usable_area", "Usable roof area after each loss"),
    ("s08_energy", "kWp, panels and kWh per year"),
    ("s09_spatial_stats", "Hexagon grid, Moran's I, LISA and Gi*"),
    ("s10_google_solar", "Compare with the Google Solar API"),
    ("s11_sensitivity", "Sensitivity of results to the main assumptions"),
    ("s12_figures", "Maps, charts and web map"),
    ("s13_citywide", "City-wide scale-up to every BBMP ward"),
    ("s14_economics", "Cost, subsidy and payback"),
]


def pick(token: str) -> int:
    """Index of the step whose name starts with token, e.g. 's03' or 's03_solar_resource'."""
    hits = [i for i, (name, _) in enumerate(STEPS) if name.startswith(token)]
    if len(hits) != 1:
        sys.exit(f"'{token}' does not match exactly one step; run with --list to see them")
    return hits[0]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tier", choices=["full", "tierA"], default="full", help="study area to run on (default: full)")
    ap.add_argument("--steps", nargs="+", metavar="STEP", help="run only these steps, e.g. s01 s02")
    ap.add_argument("--from", dest="first", metavar="STEP", help="first step of a range")
    ap.add_argument("--to", dest="last", metavar="STEP", help="last step of a range")
    ap.add_argument("--list", action="store_true", help="list the steps and exit")
    args = ap.parse_args()

    if args.list:
        for name, what in STEPS:
            written = importlib.util.find_spec(f"src.{name}") is not None
            print(f"{name:20s} {'ready      ' if written else 'not written'}  {what}")
        return 0

    os.environ["TIER"] = args.tier
    if args.steps:
        chosen = sorted(pick(t) for t in args.steps)
    else:
        chosen = list(range(pick(args.first) if args.first else 0, (pick(args.last) if args.last else len(STEPS) - 1) + 1))

    print(f"Study area: {args.tier}")
    for i in chosen:
        name, what = STEPS[i]
        if importlib.util.find_spec(f"src.{name}") is None:
            print(f"-- {name}: not written yet, skipped")
            continue
        print(f"-- {name}: {what}")
        t0 = time.time()
        code = importlib.import_module(f"src.{name}").main()
        print(f"-- {name}: finished in {time.time() - t0:.1f} s")
        if code:
            print(f"-- {name} reported a failure, stopping")
            return int(code)
    return 0


if __name__ == "__main__":
    sys.exit(main())
