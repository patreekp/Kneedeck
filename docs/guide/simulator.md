# The simulator link

## Live position (MSFS 2020)

Switch on `/config` → Modules → **Live**. The position comes through **SimConnect**:

- Kneedeck on the simulator PC reads it itself;
- with the server elsewhere, the **agent** on the simulator PC reads it and sends it to the server once a second.

`SimConnect.dll` is not shipped: it is found in Little Navmap's folder (`SimConnect_msfs_2020.dll`), the MSFS SDK, next
to the program, or chosen in the agent's tray menu. Position 0,0 (MSFS menus) is not sent; the link reconnects when
the simulator restarts.

**Replay**: `/config` → Modules → Live can replay a flight of the Little Navmap logbook (×1 to ×60), to try the map and
the recorder without flying.

## Own logbook (Logbook module)

With Live and **Logbook** on, Kneedeck records every flight by itself: taxi (block off, departure = nearest airport),
take-off, landing (touch-and-go stays the same flight), block on after a minute stopped, arrival. A flight with no data
for 10 minutes is closed (*incomplete* if still in the air). Saved: times, distance, aircraft, the plan active at
block off, the track (a point every 5 s). The Tour can count progress from Little Navmap's logbook, Kneedeck's, or both
(`/config` → Modules → Tour → *Progress from*).

## The agent

`Kneedeck Agent.exe` (or `kneedeck agent`) runs on the simulator PC when the server is on another machine:

- finds the server on the network (or `--server http://192.168.1.20:7520`);
- every 30 s sends what changed: the Little Navmap simulator database and logbook (consistent copies, Little Navmap can
  stay open), your saved plans (`--plans` adds folders);
- relays the live position (`--no-live` to switch it off);
- makes charts with amdbgen when the server asks (`--no-charts` to switch it off);
- answers *Sync now* from `/config` → Sync.

Its tray menu shows the server, the last sync, the simulator and the chart jobs, and has *Start with Windows*.

Other ways to feed a server: a **shared folder** (the server reads the same files), or **upload** in `/config` → Sync.

## Charts made by amdbgen

**amdbgen** (AMDB Bridge, installed on the simulator PC) makes airport diagrams, approach charts and the airport layout from the
simulator's data. Kneedeck asks the simulator PC (agent, or the server itself when it runs there) to make the charts
of the active plan's airports that have none yet (*make missing charts automatically*), or on request: *Generate
charts* on an airport, *Charts for the next 5 legs* in the Tour. The state (waiting, running, ready, error, not in the
simulator) is shown next to the charts.
