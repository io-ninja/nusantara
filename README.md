# NUSANTARA

One live map of Indonesia: trains, ships, aircraft, and commodity layers in a single page. Personal project, built from SEPOOR (trains), SEGARA (ships), ANGKASA (planes), and KOMODITAS (commodities).

**Live:** https://nusantara.i-o.my.id

## What you see
- **🚂 Kereta** — 3,700 GAPEKA trains simulated from schedule, with live GPS override when available; time scrubber and playback; per-train schedule + route.
- **🚢 Kapal** — merged AIS from three sources, deduplicated; 9 vessel-type filters; PELNI passenger ships with routes.
- **✈️ Pesawat** — merged ADS-B from four sources, deduplicated; smooth dead-reckoning movement between polls; route progress and follow mode.
- **🌴 Komoditas** — oil-palm, plantation (PITTI), mining permits, aquaculture, and rice-field polygons from official Indonesian geospatial services, plus market prices, mineral, and fishing-port points.
- **📍 Tempat** — 995 stations, 676 BMKG ports, 82 airports.
- **🔍 One search** across everything.

Layers toggle independently; only active layers fetch data. Default: trains + planes on.

## Build
```bash
python3 build.py   # template.html + embedded datasets -> index.html
```
Datasets are read from the local SEPOOR/KOMODITAS data folders (not in this repo). The built `index.html` is committed so the page can be served as-is.

## Run
Serve `index.html` statically, with `/api/ships` + `/api/ports` proxied to the SEGARA proxy and `/api/planes` + `/api/airports` to the ANGKASA proxy (see `default.conf`). Trains and commodity points work fully offline from the embedded payloads; commodity polygons need internet access to BIG/Kementan ArcGIS services.

## Download
- Source bundle (v1.2, ZIP): [nusantara-source-v1.2.zip](https://drive.google.com/file/d/1ZNL-iY8cL0z-MKp3ZpEhPNAIVoc87iQS/view?usp=drivesdk) (Google Drive)

## Sources
- Trains: GAPEKA schedule dataset; live GPS aggregate via 168Railway realtime feed.
- Ships: MarineTraffic public map, Open Waters AIS, PELNI via jadwalkapal.id; ports from BMKG.
- Planes: Flightradar24, OpenSky Network, adsb.fi, adsb.lol; airports from OurAirports.
- Commodities: BIG Satu Peta, Kementan Geoportal, WFP Food Prices via HDX.

Personal, non-commercial use. Some feeds are unofficial and may change or stop working at any time.
