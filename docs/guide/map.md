# The map

![Map](../img/map.png)

A moving map built for tablets (one canvas, no animations: smooth on old devices). The **Layers** button opens the
panel: layers, light / dark theme, background (OpenStreetMap, CARTO) and the **Legend**.

## Layers

| Layer | From zoom | Notes |
|---|---|---|
| Airports | always (big ones first) | coloured by tower, filled by runway surface (see below) |
| VOR / DME | 6 | |
| NDB | 7 | |
| VFR points | 8 | near your route first, all of them from zoom 11 |
| Waypoints | 10 | IFR intersections |
| ATC sectors | 5 | with their frequency when you tap an empty spot |
| Class A–G | 7 | controlled airspace |
| Restricted / danger | 7 | P, R, D and other special-use areas |
| 10 nm rings | 9 | around the flight's airports (and others from zoom 9) |
| Flight plan | | the active route |
| Airport layout | 13 | runways, taxiways, stands, guidance lines, holding points (made by amdbgen) |
| Tour | | the legs of the active tour |

Tap an object for its details; tap an empty spot for the airspaces there; **hold** a point for its radial and
distance from the nearest VORs.

## Symbols and colours

Kneedeck uses the conventions of real aeronautical charts (ICAO Annex 4, FAA sectionals), the same Little Navmap
follows, so what you learn on paper charts works here.

| Symbol | Meaning |
|---|---|
| blue circle | airport **with a tower** (it has a TWR frequency) |
| magenta circle | airport **without a tower** (AFIS / radio / nothing) |
| filled / hollow circle | hard runway / soft runway (grass, gravel…) |
| blue hexagon | VOR |
| hexagon in a square | VOR-DME |
| square | DME |
| hexagon with three tabs | VORTAC (dashed: TACAN) |
| dotted circle, maroon | NDB |
| open triangle | IFR waypoint |
| filled magenta triangle | VFR reporting point |
| magenta line | the active flight plan (the "magenta line" of glass cockpits) |
| blue solid | class B airspace |
| magenta solid | class C airspace |
| blue dashed | class D airspace |
| wide faded magenta | class E airspace |
| red | prohibited / restricted / danger area; orange dashed: other special-use areas |
| cyan dashed | ATC sector (FIR / centre) |
| green / cyan / white lines | tour legs flown / next leg / still to fly |

The same legend is in the map's layer panel (*Legend*).

## VFR reporting points

They are many and would cover the map. From zoom 8 Kneedeck shows only those **within about 10 nm of the active
route** or **15 nm of its airports** (departure, arrival, alternates); from zoom 11 all of them, with their names.
Without an active plan they appear from zoom 11.

## Vertical profile

**⛰ Profile** (bottom right, with an active plan) opens the vertical profile of the plan in a drawer at the bottom of
the map: the same drawing as on the Flight page. Tap the profile and the point is marked on the route; tap the magenta
line and the profile shows that point (the drawer opens if it is closed). The drawer stays open the next time. With the
Live module the aircraft is on the profile too, with its height above the ground and the terrain ahead.

## Live aircraft

With the **Live** module on and the simulator connected (directly or through the agent), your aircraft is drawn with
its trail; the top bar shows ground speed, altitude and heading. *Follow aircraft* keeps it in view and moves the map
only when it leaves the middle of the screen.

## View on the map

The ◈ button on a plan, a tour leg or a logbook flight shows it on the map over everything else: the planned route
and the tracks flown (Little Navmap's and Kneedeck's, each with its own switch). The cross at the top closes it.
