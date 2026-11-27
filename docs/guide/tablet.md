# The tablet, page by page

The rail on the left has one entry per page. Pages of modules that are off are not shown. The top bar shows the
active flight (tap it to choose another plan), the flight timer, UTC time and, with the Live module, ground speed,
altitude and heading. The round button at the top right opens the configuration (and *Change server* in the app).

## Flight

![Flight](../img/flight.png)

The flight of the day: departure → arrival, distance, cruise altitude, rules, alternates, and the **aircraft profile**
in use (automatic from the aircraft name, or chosen here). Below: a card per airport (frequencies, runways,
elevation, a **TWR** / **uncontrolled** tag), the route with courses and distances, the ATC sectors along the route
and the airport charts.

![Vertical profile](../img/profile.png)

The **vertical profile** under the title: the terrain along the route, the planned altitude (magenta) with the top of
climb and top of descent (**TOC**, **TOD**, from the aircraft profile's climb and descent), the waypoints, the highest
terrain of each leg and the airspaces crossed (classes A–D and prohibited / restricted / danger areas, from a data
source with airspaces such as Little Navmap, in the map's colours). Where the planned altitude is less than the
*terrain margin* (General settings, 1000 ft by default) above the terrain, the line is red; the first part of the climb
and the last part of the descent, below the margin, are not checked. The dashed amber steps are the **safe level** of
each leg: the highest terrain within a corridor on each side of the track (General settings, 5 NM by default) plus the
terrain margin, rounded up to 100 ft; the plan table shows it in the **Safe** column, red when the planned altitude is
lower. Tap the profile for distance, terrain, planned altitude, clearance, safe level and the airspaces at that point.
With the Live module the aircraft is drawn on the profile at its altitude, with the altitude flown since the start;
a line above the values gives its height above the ground, the highest terrain in the next 10 NM and the leg's safe
level. More than 5 NM from the route it is shown as *off route*. The terrain comes from
the GLOBE files (Little Navmap's folder is found by itself, or *Download* in the configuration) or, when there are none,
from the Open-Meteo service, once per route.

## Airports

![Airport](../img/airport.png)

Departure, arrival, alternates, or any other airport: frequencies, runways (length, width, surface, ILS) and, with a
downloaded METAR, head and cross wind for each runway end with the best one marked; approaches by runway; charts.
*Airport on the map* opens the airport layout on the map (taxiways, stands, holding points) when amdbgen made it.

## Charts

The charts of the flight's airports, by kind (airport chart, approach, SID, STAR, other) and by runway. Charts are
PDF files from your folders or made by amdbgen; *Generate charts* asks the simulator PC to make the missing ones.
In the Android app charts open in a PDF viewer with pinch zoom that works on old tablets.

## Search

Airports, VOR, NDB and waypoints by code or name; an airport opens like on the Airports page.

## Map

![Map](../img/map.png)

See [The map](map.md): layers, symbols and colours, the legend, VFR points, the live aircraft.

## Tools

| Tool | What it does |
|---|---|
| Runway wind | Head / cross wind for every runway of an airport |
| Radial / DME | Radial and distance from the nearest VORs (also: hold a point on the map) |
| Wind triangle | Heading, ground speed and time per leg |
| Timers | Since take-off, countdown, laps |
| Whiteboard | Write with a finger |
| Descent | Top of descent and vertical speed |
| Converter | hPa/inHg, kg/lb, L/gal, m/ft… |
| Fuel | Endurance, trip, alternate, reserve; defaults from the aircraft profile |
| Pressure / density altitude | From elevation, QNH and temperature |
| Holding entry | Direct, teardrop or parallel |
| Calculator | Big keys |

![Fuel](../img/tools-fuel.png)

## Checklists

![Checklists](../img/checklists.png)

One checklist per aircraft, in chapters and sections. Tap an item to tick it; the next item is highlighted; *Reset*
clears the section. Emergency chapters are in red. *PDF* opens the original document. The page and section you left
come back next time. Checklists are written or imported in the configuration page: see
[Checklists and aircraft](checklists-and-aircraft.md).

## Kneeboard

![Kneeboard](../img/kneeboard.png)

An ATC log for the flight, VFR or IFR: aircraft, registration and callsign (from the aircraft profile), route,
frequencies prefilled from the airports and editable, clearance, weather, times, notes. One sheet per flight, saved on
the server: another tablet shows the same sheet.

## Flights

Planning, Tour and Logbook: see [Flights](flights.md).
