# Slide guide

Group 28: Chahak Agarwal (MT2025031), Piyush Singh (MT2025088), Poojan Pandya (MT2025089), Preet Chandrakar (MT2025094).

The deck has 15 slides for a 20-minute talk with a hard stop, followed by 5–10 minutes of questions. The target times below add up to about 17.5 minutes, which leaves room for the live demo on slide 12. Every slide has its script and target time in the speaker notes. Any member may be asked to present any slide, so everyone should read the whole guide and the questions at the end. Numbers come from `outputs/tables/`; details are in `docs/METHODS.md`. The slide images are in `outputs/slides/`.

| # | Time (ends at) | Slide | Figure | Points to say |
| --- | --- | --- | --- | --- |
| 1 | 0:30 (0:30) | Title | `outputs/slides/title_portrait.png` | Rooftop Solar Potential Mapping of Bengaluru Using Open GIS Data. Group 28, the four names, DAS 703 GIS, IIIT Bangalore. |
| 2 | 1:05 (1:35) | Background and literature | table of six studies | LiDAR (NREL [6]), deep learning on labelled imagery [1, 2], zone- or city-level Indian studies [3, 4]. Free building outlines and heights now exist for India [7, 8], which allows a per-building estimate from open data. |
| 3 | 1:00 (2:35) | Problem and objectives | none | Problem: PM Surya Ghar pays up to ₹78,000, but there is no free, building-level estimate for Bengaluru that accounts for shade. Six objectives; research questions RQ1 accuracy, RQ2 roof area lost, RQ3 clustering. |
| 4 | 1:05 (3:40) | Study area and data | `M1_study_area.png` | 36 km² around IIIT-B and Electronic City, later the whole city. 33,927 buildings analysed, plus 6,320 in a 300 m buffer that only cast shade. Six datasets: Open Buildings v3 and 2.5D, NASA POWER, Global Solar Atlas, BBMP wards, Google Solar API (only for the accuracy check). |
| 5 | 1:05 (4:45) | Method | `F0_workflow.png` | Six steps for every building, then five analyses: hotspots, accuracy, sensitivity, the whole city, cost and payback. One script per step (s01–s14); every setting is in `config.yaml`. |
| 6 | 1:05 (5:50) | Heights and sunlight | `F3_monthly_sunlight.png` | Heights: 79% from the 2.5D layer, the rest from a fallback, so no building loses its shadow. 255 sun positions (the 21st of each month, every 30 minutes), weighted by NASA sunlight. 1,950 kWh/m² per year. |
| 7 | 1:05 (6:55) | Shadows | `F5_shadow_check.png` | 1 m height model, shadows swept for each sun position. Only 3.2% of roof area loses more than 10% of its sunlight. Trees are not included. |
| 8 | 1:00 (7:55) | Usable roof area | `M3_campus_roofs.png` | Losses in order: 0.5 m edge strip, cells losing over 10% of sunlight, strips too narrow for a 2 m × 1 m panel. On campus 90% of roof area is usable. Rooftop objects are not removed (slide 14). |
| 9 | 1:10 (9:05) | Energy per building | `M2_building_energy.png` | 480 MWp, 871,369 panels, 768 GWh a year. 33,602 of 33,927 roofs are viable; median system 7.8 kWp. Technical potential before rooftop objects and trees. |
| 10 | 1:10 (10:15) | Roof area lost (RQ2) | `F7_area_losses.png` | 84% of roof area is usable. The edge strip is the biggest loss, 29% on small houses. Shade costs 2.3%. Roofs over 500 m² are 5% of buildings but give 37% of the electricity. |
| 11 | 1:20 (11:35) | Hotspots (RQ3) | `M4_hotspots.png` | Moran's I = 0.48 (p = 0.001), robust to other neighbours, hexagon sizes and 250 m squares. Gi* at FDR 5%: 11 hot spots (5.2% of energy on 3.4% of land) and 26 cold spots (mostly open land). |
| 12 | 2:00 (13:35) | The whole city, with live demo | `M5_city_potential.png` and `webmap_city_crop.png` | 922,268 buildings in 243 wards: 11.0 GWp, 17,454 GWh a year. Shade applied as shares measured in the study area. 20 hot-spot wards in the west-centre. Demo steps below. |
| 13 | 1:15 (14:50) | Cost and payback | `F12_payback.png` | 3 kWp home: ₹1.5 lakh, ₹72,000 after the subsidy, saves about ₹28,000 a year, pays back in 2.5 years (5.3 without the subsidy). ₹50,000 per kWp, ₹5.90 per unit (BESCOM 2024). Subsidy only for buildings under 500 m². |
| 14 | 1:30 (16:20) | Accuracy and sensitivity (RQ1) | `F10_google_comparison.png` and `F11_sensitivity.png` | 128 buildings requested from Google, 78 matched; on the 73 random ones footprint r = 0.83, usable area r = 0.81, bias +14%. Small houses agree poorly because Google joins attached houses. Yield per kWp: 1,664 (Google, DC) against our 1,602 (AC). Panel spacing (+25% / −17%) and the confidence limit matter most; assumed rooftop objects could cut the total by 16–42%. |
| 15 | 1:15 (17:35) | Discussion and future work | none | Limitations: no rooftop objects or trees, flat roofs, city shade as shares; 11 GWp is a maximum, against 3.2 GW from a 2018 aerial survey [16]. Tried and dropped: hand-marking 90 roofs (imagery too blurry) and Google Solar data layers (only satellite-based quality here, too smooth for tanks). Future work: U-Net on sharper imagery [2, 3], tree heights, city-wide shadow model, export tariffs and household demand. |

References are numbered as in `docs/METHODS.md`, section 16.

## Live demo (slide 12, about 45 seconds)

1. Before the talk, open `outputs/web/index.html` in a browser and leave it in the background. The buildings and wards load from the file and work offline; the basemap needs Wi-Fi or a phone hotspot.
2. On slide 12, switch to the browser (Alt+Tab).
3. Click one building and read out its kWh per year, kWp and payback.
4. Click "Show the whole city", then click one ward and read out its potential and Gi* class.
5. Switch back to the slides.

If anything fails, carry on with the screenshot on the slide.

## Likely questions

**Why is confidence 0.762?** It is Google's published limit for 80% precision in this part of India. Lower limits add more buildings, but more of them are false (sensitivity: 0.70 gives +15%).

**Why are water tanks and stair rooms not removed?** We tried marking them by hand on 90 sample roofs, but the free imagery was too blurry. We also tested the Google Solar API data layers, but Bengaluru is only covered at its satellite-based quality, and the surface model was too smooth to show tanks. So we report the technical potential and show a labelled what-if: typical objects would cut it by 16–42%.

**Why do small houses agree poorly with Google?** Open Buildings often splits a row of attached houses where Google sees one building. The satellite images behind the two datasets are also not aligned. On large buildings the two agree well.

**Why is diffuse light never blocked?** Diffuse light comes from the whole sky; a neighbour blocks only a small part of it. Ignoring that loss is a common simplification, and it makes our shade loss a slight underestimate.

**What is the difference between LISA and Gi*?** LISA finds places that are similar to their neighbours (High-High, Low-Low) and outliers. Gi* finds where high or low values are concentrated. Both agree here.

**Why use FDR?** We test 334 hexagons at once. At 5% each, about 17 would look significant by chance. The false discovery rate correction keeps the share of false findings at 5%.

**Why hexagons and not wards?** 62% of the area is outside BBMP wards, and five wards are too few for a Moran's I. Hexagons have equal size and equal neighbours. The result also holds at another hexagon size and on 250 m squares.

**Why 10 m² per kWp?** It is the MNRE rule of thumb and includes spacing between panel rows. Google packs panels edge to edge, which gives more kWp for the same roof. The sensitivity test shows 8 or 12 m² changes the total by +25% or −17%.

**Why the 21st of each month?** It covers the solstices and equinoxes and spreads the year evenly. Each position is weighted by real sunlight for its month and hour.

**How do you know the shadows are right?** A built-in geometry test checks shadow length in three directions. Shadows were also inspected on three known blocks, and automated tests repeat the checks.

**Is 768 GWh realistic?** It is a technical maximum: every viable roof covered, before rooftop objects, trees, roof strength and cost. The useful outputs are the per-building values and where the best roofs cluster.

**How can you claim results for the whole city without the shadow model?** We kept every rule except the shadow sweep, and applied shade as the share it removes in our study area, by building size and roof cover. Without shade the city code gives exactly the detailed model's area on our 33,927 buildings, and with the shares it agrees per building with r = 0.998. Only 0.8% of city buildings are in areas more built-up than any part of our study area.

**Why is your city total so much higher than the 2018 survey's 3.2 GW?** Ours is the technical maximum: every viable roof covered, before water tanks, stair rooms, trees and structural limits. The survey mapped obstacles and trees. Even with our high-objects what-if (6.0 GWp) we are about twice the survey, which shows how much those limits matter.

**Why ₹50,000 per kWp and ₹5.90 per unit?** ₹50,000 is close to MNRE's benchmark for a 3 kW system (about ₹1.45 lakh) with GST; quotes vary, so ₹40,000–70,000 is shown as a range. ₹5.90 is BESCOM's domestic rate above 100 units after the 2024-25 cut; ₹4.75 and ₹7.00 are the range.

**Is a 2.5-year payback realistic?** It is a simple payback: no interest or upkeep, and every unit valued at the domestic rate. A household that exports most of its power, or already gets free electricity under Gruha Jyothi, saves less. The range across costs and tariffs is 1.2–5.8 years with the subsidy.

**Why did only 78 of 128 Google answers match?** Google returns the building nearest to the point we send. In 25 cases it had joined attached houses into one larger building, in 13 it chose a smaller nearby structure, and in 12 the outlines were shifted because the two datasets use different images. We count only answers whose centre lies inside our outline, so the rule cannot favour answers that agree with us.
