# Troubleshooting

**The tablet does not find the server.**
Tablet and server must be on the same network. Open the address shown in `/config` → *Connect a tablet* in the
tablet's browser. If it does not open: allow Kneedeck in the Windows firewall (asked on first start), or check the
port (7520, or the next free one). The Android app finds the server with a UDP broadcast on port 47520: in Docker use
`network_mode: host`, otherwise type the address in the app.

**The tablet shows an old version after an update.**
Close the app (or the browser tab) and open it again.

**No airport data / "not in the data sources".**
Switch on a navdata source in `/config` → Data sources: Little Navmap (on the simulator PC, or sent by the agent), or
OurAirports (*Download*). An airport the simulator calls differently from the real world is matched through Little
Navmap's aliases when available.

**The vertical profile has no terrain.**
Switch on a terrain source in `/config` → Data sources → Terrain: GLOBE (set the folder, or *Download*) or Open-Meteo
(needs internet on the server the first time a route is shown). Without a cruise altitude in the plan there is no
planned line; without climb and descent in the aircraft profile, top of climb and descent use generic values.

**No live position.**
Switch on the Live module. On the simulator PC Kneedeck (or the agent) needs `SimConnect.dll`: it looks in Little
Navmap's folder and the MSFS SDK; otherwise choose it in the agent's tray menu. The agent's menu shows the simulator
status. Nothing is sent while MSFS is in its menus (position 0,0).

**A flight is missing in the Logbook.**
Little Navmap writes its logbook at the end of the flight; with a server elsewhere, the agent sends it within 30 s.
Kneedeck's own recorder needs the Live and Logbook modules on during the flight. In the Logbook tab check the source
switches.

**A tour leg is not ticked.**
A leg is flown when a flight of the *tour's* period goes from its departure to its arrival: a flight belongs to the
tour that was active when it took off. A flight that landed elsewhere waits for your choice (*Counts as flown* /
*Leg to repeat*). Check *Progress from* in `/config` → Modules → Tour.

**The PDF import gives a strange draft.**
It guesses the structure from the layout. Use *From page* to skip a cover or contents, then correct the draft in the
editor with the PDF beside it. Scanned PDFs (no text) cannot be read.

**Uploading a file from the Android app does nothing.**
Update the app: older versions could not open the file picker.

**I forgot the PIN.**
Delete the `KNEEDECK_PIN_HASH` line from `.env` in the data folder and restart Kneedeck.

**Logs.** Windows app: `%LOCALAPPDATA%\Kneedeck\logs`. Docker: `docker compose logs kneedeck`.
