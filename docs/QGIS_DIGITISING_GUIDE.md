# Marking rooftop objects in QGIS

Water tanks, stair rooms and similar objects block solar panels. Each of the four of us marks them on
10 sample roofs, plus 2 roofs that everyone marks. From these we measure what share of a roof the objects
take, and compare it with the share we assumed. It takes about 30–35 minutes per person once QGIS is set up.

**Before you start:** finish `QGIS_SETUP.md` (satellite basemap, `EPSG:32643`).

## 1. Who marks which roofs

| Person | Filter for step 3 | Roof numbers, if your file still shows sets A, B and AB |
| --- | --- | --- |
| P1 | `"roof_set" IN ('P1','ALL')` | `"roof_no" IN (1,2,4,5,15,19,22,24,26,38,82,84)` |
| P2 | `"roof_set" IN ('P2','ALL')` | `"roof_no" IN (3,6,7,8,16,21,27,28,36,39,82,84)` |
| P3 | `"roof_set" IN ('P3','ALL')` | `"roof_no" IN (9,11,12,14,20,23,29,31,37,40,82,84)` |
| P4 | `"roof_set" IN ('P4','ALL')` | `"roof_no" IN (10,13,17,18,25,30,32,35,44,49,82,84)` |

Each set has 2 small, 3 medium, 3 large and 2 very large roofs. Roofs 82 and 84 (`ALL`) are marked by
everyone, each in their own copy, so we can show how consistently people mark. Do not look at each other's
work until all four are done. The other 48 roofs (`spare`) are not needed.

## 2. Open the file

1. Download `qgis/rooftop_objects.gpkg` from the GitHub repo and rename your copy
   `rooftop_objects_<yourname>.gpkg`. Always work in your own copy.
2. Drag it into QGIS. Tick these 6 layers and click **Add**: `roofs`, `water_tanks`, `stair_rooms`,
   `solar_water_heaters`, `existing_pv`, `other_structures`.
3. Drag `roofs` to the top of the Layers panel. You should see yellow outlines with a number in the middle.
   If the shapes are filled with solid yellow (the roof is hidden) or have no numbers: right-click `roofs` → Properties → Symbology → Simple Fill →
   Fill style **No Brush**, and Labels → **Single Labels** → Value `roof_no`.
4. Two settings that save time:
   - **Settings → Options → Digitizing**: tick **Suppress attribute form pop-up after feature creation**.
   - **View → Toolbars → Shape Digitizing Toolbar**: gives a two-click rectangle and a circle tool.

## 3. Go to a roof

1. Select the `roofs` layer and press `F6` to open its attribute table.
2. At the bottom left choose **Advanced Filter (Expression)**, paste your filter from the table above and
   click **Apply**. You should see 12 rows.
3. Click the grey number box at the left of a row, then press `Ctrl+J` to zoom to that roof.
   Zoom out one step so you can see the whole roof.

## 3b. If the image looks blurry

The Esri image has about 0.3–0.6 m pixels, so at 1:384 it is enlarged and soft. That is good enough here:
we need the share of roof the objects take, not exact sizes. Stair rooms, groups of tanks and solar panels
are large and cast shadows, so they are easy to see. Missing one small tank changes a roof's share by only
1–2%, and roofs 82 and 84 show how much our four results differ.

- Mark at about **1:500–1:800**. Zooming in further only enlarges the pixels.
- If you cannot tell what is on a roof, open the same roof in Google Maps satellite view in your browser,
  using the links below. Look there, then draw roughly in QGIS.
- If you still cannot tell whether there are objects, set `imagery_ok` = `no`.

| Person | Roof | Size | Google Maps satellite view |
| --- | --- | --- | --- |
| P1 | 4 | S, 46 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.871605,77.638748&zoom=21&basemap=satellite) |
| P1 | 24 | S, 52 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.85535,77.66865&zoom=21&basemap=satellite) |
| P1 | 1 | M, 90 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.861683,77.676398&zoom=21&basemap=satellite) |
| P1 | 15 | M, 103 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.889965,77.657987&zoom=21&basemap=satellite) |
| P1 | 38 | M, 95 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.849093,77.680472&zoom=21&basemap=satellite) |
| P1 | 5 | L, 402 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.8504,77.679772&zoom=21&basemap=satellite) |
| P1 | 19 | L, 220 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.849781,77.635854&zoom=21&basemap=satellite) |
| P1 | 26 | L, 167 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.842279,77.678965&zoom=21&basemap=satellite) |
| P1 | 2 | XL, 587 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.855996,77.645507&zoom=21&basemap=satellite) |
| P1 | 22 | XL, 726 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.837312,77.661899&zoom=21&basemap=satellite) |
| P2 | 7 | S, 23 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.848337,77.661299&zoom=21&basemap=satellite) |
| P2 | 27 | S, 22 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.851341,77.650598&zoom=21&basemap=satellite) |
| P2 | 3 | M, 61 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.866167,77.655884&zoom=21&basemap=satellite) |
| P2 | 16 | M, 96 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.889404,77.681638&zoom=21&basemap=satellite) |
| P2 | 39 | M, 100 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.880521,77.641675&zoom=21&basemap=satellite) |
| P2 | 8 | L, 206 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.87145,77.667406&zoom=21&basemap=satellite) |
| P2 | 21 | L, 163 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.853306,77.675078&zoom=21&basemap=satellite) |
| P2 | 36 | L, 215 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.88803,77.656208&zoom=21&basemap=satellite) |
| P2 | 6 | XL, 694 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.848889,77.682206&zoom=21&basemap=satellite) |
| P2 | 28 | XL, 1716 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.837289,77.6602&zoom=21&basemap=satellite) |
| P3 | 12 | S, 44 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.855784,77.669829&zoom=21&basemap=satellite) |
| P3 | 31 | S, 38 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.837513,77.65149&zoom=21&basemap=satellite) |
| P3 | 11 | M, 123 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.874335,77.670231&zoom=21&basemap=satellite) |
| P3 | 20 | M, 98 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.875061,77.669244&zoom=21&basemap=satellite) |
| P3 | 40 | M, 103 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.870478,77.66691&zoom=21&basemap=satellite) |
| P3 | 14 | L, 236 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.875134,77.649998&zoom=21&basemap=satellite) |
| P3 | 23 | L, 192 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.850638,77.656451&zoom=21&basemap=satellite) |
| P3 | 37 | L, 354 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.869912,77.66698&zoom=21&basemap=satellite) |
| P3 | 9 | XL, 774 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.840741,77.659747&zoom=21&basemap=satellite) |
| P3 | 29 | XL, 790 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.857297,77.674837&zoom=21&basemap=satellite) |
| P4 | 18 | S, 42 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.836197,77.654181&zoom=21&basemap=satellite) |
| P4 | 32 | S, 44 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.866722,77.667701&zoom=21&basemap=satellite) |
| P4 | 13 | M, 92 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.876598,77.670804&zoom=21&basemap=satellite) |
| P4 | 35 | M, 72 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.881607,77.680769&zoom=21&basemap=satellite) |
| P4 | 44 | M, 72 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.877217,77.639205&zoom=21&basemap=satellite) |
| P4 | 17 | L, 209 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.854014,77.6568&zoom=21&basemap=satellite) |
| P4 | 25 | L, 186 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.83613,77.649008&zoom=21&basemap=satellite) |
| P4 | 49 | L, 219 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.853614,77.663133&zoom=21&basemap=satellite) |
| P4 | 10 | XL, 1392 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.873991,77.650966&zoom=21&basemap=satellite) |
| P4 | 30 | XL, 699 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.836878,77.650387&zoom=21&basemap=satellite) |
| everyone | 84 | M, 107 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.87931,77.677322&zoom=21&basemap=satellite) |
| everyone | 82 | L, 157 m² | [open](https://www.google.com/maps/@?api=1&map_action=map&center=12.868255,77.64853&zoom=21&basemap=satellite) |

## 4. What to draw

Draw one shape around **each** object on the roof, in the matching layer:

| Layer | What it is | How it looks |
| --- | --- | --- |
| `water_tanks` | Round or square storage tanks, often on a stand | Black, white or blue circles or boxes, 1–1.5 m across |
| `stair_rooms` | Staircase or lift room, any solid small room on the roof | Small box with its own roof (about 2.5 × 4 m), usually near an edge, casting a shadow |
| `solar_water_heaters` | Hot-water heater panels with a tank | Tilted white or blue panels with a small tank |
| `existing_pv` | Rooftop solar panels | Dark blue grid of panels; one shape per array |
| `other_structures` | Anything else that clearly blocks panels: sheds, dishes, large AC units | Use only if it clearly blocks space |

Do **not** draw the roof itself, parapet walls, shadows, trees or ground-level objects.

To draw:

1. Click the object layer in the Layers panel, then the **pencil** (Toggle Editing).
2. Use the **rectangle** tool (click two opposite corners) or the **circle** tool for round tanks. The normal
   **Add Polygon** tool (`Ctrl+.`, click the corners, right-click to finish) also works.
3. Within about half a metre is accurate enough; do not trace exactly.
4. Save often with the save-edits icon.

## 5. After each roof

In the `roofs` attribute table, click the pencil to edit, and set:

- `done` = `yes` **for every roof you looked at, even if it has no objects**. A clear roof is a valid result.
- `imagery_ok` = `no` if the roof is blurry, hidden by trees, or the image does not match the outline.
  Add a few words in `note`, draw nothing on it, and still set `done` = `yes`.

Aim for 1–2 minutes per roof. If a roof takes more than 3 minutes, mark the main objects and move on.

## 6. Send the result back

1. Turn editing off in every layer (pencil icon) and save when asked.
2. Check that all 12 of your roofs have `done` = `yes`.
3. Upload `rooftop_objects_<yourname>.gpkg` to the repo folder `qgis/returned/` on GitHub
   (**Add file → Upload files**), or send it to Preet to upload. Say when all four files are in.

## Quick checks

- [ ] All 12 of your roofs have `done` = `yes`
- [ ] Shapes are in the right layer (tank in `water_tanks`, not in `stair_rooms`)
- [ ] Clear roofs are `done` = `yes` with no shapes
- [ ] Unusable images are `imagery_ok` = `no`
