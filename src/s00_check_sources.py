"""Phase 0 check: every data source is reachable and returns what the pipeline expects.

Run:   python -m src.s00_check_sources
Saves: outputs/tables/T0_source_check.csv

The exit code is 1 if any source FAILS. The Google Solar API shows WAITING until
an API key is set; that is not a failure. To use a key outside the cloud
session, put it in the SOLAR_API_KEY environment variable.
"""
from __future__ import annotations

import csv
import io
import os
import sys
import time
import zlib

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import requests
from pyproj import Transformer
from rasterio.windows import from_bounds
from shapely.geometry import Point

from src import sources
from src.common import CFG, CRS, WGS84, aoi_buffered_bounds_utm, get_logger, paths

log = get_logger("s00")
LON, LAT = CFG["aoi"]["iiitb_point"]
TIMEOUT = 60


def check_environment():
    import esda, h3, libpysal, numba, pvlib, rasterio as rio, shapely
    versions = {
        "geopandas": gpd.__version__, "shapely": shapely.__version__, "rasterio": rio.__version__,
        "numba": numba.__version__, "pvlib": pvlib.__version__, "libpysal": libpysal.__version__,
        "esda": esda.__version__, "h3": h3.__version__,
    }
    detail = f"Python {sys.version.split()[0]}; {os.cpu_count()} CPU cores; " + ", ".join(f"{k} {v}" for k, v in versions.items())
    return "OK", detail


def check_footprints():
    r = requests.get(CFG["data"]["open_buildings_url"], headers={"Range": "bytes=0-65535"}, stream=True, timeout=TIMEOUT)
    try:
        if r.status_code not in (200, 206):
            return "FAIL", f"HTTP {r.status_code}"
        total = r.headers.get("Content-Range", "").split("/")[-1] or r.headers.get("Content-Length", "")
        raw = r.raw.read(65536, decode_content=False)  # read only the first 64 KB, never the whole file
    finally:
        r.close()
    if raw[:2] == b"\x1f\x8b":
        raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw)
    first = raw.decode("utf-8", "replace").split("\n")[0]
    row = next(csv.reader([first]))
    if len(row) != 6 or not row[4].startswith("POLYGON"):
        return "FAIL", f"unexpected row format: {first[:80]}"
    size = f"{int(total) / 1e6:.0f} MB" if total.isdigit() else "size unknown"
    return "OK", f"file {size}; 6 columns (lat, lon, area, confidence, outline, plus code); first row confidence {row[3]}"


def check_thresholds():
    r = requests.get(CFG["data"]["thresholds_url"], timeout=TIMEOUT)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    t80 = float(df.loc[df["s2_token"] == "3bb", "confidence_threshold_80%_precision"].iloc[0])
    used = CFG["buildings"]["confidence_min"]
    if abs(t80 - used) > 1e-9:
        return "WARN", f"Google gives {t80} for 80% precision in this region but config.yaml uses {used}"
    return "OK", f"region 3bb: confidence >= {t80} gives 80% precision (matches config.yaml)"


def check_heights():
    x, y = Transformer.from_crs(WGS84, CRS, always_xy=True).transform(LON, LAT)
    tiles = sources.height_tiles((x, y, x + 1, y + 1))
    if not tiles:
        return "FAIL", "no height tile covers IIIT-B"
    tile = tiles[0]
    with rasterio.open("/vsicurl/" + tile["url"]) as src:
        win = from_bounds(x - 100, y - 100, x + 100, y + 100, src.transform)
        height, presence = src.read(2, window=win), src.read(3, window=win)
    roofs = (presence >= CFG["heights"]["presence_min"]) & (height != -99)
    if not roofs.any():
        return "FAIL", "no building pixels in a 200 m window around IIIT-B"
    n_tiles = len(sources.height_tiles(aoi_buffered_bounds_utm("full")))
    return "OK", (f"window read works; roof heights {height[roofs].min():.1f}-{height[roofs].max():.1f} m, "
                  f"median {np.median(height[roofs]):.1f} m; the full area plus buffer needs {n_tiles} tile(s)")


def check_gsa():
    r = requests.get(CFG["data"]["gsa_api"], params={"loc": f"{LAT},{LON}"}, timeout=TIMEOUT)
    r.raise_for_status()
    d = r.json()["annual"]["data"]
    pv, ghi, dif = d["PVOUT_csi"], d["GHI"], d["DIF"]
    status = "OK" if 1300 < pv < 1900 else "WARN"
    return status, f"PV output {pv:.0f} kWh/kWp/yr ({pv / 365:.2f}/day); GHI {ghi:.0f} and diffuse {dif:.0f} kWh/m2/yr ({dif / ghi:.0%} diffuse)"


def check_nasa():
    params = {
        "parameters": "ALLSKY_SFC_SW_DWN,ALLSKY_SFC_SW_DNI,ALLSKY_SFC_SW_DIFF", "community": "RE",
        "longitude": LON, "latitude": LAT, "start": "20240301", "end": "20240303",
        "format": "JSON", "time-standard": "LST",
    }
    r = requests.get(CFG["data"]["nasa_power_hourly"], params=params, timeout=120)
    r.raise_for_status()
    par = r.json()["properties"]["parameter"]
    dni = np.array(list(par["ALLSKY_SFC_SW_DNI"].values()), dtype=float)
    ghi = np.array(list(par["ALLSKY_SFC_SW_DWN"].values()), dtype=float)
    fills = int((dni == -999).sum())
    status = "OK" if len(dni) == 72 and fills == 0 and dni.max() > 300 else "WARN"
    return status, f"{len(dni)} hourly values for 3 days (expected 72); peak direct {dni.max():.0f} and total {ghi.max():.0f} W/m2; missing values: {fills}"


def check_wards():
    path = sources.download(CFG["data"]["wards_url"], sources.RAW / "BBMP.geojson")
    wards = gpd.read_file(path)
    inside = bool(wards.contains(Point(LON, LAT)).any())
    status = "OK" if len(wards) == 243 else "WARN"
    return status, f"{len(wards)} wards (expected 243); IIIT-B inside a ward: {inside} (expected False, it is outside BBMP)"


def check_solar_api():
    key = os.environ.get("SOLAR_API_KEY", "PLACEHOLDER")  # in the cloud session the proxy swaps in the saved key
    params = {"location.latitude": LAT, "location.longitude": LON, "requiredQuality": "BASE", "experiments": "EXPANDED_COVERAGE"}
    r = requests.get(CFG["data"]["solar_api_url"], params=params, headers={"X-Goog-Api-Key": key}, timeout=TIMEOUT)
    try:
        msg = r.json().get("error", {}).get("message", "")[:90]
    except ValueError:
        msg = r.text[:90]
    if r.status_code == 200:
        j = r.json()
        return "OK", f"key works; building found, imagery quality {j.get('imageryQuality')}, date {j.get('imageryDate')}"
    if r.status_code == 404:
        return "OK", "key works; no building near this point (counted as 'no coverage')"
    if r.status_code in (401, 403) or (r.status_code == 400 and "API key" in msg):
        return "WAITING", f"no working key yet (HTTP {r.status_code}: {msg})"
    return "FAIL", f"HTTP {r.status_code}: {msg}"


CHECKS = [
    ("Python environment", check_environment),
    ("Open Buildings v3 outlines", check_footprints),
    ("Open Buildings confidence limits", check_thresholds),
    ("Open Buildings 2.5D heights", check_heights),
    ("Global Solar Atlas", check_gsa),
    ("NASA POWER hourly sunlight", check_nasa),
    ("BBMP ward boundaries", check_wards),
    ("Google Solar API", check_solar_api),
]


def main() -> int:
    rows = []
    for name, fn in CHECKS:
        t0 = time.time()
        try:
            status, detail = fn()
        except Exception as e:  # a failing source must not stop the other checks
            status, detail = "FAIL", f"{type(e).__name__}: {str(e)[:150]}"
        rows.append({"source": name, "status": status, "seconds": round(time.time() - t0, 1), "detail": detail})
        log.info("%-8s %-33s %s", status, name, detail)
    df = pd.DataFrame(rows)
    out = paths("full")["tables"] / "T0_source_check.csv"
    df.to_csv(out, index=False)
    log.info("saved %s", out.relative_to(sources.ROOT))
    return 1 if (df["status"] == "FAIL").any() else 0


if __name__ == "__main__":
    sys.exit(main())
