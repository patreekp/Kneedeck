# Flights: planning, tours, logbook

The **Flights** page has three tabs on the same flights seen at three moments: what you will fly (**Planning**), the
programme you are following (**Tour**) and what you flew (**Logbook**). Each item links to the others: a plan shows
its flights and its tour leg, a leg its flights and its plan, a flight its plan and its leg.

## Planning

![Planning](../img/flights-planning.png)

- **Next flight**: the active plan. In *automatic* mode the tablet follows the newest plan saved in Little Navmap
  or MSFS; tapping *Fly this* on a plan fixes it until *Back to automatic*.
- **Next tour leg** (with a tour active): *Fly this leg* makes it the active plan.
- **Plans**: every plan from every source. A plan shows **✓ flown on …** when a flight is linked to it, and its tour
  leg. *Hide plans already flown* keeps the list short; ✓ / ↺ mark a plan as flown or not by hand.
- **+ New plan**: upload a `.lnmpln` / `.pln`, or write one (departure, arrival, route of waypoints / VOR / NDB,
  cruise altitude, alternate, VFR / IFR).

## Tour

![Tour](../img/flights-tour.png)

A tour is a long series of legs, for example a world tour. The page always shows the whole tour and opens at the
**next leg**; groups (e.g. continents) show their progress, and finished groups fold.

- **Status of a leg**: *flown* when the logbook has a flight from its departure to its arrival; *to decide* when a
  flight left from its departure but landed elsewhere (choose *Counts as flown* or *Leg to repeat*); *to fly*.
- **Fly**: makes the leg the active plan (the tour's own plan, else the newest saved plan for that route, else a direct
  plan). **◈**: the leg on the map, with the tracks flown.
- **Several tours**: the list at the top. One tour is **active** at a time (or none). A flight belongs to **one tour
  only**: the one active when it took off. *Pause* and *Activate* let you put a tour aside and come back to it: flights
  made meanwhile count for the other tour.
- **New tour**, from:
  - a **CSV or Excel** list: columns `number; group; departure; arrival; alternate 1; alternate 2; notes` (English or
    Italian names, `;` or `,`), optional details (waypoints, points of interest, nm, minutes, altitude);
  - a **Google Earth / My Maps** file (`.kmz` / `.kml`): each line is a leg (airports from the ICAO codes in its name,
    or the airports at its ends); a file with points only: the airports in their order;
  - **flight plans**: several `.pln` / `.lnmpln` files or a `.zip`, one leg per plan in file-name order;
  - **your logbook**: the flights between two dates that belong to no other tour, one leg each, already flown.
  *Count flights already made since* lets a tour you already started count its past flights.
- **Google Earth and backup**: the tour map (`.kmz`), your flown tracks (`.kmz`) and `logbook.csv`; with an export
  folder set in `/config` → Modules → Tour they are also written there automatically after each flight.

## Logbook

![Logbook](../img/flights-logbook.png)

Every flight, from **Little Navmap's logbook** and from **Kneedeck's own recorder** (Live + Logbook modules).

- **Sources**: switch *Little Navmap* and *Kneedeck* on or off. With *Merge the same flight*, a flight recorded by both
  (same departure, take-off within 20 minutes) is one row; without it, two.
- **Filters**: month, tour, aircraft; the totals (flights, hours, distance) follow the filters.
- Each flight shows its tour leg and **the plan it flew**. *Change plan* links another plan, no plan, or goes back to
  automatic. **◈** shows its track (each source in its colour) and the plan's route on the map.

### How a flight is linked to its plan

The rules do not depend on where plans and flights come from; a source that knows more only adds precision:

1. the plan chosen by hand (*Change plan*);
2. for flights recorded by Kneedeck: the plan active when the flight started;
3. a hint from the logbook source when it has one (Little Navmap records the file name of the plan loaded);
4. otherwise, the newest plan with the same departure and arrival saved before the take-off.
