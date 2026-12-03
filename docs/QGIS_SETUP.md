# QGIS setup (do this before 20:15)

You will mark rooftop objects on about 90 sample roofs and measure campus roofs in QGIS.
Setup takes about 10 minutes. The sample file arrives from the pipeline later tonight.

## 1. Install

1. Download QGIS (the long-term release, "LTR") from <https://qgis.org/download/> and install it.
2. Open QGIS. Check that **Project → New** works.

## 2. Add a satellite basemap

1. In the left **Browser** panel, right-click **XYZ Tiles → New Connection…**
2. Name: `Esri World Imagery`
3. URL: `https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}`
4. Max. Zoom Level: `19`. Click **OK**.
5. Double-click **Esri World Imagery** in the Browser panel. The satellite image appears.

## 3. Set the project to metres

1. Click the coordinate system button at the bottom right of the QGIS window (it shows something like `EPSG:3857`).
2. Search for `32643`, choose **WGS 84 / UTM zone 43N**, and click **OK**.
3. Use this project setting every time. All areas and lengths are then in metres.

## 4. Jump to IIIT-B

1. In the **Coordinate** box at the bottom (it shows two numbers), click, select everything (`Ctrl+A`), type `789063,1421456` and press Enter. The map re-centres on IIIT-B. The numbers are in metres, easting first.
2. Click the **Scale** box next to it, type `1:1000` and press Enter. You should now see buildings. IIIT-B is the group of large buildings near the centre of the screen; the point is approximate, so look around a little.

## 5. Practise the tools

1. Press `Ctrl+Shift+M` (or **View → Measure → Measure Line**) and measure the long side of a building near IIIT-B. Choose **Cartesian** under Ellipsoidal/Cartesian, and **metres** as the unit.
2. Do the same with **Measure Area**.
3. Zoom to about `1:300`. If the roof is blurry or hidden by a tree, note it; you will mark such roofs as "imagery not usable" later.

## 6. Check before the next step

- [ ] QGIS opens and shows the satellite image
- [ ] The project coordinate system says `EPSG:32643`
- [ ] You can measure a length and an area in metres

The next guide, with the sample roofs and exactly what to draw, comes when the sample file is ready.
