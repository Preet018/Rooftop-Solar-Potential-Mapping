# Marking rooftop objects in QGIS

Water tanks, stair rooms and similar objects block solar panels. We cannot detect them automatically
tonight, so we mark them by hand on 90 sample roofs. From these we measure what share of a roof they
take, and apply that share to every building. Please read this once before you start.

**Before you start:** finish `QGIS_SETUP.md` (satellite basemap, `EPSG:32643`).

## 1. Who marks which roofs

| Person | Roofs to mark | How many |
| --- | --- | --- |
| A | `roof_set` = A and AB (roof numbers 1–40 and 81–90) | 50 |
| B | `roof_set` = B and AB (roof numbers 41–80 and 81–90) | 50 |

The 10 AB roofs are marked by both people, each in their own copy of the file. We compare the two
results to report how well people agree. Do not look at each other's work until you are both done.
If one person does everything, mark all 90.

## 2. Open the file

1. Copy `rooftop_objects.gpkg` to your laptop and rename the copy `rooftop_objects_<yourname>.gpkg`.
   Always work in your own copy.
2. Drag it into QGIS (or Layer → Add Layer → Add Vector Layer). A list of layers appears.
3. Tick these 7 layers and click **Add**: `roofs`, `campus_candidates`, `water_tanks`, `stair_rooms`,
   `solar_water_heaters`, `existing_pv`, `other_structures`. Do not add `layer_styles`.
4. You should now see yellow roof outlines with a number in the middle. If shapes are filled with a solid
   colour or there are no numbers: right-click the layer → Properties → Symbology → Simple Fill → Fill style
   **No Brush**, and Labels → **Single Labels** → Value `roof_no`.
5. Drag `roofs` and `campus_candidates` to the top of the Layers panel so the object layers are not hidden under them.

## 3. Go to a roof

1. Select the `roofs` layer and press `F6` to open its attribute table.
2. Show only your roofs: at the bottom left choose **Show All Features → Advanced Filter (Expression)** and type
   `"roof_set" IN ('A','AB')` (person B: `'B','AB'`). Click **Apply**.
3. Click the grey number box at the left of a row to select the roof, then press `Ctrl+J` to zoom to it.
   Zoom out one step so you can see the whole roof.

## 4. What to draw

Draw one polygon around **each** object on the roof, in the matching layer:

| Layer | What it is | How it looks |
| --- | --- | --- |
| `water_tanks` | Round or square storage tanks, often on a stand | Black, white or blue cylinders or boxes |
| `stair_rooms` | Staircase or lift room, any solid small room on the roof | Small box with its own roof, usually near an edge |
| `solar_water_heaters` | Hot-water heater panels with a tank | Tilted white or blue panels with a small tank |
| `existing_pv` | Rooftop solar panels | Blue or dark grid of panels; one polygon per array |
| `other_structures` | Anything else that blocks panels: sheds, dishes, large AC units, machinery | Use only if it clearly blocks space |

Do **not** draw: the roof itself (already there), parapet walls, shadows, trees, or ground-level objects.

To draw:

1. In the Layers panel click the object layer, then click the **pencil** (Toggle Editing).
2. Click **Add Polygon Feature** (or `Ctrl+.`). Click the corners of the object, then **right-click** to finish.
3. A small form opens. In `existing_pv`, write the number of panels in `note` if you can count them; otherwise
   just click **OK**.
4. Repeat for each object. Switch to another object layer when you need it.
5. Save often: **Layer → Save Layer Edits** (or the save-edits icon) for each layer you changed.

## 5. After each roof

Open the `roofs` attribute table, click the pencil to edit, and set:

- `done` = `yes` **for every roof you looked at, even if it has no objects at all**. A clear roof is a valid
  result. We cannot tell it from a roof you have not looked at yet unless you set this.
- `imagery_ok` = `no` if the roof is blurry, hidden by trees, or the image does not match the outline.
  Add a few words in `note`. Do not draw objects on such a roof; still set `done` = `yes`.

Aim for about 1 minute per roof. If a roof is taking more than 3 minutes, mark the main objects and move on.

## 6. Campus roofs (one person who knows the campus)

1. Look at the `campus_candidates` layer: 93 buildings near the IIIT-B point, numbered. Some are not IIIT-B.
2. Choose **6–10 IIIT-B buildings**: a mix of academic blocks and hostels. Prefer buildings that already have
   solar panels.
3. In its attribute table, set `chosen` = `yes` for each.
4. On those roofs, draw all objects as above. In `existing_pv`, draw each panel array separately and put the
   panel count in `note` if you can count it.

## 7. Send the result back

1. Turn editing off in every layer (pencil icon) and save when asked.
2. Check that no row in `roofs` has `done` = `no` among your roofs. Use the filter from step 3.
3. Attach `rooftop_objects_<yourname>.gpkg` to the chat. If it is too large to attach, tell me.

## Quick checks

- [ ] Only your roofs are marked, and `done` = `yes` on all of them
- [ ] Polygons are in the right layer (tank in `water_tanks`, not in `stair_rooms`)
- [ ] Clear roofs are `done` = `yes` with no polygons
- [ ] Unusable images are `imagery_ok` = `no`
