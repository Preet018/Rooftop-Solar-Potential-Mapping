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
   If the shapes are filled or have no numbers: right-click `roofs` → Properties → Symbology → Simple Fill →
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
