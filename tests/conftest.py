import sqlite3
import struct

import pytest


@pytest.fixture(autouse=True)
def isolated_machine(tmp_path_factory, monkeypatch):
    """Tests never see the developer's own Little Navmap install or secrets."""
    home = tmp_path_factory.mktemp("appdata")
    monkeypatch.setenv("APPDATA", str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))   # Path.home() on Windows
    monkeypatch.setenv("HOME", str(home))
    for k in ("KNEEDECK_PIN_HASH", "KNEEDECK_PORT", "KNEEDECK_DATA", "CARTO_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    return home


def _geom(points):
    """LNM boundary blob: int32 BE count + float32 lon, lat."""
    flat = [c for lon, lat in points for c in (lon, lat)]
    return struct.pack(">i", len(points)) + struct.pack(">" + "f" * len(flat), *flat)


def make_lnm_db(path):
    """A tiny, made-up Little Navmap database with the tables and columns Kneedeck reads."""
    con = sqlite3.connect(path)
    con.executescript("""
    create table metadata (data_source text, airac_cycle text, last_load_timestamp text);
    create table airport (airport_id integer, ident text, name text, city text, country text, region text,
        altitude real, transition_altitude real, mag_var real, laty real, lonx real, has_avgas integer,
        has_jetfuel integer, num_runway_hard integer, longest_runway_length integer, tower_frequency integer,
        atis_frequency integer);
    create table com (airport_id integer, type text, frequency integer, name text);
    create table ils (ident text, frequency integer, loc_runway_name text, loc_heading real, loc_airport_ident text);
    create table runway (airport_id integer, primary_end_id integer, secondary_end_id integer, surface text,
        length real, width real);
    create table runway_end (runway_end_id integer, name text, heading real);
    create table approach (airport_id integer, type text, suffix text, runway_name text);
    create table vor (ident text, name text, region text, laty real, lonx real, frequency integer, mag_var real,
        dme_only integer, type text);
    create table ndb (ident text, name text, region text, laty real, lonx real, frequency integer);
    create table waypoint (ident text, name text, laty real, lonx real, type text, artificial integer);
    create table boundary (boundary_id integer, type text, name text, com_type text, com_name text,
        com_frequency integer, min_altitude_type text, min_altitude real, max_altitude_type text,
        max_altitude real, geometry blob, min_lonx real, min_laty real, max_lonx real, max_laty real);
    insert into metadata values ('MSFS', null, '2026-11-17T12:24:16');
    insert into airport values (1, 'TEST', 'Test Field', 'Testville', null, 'LI', 427, 6000, 4.0, 41.80, 12.59,
        1, 1, 1, 7226, 118100, 122425);
    insert into airport values (2, 'XXSM', 'Small Strip', 'Nowhere', null, 'LI', 100, null, 4.0, 41.90, 12.70,
        0, 0, 0, 2000, null, null);
    insert into com values (1, 'T', 118100000, 'TOWER'), (1, 'ATIS', 122425000, 'INFO'), (1, 'G', 121900000, 'GROUND');
    insert into ils values ('ICI', 110300, '15', 152.0, 'TEST');
    insert into runway values (1, 10, 11, 'A', 7226, 147);
    insert into runway_end values (10, '15', 152.0), (11, '33', 332.0);
    insert into approach values (1, 'ILS', null, '15'), (1, 'GPS', 'A', '15'), (1, 'VORDME', 'Z', '33');
    insert into vor values ('TVR', 'Test VOR', 'LI', 41.70, 12.40, 114500, 3.0, 0, 'H'),
                           ('TDM', 'Test DME', 'LI', 42.30, 12.00, 112000, 3.0, 1, 'H');
    insert into ndb values ('TN', 'Test NDB', 'LI', 41.85, 12.65, 39500);
    insert into waypoint values ('ABETO', null, 41.5, 12.5, 'WN', 0);
    """)
    sector = [(11.0, 41.0), (13.0, 41.0), (13.0, 43.0), (11.0, 43.0)]
    con.execute("insert into boundary values (1, 'C', 'LIRR', 'C', 'ROMA CONTROL', 127600, 'MSL', 0, 'MSL', 66000, "
                "?, 11, 41, 13, 43)", (_geom(sector),))
    con.commit()
    con.close()
    return path


OA_TEXTS = {
    "countries": '"id","code","name"\n1,"IT","Italy"\n2,"TN","Tunisia"\n',
    "airports": ('"id","ident","type","name","latitude_deg","longitude_deg","elevation_ft","continent","iso_country",'
                 '"iso_region","municipality","scheduled_service","icao_code","iata_code","gps_code","local_code"\n'
                 '10,"LIRA","large_airport","Ciampino",41.7987,12.5953,427,"EU","IT","IT-62","Rome","yes","LIRA","CIA","LIRA",""\n'
                 '11,"IT-0001","small_airport","Campo Test",41.9,12.4,100,"EU","IT","IT-62","Roma","no","","","LIXX",""\n'
                 '12,"IT-0002","heliport","Heli",41.91,12.41,90,"EU","IT","IT-62","Roma","no","","","",""\n'
                 '13,"DTTA","large_airport","Tunis Carthage",36.851,10.2272,22,"AF","TN","TN-11","Tunis","yes","DTTA","TUN","DTTA",""\n'),
    "runways": ('"id","airport_ref","airport_ident","length_ft","width_ft","surface","lighted","closed","le_ident",'
                '"le_latitude_deg","le_longitude_deg","le_elevation_ft","le_heading_degT","le_displaced_threshold_ft",'
                '"he_ident","he_latitude_deg","he_longitude_deg","he_elevation_ft","he_heading_degT","he_displaced_threshold_ft"\n'
                '1,10,"LIRA",7226,147,"ASP",1,0,"15",,,341,152,,"33",,,427,332,\n'
                '2,11,"IT-0001",2000,60,"TURF-G",0,0,"09",,,,,,"27",,,,,\n'
                '3,11,"IT-0001",1500,50,"GRASS",0,1,"18",,,,180,,"36",,,,360,\n'),
    "airport-frequencies": ('"id","airport_ref","airport_ident","type","description","frequency_mhz"\n'
                            '1,10,"LIRA","TWR","CIAMPINO TWR",118.7\n2,10,"LIRA","ATIS",,122.425\n'
                            '3,10,"LIRA","CLD","CLNC DEL",119.4\n4,10,"LIRA","UNIC","weird",123.0\n'),
    "navaids": ('"id","filename","ident","name","type","frequency_khz","latitude_deg","longitude_deg","elevation_ft",'
                '"iso_country","dme_frequency_khz","dme_channel","dme_latitude_deg","dme_longitude_deg","dme_elevation_ft",'
                '"slaved_variation_deg","magnetic_variation_deg","usageType","power","associated_airport"\n'
                '1,"x","OST","Ostia","VOR-DME",114900,41.81,12.23,10,"IT",,,,,,,3.5,"BOTH","HIGH",""\n'
                '2,"y","CIA","Ciampino","NDB",345,41.79,12.59,400,"IT",,,,,,,3.5,"LO","LOW",""\n'
                '3,"z","FAR","Faraway","VOR",113000,10.0,10.0,0,"XX",,,,,,,-20,"BOTH","HIGH",""\n'),
}


LNMPLN = b"""<?xml version="1.0" encoding="UTF-8"?>
<LittleNavmap><Flightplan>
  <Header><FlightplanType>VFR</FlightplanType><CruisingAlt>5000</CruisingAlt></Header>
  <AircraftPerformance><Type>TBM8</Type><Name>Test TBM</Name></AircraftPerformance>
  <Alternates><Alternate><Ident>LIXX</Ident></Alternate></Alternates>
  <Waypoints>
    <Waypoint><Name>Test Field</Name><Ident>LIRA</Ident><Type>AIRPORT</Type><Pos Lon="12.59" Lat="41.80" Alt="427"/></Waypoint>
    <Waypoint><Ident>ABETO</Ident><Type>WAYPOINT</Type><Pos Lon="12.5" Lat="41.5" Alt="5000"/></Waypoint>
    <Waypoint><Name>Tunis</Name><Ident>DTTA</Ident><Type>AIRPORT</Type><Pos Lon="10.2272" Lat="36.851" Alt="22"/></Waypoint>
  </Waypoints>
</Flightplan></LittleNavmap>"""

PLN = """﻿<?xml version="1.0" encoding="UTF-8"?>
<SimBase.Document Type="AceXML" version="1,0"><FlightPlan.FlightPlan>
  <FPType>IFR</FPType><CruisingAlt>9000</CruisingAlt><DepartureID>DTTA</DepartureID><DestinationID>LIRA</DestinationID>
  <ATCWaypoint id="DTTA"><ATCWaypointType>Airport</ATCWaypointType>
    <WorldPosition>N36° 51' 3.60",E10° 13' 37.92",+000022.00</WorldPosition><ICAO><ICAOIdent>DTTA</ICAOIdent></ICAO></ATCWaypoint>
  <ATCWaypoint id="TVR"><ATCWaypointType>VOR</ATCWaypointType>
    <WorldPosition>N41° 42' 0.00",E12° 24' 0.00",+009000.00</WorldPosition><ICAO><ICAOIdent>TVR</ICAOIdent></ICAO></ATCWaypoint>
  <ATCWaypoint id="LIRA"><ATCWaypointType>Airport</ATCWaypointType>
    <WorldPosition>N41° 48' 0.00",E12° 35' 24.00",+000427.00</WorldPosition><ICAO><ICAOIdent>LIRA</ICAOIdent></ICAO></ATCWaypoint>
</FlightPlan.FlightPlan></SimBase.Document>""".encode()
