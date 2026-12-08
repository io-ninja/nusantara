# NUSANTARA — Agent Guide

## What this is
NUSANTARA is the unified live map of Indonesia at https://nusantara.i-o.my.id — one page combining four earlier apps:

- **SEPOOR** — trains (GAPEKA schedule simulation + live GPS override)
- **SEGARA** — ships (merged AIS, deduped)
- **ANGKASA** — aircraft (merged ADS-B, smooth interpolation)
- **KOMODITAS** — commodity layers (ArcGIS polygons + embedded points)

It is a personal, non-public project. The four original apps remain live alongside it.

## Architecture in one paragraph
A single static `index.html` (built from `template.html` by `build.py`) embeds the train dataset (3,700 GAPEKA trains, 1,070 route geometries, 995 stations) and the komoditas point datasets (pasar, mineral, pelabuhan) as gzip+base64 payloads. Ships and planes come from NUSANTARA's **own** backend: `proxy/proxy.py` (Python stdlib only, systemd service `nusantara-proxy` on 127.0.0.1:8094) — a standalone copy of the SEGARA + ANGKASA proxy logic — and nginx reverse-proxies all `/api/*` to it, so the page is same-origin and needs no CORS workarounds. NUSANTARA does **not** depend on the SEGARA (:8092) or ANGKASA (:8093) proxies, or on any of the four original apps; they keep running separately with their own proxies. Commodity polygons are queried per viewport from BIG Satu Peta / Kementan ArcGIS REST services at runtime.

## Files
- `template.html` — source of truth for the frontend. Edit this, never `index.html`.
- `build.py` — embeds the two payloads into `template.html`, writes `index.html` (~1.15 MB).
- `index.html` — build output, deployed as-is.
- `proxy/proxy.py` — NUSANTARA's own backend (ships + planes + bus, stdlib only). Standalone copy of the SEGARA + ANGKASA proxy logic, plus the MitraDarat FMS bus client (`/api/bus/*`, creds from env `FMS_EMAIL`/`FMS_PASSWORD` only); runs as systemd service `nusantara-proxy` on 127.0.0.1:8094. Changes in the SEGARA/ANGKASA proxies do NOT flow here — sync manually if needed.
- `server.js` — the same backend + frontend server in Node.js (no dependencies, Node 18+). For local runs where Python is unavailable: `node server.js` → http://localhost:8094. Keep in sync with `proxy/proxy.py` when the backend logic changes. Also serves `/` + `/index.html`.
- `run-local.py` — local alternative: serves the frontend on :8084 and forwards `/api/*` to the backend (like nginx on the VPS). No longer the primary local path (the backend serves the frontend itself).

## Running locally (three ways — see ARCHITECTURE.md §7.3 for detail)
1. Double-click `index.html` (file://) — no server needed; ships/planes come from the public backend via `API_BASE` (needs internet + VPS backend up).
2. `python3 proxy/proxy.py` → http://localhost:8094 (backend + frontend in one process).
3. `node server.js` → http://localhost:8094 (same, when Python is unavailable).
- `default.conf` — nginx config (port 8084 + all `/api/*` → 127.0.0.1:8094).
- `cf_add_nusantara.js` — Cloudflare Tunnel/DNS helper. Local only, gitignored (contains zone/tunnel IDs).

## Data sources (per layer) — full endpoint catalog in ARCHITECTURE.md §1–§5
| Layer | Source | Refresh |
|---|---|---|
| Trains | Embedded GAPEKA dataset + 168Railway realtime WebSocket `wss://realtime.168railway.com/ws/trains?v=2` (aggregate GPS only) | sim tick 2 s, WS live |
| Ships | SEGARA proxy: MarineTraffic public-map endpoint (`marinetraffic.com/getData/get_data_json_4/...`) + Open Waters (`ais.openwaters.io/v1/vessels`) + PELNI (`jadwalkapal.id/api/live/`), deduped by MMSI/name | 60 s |
| Planes | ANGKASA proxy: Flightradar24 feed (`data-cloud.flightradar24.com/zones/fcgi/feed.js`) + OpenSky (`opensky-network.org/api/states/all`) + adsb.fi + adsb.lol, deduped by ICAO24 | 15 s + 1 s dead-reckoning interpolation |
| Bus (layer + streaming SSE v1.6.0 + jalur koridor) | MitraDarat FMS GPS (`mitradarat-fms.dephub.go.id/api/data-integration-service/gps/v1/`): BRT Nusantara, Teman Bus, KSPN, Perintis, AKAP — endpoint `/api/bus/services`, `/api/bus/koridor`, `/api/bus/live`, `/api/bus/akap`, `/api/bus/stream` (SSE, snapshot 12 dtk + heartbeat 6 dtk), `/api/bus/koridor/route` (jalur + halte, non-AKAP; sumber MOTIS GTFS atau OSRM jalan raya + halte MOTIS); token JWT 2j24m dari env; lat/lon BRT & Teman Bus dikoreksi di backend (tertukar di upstream) | stream 12 dtk, live 30–45 dtk, daftar/koridor 1 jam, rute 24 jam |
| Commodity polygons | BIG Satu Peta + Kementan Geoportal ArcGIS REST (per-viewport; exact `/query` URLs in ARCHITECTURE.md §4.1) | on map move |
| Commodity points | Embedded: WFP Food Prices (HDX, https://data.humdata.org/dataset/wfp-food-prices-for-indonesia), BIG mineral (MapServer/24), BIG fishing ports (MapServer/0) | static |
| Places | Embedded stations; BMKG ports via SEGARA proxy (`dataweb.bmkg.go.id/maritim/fisp/multi-api/wilpro_wport_en-id.json`); OurAirports via ANGKASA proxy (`davidmegginson.github.io/ourairports-data/airports.csv`) | static / 24 h cache |
| GeoJSON raw files | 8 GeoJSON (201 MB) in Drive: https://drive.google.com/file/d/1urJpM7v7Vxkvr82j0f9V9BZXTpUFdZJV/view?usp=drivesdk | — |

## Adding a feature / layer — checklist (full guide: ARCHITECTURE.md §8)
1. Pick the data shape: static/GeoJSON → embed like komoditas points; live API → fetch like ships/planes (CORS-blocked source goes through an existing Python proxy or a new `/api/*` route in `default.conf`).
2. Add a sidebar toggle + `LAYERS` entry + `toggleLayer`/`togglePlace` wiring.
3. Add a render function (divIcon SVG / circleMarker / canvas dot); respect the icon caps (ships 800, planes 600).
4. Register the color family in `renderLegend()` and the color tokens in `DESIGN.md`.
5. Add the object to unified search and (if moving) to the "DI AREA INI" list.
6. **Document the source in ARCHITECTURE.md (§1–§5) and in the page's "Sumber Data" panel — source name as a link to the endpoint/service page, never just a name.**
7. **Semua fetch `/api/*` baru wajib memakai `${API_BASE}`** (lihat ARCHITECTURE.md §7.3) — fetch relatif mentah (`fetch("/api/...")`) akan gagal saat halaman dibuka langsung sebagai file. Build → deploy → verify (below).

## Hard rules
1. **Never edit `index.html` directly** — change `template.html`, then run `python3 build.py`.
2. **Never read or store per-user GPS data** from the 168Railway feed — only the aggregate `averagePosition` per train is used; the feed's `usernames` field is ignored by design.
3. **Personal use only.** The MarineTraffic and Flightradar24 endpoints are unofficial; keep traffic low (existing proxy caches), do not redistribute raw feeds, do not make the app a public product.
4. **Dedupe before display** — ships by MMSI/name+distance, planes by ICAO24. Never show the same vehicle twice.
5. **Plain-language UI.** Stats read KERETA/KAPAL/PESAWAT; no internal agent/tool credits in the UI; source names as links only.
6. **Deploy = overwrite in place + restart.** nginx containers bind-mount single files; replacing by rename leaves the container serving the old inode. Overwrite the file, `nerdctl restart nusantara`, then verify the live version string (not just HTTP 200).

## Rebuild & deploy
```bash
python3 build.py
# SFTP index.html + default.conf to VPS ~/apps/nusantara/ (overwrite in place)
# SFTP proxy/proxy.py to VPS ~/apps/nusantara/proxy.py when the backend changed,
# then: systemctl --user restart nusantara-proxy
sudo nerdctl restart nusantara
curl -s https://nusantara.i-o.my.id/ | grep -o "NUSANTARA v[0-9.]*"
curl -s http://127.0.0.1:8094/health   # {"ok": true, "proxy": "nusantara"}
```

## Docker (alternative deployment)
`Dockerfile.proxy` (backend :8094) + `Dockerfile.web` (nginx :8084) +
`docker-compose.yml` (host network — see the notes inside the file). This is an
ALTERNATIVE to the live deployment above (nginx container `nusantara` +
systemd `nusantara-proxy`); never run both at once — they share ports 8084/8094.
`proxy.py` reads `PORT`/`HOST` from env (defaults 8094 / 127.0.0.1).

## Layer defaults (performance)
Trains ON, planes ON, ships OFF, commodity layers OFF, places OFF. Each layer only fetches while switched on.
