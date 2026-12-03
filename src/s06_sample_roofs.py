"""Step 06: draw the sample of roofs and build the QGIS file for marking rooftop objects.

Run:    python run_pipeline.py --steps s06      (always uses the full study area)
Saves:  qgis/rooftop_objects.gpkg
        outputs/tables/T6_sample_roofs.csv

The sample is random (fixed seed) and stratified by roof size. Roofs are numbered so that
person A marks 1-40, person B marks 41-80 and both mark the 10 overlap roofs (81-90),
which lets us report how well the two people agree.
"""
from __future__ import annotations

import sqlite3
import xml.etree.ElementTree as ET

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point

from src.common import CFG, CRS, ROOT, WGS84, get_logger, paths

log = get_logger("s06")
OUT = ROOT / "qgis" / "rooftop_objects.gpkg"

# layer name -> (fill red,green,blue,alpha, outline red,green,blue)
OBJECT_LAYERS = {
    "water_tanks": ("0,120,255,80", "0,90,200"),
    "stair_rooms": ("255,140,0,80", "220,110,0"),
    "solar_water_heaters": ("230,40,40,80", "190,0,0"),
    "existing_pv": ("160,60,220,80", "120,20,180"),
    "other_structures": ("128,128,128,80", "90,90,90"),
}


def draw_sample(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    rng = np.random.default_rng(CFG["project"]["seed"])
    cap = CFG["sampling"]["max_sample_area_m2"]
    pool = b[b["in_aoi"] & (b["footprint_m2"] <= cap)]
    log.info("pool: %d analysed buildings up to %d m2 (%d larger ones are left out of the sample)",
             len(pool), cap, int((b["in_aoi"] & (b["footprint_m2"] > cap)).sum()))
    parts = []
    for cls, n in CFG["sampling"]["roofs_per_class"].items():
        chosen = rng.choice(pool.index[pool["size_class"] == cls].values, size=n, replace=False)
        k = CFG["sampling"]["overlap_per_class"][cls]
        rest = chosen[k:]
        half = len(rest) // 2
        for ids, roof_set in ((chosen[:k], "AB"), (rest[:half], "A"), (rest[half:], "B")):
            parts.append(pool.loc[ids].assign(roof_set=roof_set))
    s = pd.concat(parts)
    numbered = []
    start = {"A": 1, "B": 41, "AB": 81}
    for roof_set, grp in s.groupby("roof_set"):
        grp = grp.loc[rng.permutation(grp.index.values)]  # mix sizes so long roofs are spread out
        numbered.append(grp.assign(roof_no=np.arange(start[roof_set], start[roof_set] + len(grp))))
    s = pd.concat(numbered).sort_values("roof_no")
    return gpd.GeoDataFrame(s, geometry="geometry", crs=CRS)


def campus_candidates(b: gpd.GeoDataFrame) -> gpd.GeoDataFrame:
    centre = gpd.GeoSeries([Point(*CFG["aoi"]["iiitb_point"])], crs=WGS84).to_crs(CRS).iloc[0]
    d = b.geometry.centroid.distance(centre)
    c = b[d <= CFG["sampling"]["campus_radius_m"]].assign(dist_m=d)
    c = c.sort_values("dist_m").assign(campus_no=lambda x: np.arange(1, len(x) + 1))
    return gpd.GeoDataFrame(c, geometry="geometry", crs=CRS)


def qml(fill_rgba: str, outline_rgb: str, width: float, label_field: str | None = None, label_rgb: str = "255,255,0") -> str:
    """A QGIS layer style: coloured outline, see-through fill, optional labels."""
    labeling = ""
    if label_field:
        labeling = f"""
  <labeling type="simple">
    <settings calloutType="simple">
      <text-style fontSize="11" fontFamily="Arial" fieldName="{label_field}" isExpression="0" textColor="{label_rgb},255" textOpacity="1" fontWeight="75" namedStyle="Bold" fontUnit="Point">
        <text-buffer bufferDraw="1" bufferSize="1.2" bufferColor="0,0,0,255" bufferSizeUnits="MM" bufferOpacity="1"/>
      </text-style>
      <placement placement="1" quadOffset="4" dist="0"/>
      <rendering scaleVisibility="0" displayAll="1" drawLabels="1" obstacle="0" limitNumLabels="0"/>
    </settings>
  </labeling>"""
    return f"""<!DOCTYPE qgis PUBLIC 'http://mrcc.com/qgis.dtd' 'SYSTEM'>
<qgis version="3.34.0" styleCategories="Symbology|Labeling" labelsEnabled="{1 if label_field else 0}">
  <renderer-v2 type="singleSymbol" symbollevels="0" enableorderby="0" forceraster="0">
    <symbols>
      <symbol type="fill" name="0" alpha="1" clip_to_extent="1" force_rhr="0">
        <layer class="SimpleFill" enabled="1" locked="0" pass="0">
          <Option type="Map">
            <Option name="color" value="{fill_rgba}" type="QString"/>
            <Option name="style" value="solid" type="QString"/>
            <Option name="outline_color" value="{outline_rgb},255" type="QString"/>
            <Option name="outline_style" value="solid" type="QString"/>
            <Option name="outline_width" value="{width}" type="QString"/>
            <Option name="outline_width_unit" value="MM" type="QString"/>
          </Option>
        </layer>
      </symbol>
    </symbols>
  </renderer-v2>{labeling}
</qgis>
"""


def embed_styles(path, styles: dict[str, str]) -> None:
    """Store a default style for each layer inside the GeoPackage so QGIS applies it on load."""
    con = sqlite3.connect(path)
    geom_cols = dict(con.execute("SELECT table_name, column_name FROM gpkg_geometry_columns"))
    con.execute("""CREATE TABLE IF NOT EXISTS layer_styles (
        id INTEGER PRIMARY KEY AUTOINCREMENT, f_table_catalog TEXT(256), f_table_schema TEXT(256),
        f_table_name TEXT(256), f_geometry_column TEXT(256), styleName TEXT(30), styleQML TEXT,
        styleSLD TEXT, useAsDefault BOOLEAN, description TEXT, owner TEXT(30), ui TEXT(30),
        update_time DATETIME DEFAULT CURRENT_TIMESTAMP)""")
    for layer, xml in styles.items():
        ET.fromstring(xml.split("\n", 1)[1])  # fails loudly if the style is not well-formed XML
        con.execute("INSERT INTO layer_styles (f_table_catalog, f_table_schema, f_table_name, f_geometry_column, styleName, styleQML, styleSLD, useAsDefault, description, owner, ui) VALUES ('', '', ?, ?, ?, ?, '', 1, '', '', '')",
                    (layer, geom_cols[layer], layer, xml))
    con.commit()
    con.close()


def main() -> int:
    b = gpd.read_file(ROOT / "data" / "interim" / "full" / "buildings_clean.gpkg")
    sample = draw_sample(b)
    campus = campus_candidates(b)

    roofs = sample[["roof_no", "bldg_id", "size_class", "footprint_m2", "roof_set", "geometry"]].copy()
    roofs["footprint_m2"] = roofs["footprint_m2"].round(1)
    roofs["done"] = "no"          # the person marking a roof sets this to yes, even if the roof has no objects
    roofs["imagery_ok"] = "yes"
    roofs["note"] = ""
    cand = campus[["campus_no", "bldg_id", "footprint_m2", "geometry"]].copy()
    cand["footprint_m2"] = cand["footprint_m2"].round(1)
    cand["chosen"] = "no"
    cand["note"] = ""

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.unlink(missing_ok=True)
    roofs.to_file(OUT, layer="roofs", driver="GPKG")
    cand.to_file(OUT, layer="campus_candidates", driver="GPKG", mode="a")
    empty = gpd.GeoDataFrame({"note": pd.Series([], dtype="object")}, geometry=gpd.GeoSeries([], crs=CRS))
    for name in OBJECT_LAYERS:
        empty.to_file(OUT, layer=name, driver="GPKG", mode="a", geometry_type="Polygon")

    styles = {"roofs": qml("255,255,0,0", "255,215,0", 0.6, "roof_no"),
              "campus_candidates": qml("0,200,80,0", "0,200,80", 0.6, "campus_no", "0,255,120")}
    styles.update({name: qml(fill, line, 0.4) for name, (fill, line) in OBJECT_LAYERS.items()})
    embed_styles(OUT, styles)

    table = roofs.drop(columns="geometry")
    table.to_csv(paths("full")["tables"] / "T6_sample_roofs.csv", index=False)
    print(table.groupby(["roof_set", "size_class"]).size().unstack(fill_value=0).to_string())
    log.info("saved %s: %d sample roofs, %d campus candidates, %d empty object layers",
             OUT.relative_to(ROOT), len(roofs), len(cand), len(OBJECT_LAYERS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
