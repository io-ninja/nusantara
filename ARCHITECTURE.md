# NUSANTARA — Architecture

## Overview

```
Browser (single-file Leaflet app)
  ├─ embedded: trains/routes/stations + komoditas points (gzip+base64)
  ├─ WebSocket → realtime.168railway.com (aggregate train GPS)
  ├─ ArcGIS REST → BIG Satu Peta + Kementan Geoportal (commodity polygons, per-viewport)
  └─ same-origin /api/*
       ├─ /api/ships, /api/ports    → SEGARA proxy  :8092 (MarineTraffic + Open Waters + PELNI + BMKG)
       └─ /api/planes, /api/airports → ANGKASA proxy :8093 (FR24 + OpenSky + adsb.fi + adsb.lol + OurAirports)
```

## Frontend modules (inside template.html)

### Core
Map init (Leaflet, canvas renderer, OSM tiles, zoom bottom-right), shared helpers (`distKm`, `fmtHM`, WIB clock), detail-panel shell (`openDetail`/`closeDetail`), layer state (`LAYERS = {train, ship, plane}`).

### Trains (SEPOOR port)
- `loadTrainData()` — decodes payload, builds per-train segments with cumulative distances along route polylines.
- `posAt(tr, t)` — position at time *t*: before / dwell / run (interpolated along geometry) / after; overnight trains wrap past midnight.
- `refreshTrains()` — circle markers, live-GPS override when a feed position is < 5 min old, header counts.
- `connectWS()` — 168Railway WebSocket; handles both `initial_data` (`data.trains`, no positions) and `train_updates` (`data` array with `averagePosition`); 30 s ping; max 3 reconnects.
- Time controls: scrubber (0–1439 min), "Sekarang", play mode (1 min per 2 s tick).
- Detail: schedule table with current segment highlighted, route polyline + station dots.

### Ships (SEGARA client)
- `loadShips()` — fetches viewport bbox from `/api/ships`; 60 s auto-refresh while layer on.
- `renderShips()` — arrow divIcons rotated by COG (cap 800) + canvas dots beyond; 9 type filters with counts.
- Detail: name, MMSI, flag, SOG/COG, destination, PELNI route/status, sources.

### Planes (ANGKASA client)
- `loadPlanes()` — fetches `/api/planes`; 15 s poll while layer on.
- `extrapolate(p, now)` — dead-reckoning along track at ground speed, capped at 60 s from data timestamp; 1 s ticker moves markers smoothly (no WebSocket exists in any free source; FR24 itself polls).
- Categories: commercial / general / helicopter (type-code regex) / on ground. Altitude colors: >25k ft yellow, 10–25k teal, <10k green, ground grey.
- Detail: route line + progress bar (% + km remaining) via OurAirports IATA lookup, follow mode.

### Commodity layers (KOMODITAS port)
- 5 polygon layers queried per viewport (ArcGIS REST, 1,000-feature cap, AbortController, min-zoom gating with tap-to-zoom hint): Sawit (Kementan IGT_Sawit_2023), PITTI Perkebunan (BIG, Kalteng coverage), IUP Tambang (BIG), Perikanan Budidaya (BIG), Lahan Baku Sawah (BIG).
- 3 embedded point layers (lazy-built): Pasar & Harga (WFP via HDX, 8 staples), Mineral Logam (BIG), Pelabuhan Perikanan (BIG).

### Places
Stations (embedded, 995), BMKG ports (`/api/ports`, 676), airports (`/api/airports`, OurAirports ID large+medium, 82).

### Search & list
Unified search across trains, ships, planes, stations, ports, airports, markets. "DI AREA INI" list groups active vehicles (25 per type), sorted by distance for planes.

## Server side (VPS "uy")
- nginx container `nusantara` (containerd/nerdctl, `--net host`, restart unless-stopped, port 8084), bind-mounted `index.html` + `default.conf`.
- Cloudflare Tunnel "uy" ingress: `nusantara.i-o.my.id → http://localhost:8084`.
- No new backend code: reuses the SEGARA and ANGKASA proxies unchanged.

## Verification (2026-12-05)
- Desktop browser: 197 trains + 1,029 planes + 6,073 ships together; Whoosh schedule detail; KM Labobar PELNI detail; sawit polygons at Samarinda; Gambir search.
- Mobile 390×844 render: trains + planes together, drawer, ship layer 9,588.
- v1.1 UX pass: compact mobile header, sticky drawer close, contextual legends, zoom chip + tap-to-zoom, swipe-down detail close, zoom-scaled train dots, market search, commodity all-on/off.
