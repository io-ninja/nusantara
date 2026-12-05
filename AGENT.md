# NUSANTARA — Agent Guide

## What this is
NUSANTARA is the unified live map of Indonesia at https://nusantara.i-o.my.id — one page combining four earlier apps:

- **SEPOOR** — trains (GAPEKA schedule simulation + live GPS override)
- **SEGARA** — ships (merged AIS, deduped)
- **ANGKASA** — aircraft (merged ADS-B, smooth interpolation)
- **KOMODITAS** — commodity layers (ArcGIS polygons + embedded points)

It is a personal, non-public project. The four original apps remain live alongside it.

## Architecture in one paragraph
A single static `index.html` (built from `template.html` by `build.py`) embeds the train dataset (3,700 GAPEKA trains, 1,070 route geometries, 995 stations) and the komoditas point datasets (pasar, mineral, pelabuhan) as gzip+base64 payloads. Ships and planes come from two existing server-side proxies on the VPS: nginx reverse-proxies `/api/ships` + `/api/ports` to the SEGARA proxy (127.0.0.1:8092) and `/api/planes` + `/api/airports` to the ANGKASA proxy (127.0.0.1:8093), so the page is same-origin and needs no CORS workarounds. Commodity polygons are queried per viewport from BIG Satu Peta / Kementan ArcGIS REST services at runtime.

## Files
- `template.html` — source of truth for the frontend. Edit this, never `index.html`.
- `build.py` — embeds the two payloads into `template.html`, writes `index.html` (~1.15 MB).
- `index.html` — build output, deployed as-is.
- `default.conf` — nginx config (port 8084 + API proxying).
- `cf_add_nusantara.js` — Cloudflare Tunnel/DNS helper. Local only, gitignored (contains zone/tunnel IDs).

## Data sources (per layer)
| Layer | Source | Refresh |
|---|---|---|
| Trains | Embedded GAPEKA dataset + 168Railway realtime WebSocket (aggregate GPS) | sim tick 2 s, WS live |
| Ships | SEGARA proxy: MarineTraffic public-map endpoint + Open Waters + PELNI (jadwalkapal.id), deduped by MMSI/name | 60 s |
| Planes | ANGKASA proxy: Flightradar24 feed + OpenSky + adsb.fi + adsb.lol, deduped by ICAO24 | 15 s + 1 s dead-reckoning interpolation |
| Commodity polygons | BIG Satu Peta + Kementan Geoportal ArcGIS REST (per-viewport) | on map move |
| Commodity points | Embedded: WFP Food Prices (HDX), BIG mineral, BIG fishing ports | static |
| Places | Embedded stations; BMKG ports via SEGARA proxy; OurAirports via ANGKASA proxy | static / 24 h cache |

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
sudo nerdctl restart nusantara
curl -s https://nusantara.i-o.my.id/ | grep -o "NUSANTARA v[0-9.]*"
```

## Layer defaults (performance)
Trains ON, planes ON, ships OFF, commodity layers OFF, places OFF. Each layer only fetches while switched on.
