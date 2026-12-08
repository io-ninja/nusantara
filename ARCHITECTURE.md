# NUSANTARA — Architecture

Arsitektur sistem peta gabungan NUSANTARA (https://nusantara.i-o.my.id) — satu halaman
yang menggabungkan empat aplikasi: SEPOOR (kereta), SEGARA (kapal), ANGKASA (pesawat),
dan KOMODITAS (lapisan komoditas). Dokumen ini adalah peta lengkap **dari mana setiap
data berasal, lewat endpoint apa, dan bagaimana data itu mengalir** — supaya siapa pun
(bahkan agent lain) bisa nambah fitur tanpa menebak-nebak.

Repo: https://github.com/io-ninja/nusantara (private)
Live: https://nusantara.i-o.my.id
Versi berjalan: NUSANTARA v1.6.0 (perbaikan animasi streaming bus + jalur koridor & halte, 2026-12-08)

## Overview

```
Browser (single-file Leaflet app, index.html ~1.15 MB)
  ├─ embedded payloads (gzip+base64, tidak butuh internet)
  │    ├─ trains/routes/stations (3.700 kereta GAPEKA, 1.070 geometri rute, 995 stasiun)
  │    └─ komoditas points (pasar 223, mineral 2.509, pelabuhan 538)
  ├─ WebSocket ──────────────► wss://realtime.168railway.com/ws/trains?v=2
  │                              (GPS live kereta, agregat per kereta)
  ├─ ArcGIS REST (per-viewport) ► BIG Satu Peta + Kementan Geoportal
  │                              (5 layer poligon komoditas — lihat §5)
  └─ /api/* (kapal + pesawat) — dua jalur, tergantung cara buka halaman:
       ├─ disajikan lewat http(s) → jalur relatif, same-origin (nginx / proxy lokal)
       └─ dibuka langsung sebagai file (file://) → API_BASE absolut ke
          https://nusantara.i-o.my.id (lihat §7.3); backend mengizinkan CORS.
  └─ /api/bus/* (bus live MitraDarat FMS — BRT, Teman Bus, KSPN, Perintis,
     AKAP; lihat §10). Layer Bus live di peta sejak v1.4.0, streaming SSE
     sejak v1.5.0 (2026-12-08); kredensial FMS hanya dari env di VPS,
     tidak pernah di repo.

## Cara menjalankan (tiga cara, semuanya sah)

1. **Situs live:** https://nusantara.i-o.my.id (nginx :8084 → proxy :8094).
2. **Lokal dengan server (1 perintah):** `python3 proxy/proxy.py` atau
   `node server.js` → buka http://localhost:8094. Backend menyajikan
   `index.html` + `/api/*` dalam satu proses.
3. **Lokal tanpa server:** double-click `index.html` (file://). Kereta + titik
   komoditas tampil dari payload ter-embed; kapal/pesawat diambil dari backend
   publik lewat `API_BASE` (butuh internet + backend VPS menyala).
```

Semua API kapal/pesawat dilewatkan proxy Python di VPS (bukan langsung dari browser),
karena sumber-sumber itu memblokir CORS dan/atau butuh cookie sesi. Kereta dan titik
komoditas bekerja penuh dari payload yang sudah ter-embed; poligon komoditas butuh
internet ke layanan ArcGIS.

---

## 1. Kereta — port dari SEPOOR (https://sepoor.i-o.my.id)

Repo asal: https://github.com/io-ninja/sepoor

### 1.1 Dataset jadwal (embedded, statis)
- **Sumber:** dataset GAPEKA 3.700 kereta (16,6 MB JSON mentah) — diambil dari
  168Railway dengan akun Premium, lalu di-embed ke `index.html` sebagai gzip+base64
  (`__DATA_B64__`) oleh `build.py`.
- **Isi:** jadwal tiap kereta (stasiun, jam tiba/berangkat), 1.070 geometri rute
  (polyline), 995 stasiun.
- **Simulasi posisi (`posAt(tr, t)`):** sebelum berangkat / berhenti di stasiun /
  berjalan (interpolasi sepanjang geometri rute) / sudah tiba. Kereta malam yang
  lewat tengah malam di-wrap ke hari berikutnya.
- **File mentah (lokal, tidak di repo):** `~/workspace/168railway-scrape/data/`
  (`gapeka-trains-full.json`, `routes.json`, `stations.json`).

### 1.2 GPS live — WebSocket 168Railway
- **Endpoint:** `wss://realtime.168railway.com/ws/trains?v=2`
- **Pesan yang dibaca `connectWS()`:**
  - `initial_data` — `data.trains` (daftar kereta aktif, **tanpa posisi**).
  - `train_updates` — `data` = array, tiap item punya `averagePosition` `{lat, lng}`,
    `averageSpeed`, `trainNumber`. **Ini satu-satunya posisi yang dipakai.**
- **Aturan privasi (keras):** feed juga membawa field `usernames` per kereta — field
  itu **tidak pernah dibaca/disimpan**. Hanya `averagePosition` agregat yang dipakai.
  Posisi GPS menimpa simulasi jadwal hanya bila segar (< 5 menit).
- **Keepalive:** ping tiap 30 detik; reconnect maks 3×.
- **Endpoint REST terkait (dipakai saat riset/scrape, bukan oleh halaman):**
  - `https://realtime.168railway.com/api/stations`
  - `https://realtime.168railway.com/api/active-train-list`
  - `https://168railway.com/api/web/simulation/trains`
  - `https://168railway.com/api/web/simulation/routes`
  - `https://168railway.com/api/locomotive-assignments/active-for-map`
  - `https://168railway.com/api/station-schedules/{kode-stasiun}`

### 1.3 Kontrol waktu
Scrubber 0–1439 menit, tombol "Sekarang", mode putar (1 menit simulasi per 2 detik).
Detail kereta: tabel jadwal (segmen berjalan di-highlight), garis rute + titik stasiun.

---

## 2. Kapal — klien dari SEGARA (https://segara.i-o.my.id)

Repo asal: https://github.com/io-ninja/segara

### 2.1 Endpoint yang disajikan nginx (same-origin)
| Endpoint | Proxy ke | Isi |
|---|---|---|
| `GET /api/ships?bbox=S,W,N,E&z=` | NUSANTARA proxy :8094 | Kapal di viewport, sudah digabung + dedupe |
| `GET /api/ports` | NUSANTARA proxy :8094 | 676 pelabuhan BMKG (cache 24 jam) |
| `GET /health` | NUSANTARA proxy :8094 | Status proxy |

### 2.2 Sumber di dalam proxy NUSANTARA (`proxy/proxy.py`, salinan mandiri logika SEGARA)
| Sumber | Endpoint | Catatan |
|---|---|---|
| **MarineTraffic** (utama) | `https://www.marinetraffic.com/getData/get_data_json_4/z:{z}/X:{x}/Y:{y}/station:0` | Endpoint internal peta publik MT (bukan API resmi); butuh header browser + cookie sesi dari kunjungan halaman peta; hanya jalan dari IP VPS. Tile grid: zoom `z` = slippy zoom `z-1`. Field: `SHIPNAME`, `LAT`, `LON`, `SPEED` (×10 knot), `COURSE`, `SHIPTYPE`, `DESTINATION`, `SHIP_ID` (id internal MT, **bukan MMSI**). Cache 45 detik. |
| **Open Waters AIS** | `https://ais.openwaters.io/v1/vessels` | Bbox dipecah ≤ 8°×8°, maks 12 chunk. Cache 45 detik. |
| **PELNI** | `https://jadwalkapal.id/api/live/` | ±25 kapal penumpang + rute/jadwal. Cache 120 detik. Dikecualikan dari cap 3.000 kapal per respons. |
| **Pelabuhan BMKG** | `https://dataweb.bmkg.go.id/maritim/fisp/multi-api/wilpro_wport_en-id.json` | 676 titik pelabuhan. Cache 24 jam. |

### 2.3 Dedupe (di proxy, sebelum dikirim ke browser)
- MarineTraffic didedupe by `SHIP_ID`; Open Waters by MMSI.
- Lintas sumber: cocokkan by MMSI dulu, lalu nama ternormalisasi + jarak (Open Waters ≤ 3 km, PELNI ≤ 25 km). Posisi paling segar yang menang.
- Respons diberi flag `truncated` bila melewati cap 3.000 kapal.

### 2.4 Tampilan
Panah SVG berputar sesuai COG (maks 800 ikon) + titik canvas di luar itu; 9 filter
jenis kapal (cargo, tanker, penumpang, fishing, tug, high-speed, pleasure, lain, tak
dikenal) dengan hitungan per jenis; refresh otomatis 60 detik selama layer menyala;
detail: nama, MMSI, bendera, SOG/COG, tujuan, rute + status PELNI, sumber data.

---

## 3. Pesawat — klien dari ANGKASA (https://angkasa.i-o.my.id)

Repo asal: https://github.com/io-ninja/angkasa

### 3.1 Endpoint yang disajikan nginx (same-origin)
| Endpoint | Proxy ke | Isi |
|---|---|---|
| `GET /api/planes?bbox=S,W,N,E` | NUSANTARA proxy :8094 | Pesawat di viewport, sudah digabung + dedupe |
| `GET /api/airports` | NUSANTARA proxy :8094 | 82 bandara Indonesia (OurAirports, large+medium, cache 24 jam) |
| `GET /health` | NUSANTARA proxy :8094 | Status proxy |

### 3.2 Sumber di dalam proxy NUSANTARA (`proxy/proxy.py`, salinan mandiri logika ANGKASA)
| Sumber | Endpoint | Catatan |
|---|---|---|
| **Flightradar24** (utama) | `https://data-cloud.flightradar24.com/zones/fcgi/feed.js?bounds=N,S,W,E` | Feed publik FR24; butuh header browser (UA + Referer). Rute sudah ter-join. Termasuk MLAT/satelit/estimasi. **Tidak resmi — ToS FR24 §2.3 melarang akses programatik di luar API berbayar; dipakai untuk pemakaian pribadi.** Cache 10 detik. |
| **OpenSky Network** | `https://opensky-network.org/api/states/all` | Anonim: 400 kredit/hari. Akun gratis (OAuth2) memberi 4.000 kredit/hari — pendaftaran terserah pemilik. Cache 900 detik. |
| **adsb.fi** | `https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/250` | Grid ≤ 16 titik × radius 250 nm; dilewati saat viewport sangat lebar. Cache 45 detik. |
| **adsb.lol** | `https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/250` | Hanya viewport kecil; kuota 500 req/hari/IP. Cache 90 detik. |
| **Bandara OurAirports** | `https://davidmegginson.github.io/ourairports-data/airports.csv` | Disaring: Indonesia, large + medium = 82 bandara. Cache 24 jam. |

### 3.3 Dedupe & gerakan mulus
- Dedupe by ICAO24 hex; posisi paling segar menang.
- **Tidak ada WebSocket di sumber gratis mana pun** (FR24 sendiri melakukan polling
  ~8 detik). Gerakan mulus = **dead-reckoning**: poll tiap 15 detik, marker
  diekstrapolasi tiap 1 detik sepanjang track dengan ground speed, maks 60 detik
  dari timestamp data.
- Kategori: komersial / umum & pribadi / helikopter (regex kode tipe) / di darat.
  Warna ketinggian: >25.000 ft kuning, 10–25.000 ft teal, <10.000 ft hijau, di darat abu.
- Detail: garis rute + progress bar ("% perjalanan · sisa ±km") via lookup IATA
  OurAirports, mode "Ikuti" (follow).

---

### 3.4 Bus — klien MitraDarat FMS (Ditjen Hubdat, Kemenhub)

| Endpoint | Proxy ke | Isi |
|---|---|---|
| `GET /api/bus/services` | NUSANTARA proxy :8094 | Layanan 4 service non-AKAP: BRT Nusantara (17), Teman Bus (7), KSPN (15), Perintis (32) — tiap layanan: `code`, `name`, `city`/`bptd`, `koridor_count`, `timezone` (detail bentuk respons: §10) |
| `GET /api/bus/koridor?service=brt\|tbs\|kspn\|perintis&code=...` | NUSANTARA proxy :8094 | Daftar koridor untuk satu layanan |
| `GET /api/bus/live?service=...&code=...&koridor=...` | NUSANTARA proxy :8094 | Posisi live bus di layanan/koridor itu (tanpa `bbox` — penyaringan viewport dilakukan frontend secara lokal) |
| `GET /api/bus/akap?bbox=...&q=...` | NUSANTARA proxy :8094 | Posisi live bus AKAP (tanpa koridor); `q` = cari plat/nama |
| `GET /api/bus/stream?service=...&code=...&koridor=...` atau `?service=akap&bbox=...` | NUSANTARA proxy :8094 | **SSE (v1.5.0):** stream posisi live — snapshot tiap 12 detik + heartbeat 6 detik (detail: §10.7) |

- **Layanan:** BRT Nusantara (17 layanan, mis. Trans Semarang TSMG, 19 koridor),
  Teman Bus (7), KSPN (15), Perintis (32), AKAP (±1.484 bus live, tanpa koridor).
- **Koreksi koordinat (penting):** API mentah BRT & Teman Bus lat/lon-nya
  **tertukar** (longitude berisi −7.x, latitude berisi 110.x) — backend sudah
  menukar balik sebelum mengirim ke browser, jadi frontend memakai `lat`/`lon`
  apa adanya. Jangan "memperbaiki" lagi di frontend.
- **Tampilan:** layer default OFF; pilih layanan → pilih layanan/koridor
  (default BRT / Trans Semarang / koridor 1, AKAP tanpa koridor); gerak
  mulus sejak v1.5.0 (streaming SSE + lerp ~2 detik + dead-reckoning dari
  kecepatan/arah, lihat §10.7); cap 2.000 marker (ikon bus SVG berputar
  sesuai arah untuk 300 pertama, titik canvas selebihnya);
  warna beda per layanan (BRT merah, Teman Bus teal, KSPN biru, Perintis
  oranye, AKAP ungu); detail: plat, layanan, koridor/rute, kecepatan, arah,
  koordinat lat/lon, update terakhir, sumber "MitraDarat FMS".
- **Kosong itu normal:** "Data Not Found" / array kosong berarti tidak ada bus
  live di koridor itu saat dicek — halaman menampilkan pesan ramah, bukan error.
- **Pencarian:** plat/nama bus yang sedang dimuat dicari lokal; plat AKAP
  dicari ke backend lewat `?q=` (min. 3 karakter). Klik hasil pencarian
  menyalakan layer bus bila mati, lalu terbang ke bus + buka detail.
- **Bila backend belum terpasang:** nginx mengembalikan `index.html` untuk
  `/api/bus/*` (bukan JSON) — frontend mendeteksi itu dan menampilkan
  "Layanan bus belum tersambung — backend masih disiapkan" tanpa merusak
  layer lain. Catatan deploy: nginx butuh `location /api/bus` ke :8094
  (lihat `default.conf`) supaya endpoint ini tidak jatuh ke `try_files`.

## 4. Komoditas — port dari KOMODITAS (https://komoditas.i-o.my.id)

Repo asal: https://github.com/io-ninja/komiditas (ejaan sesuai repo)
Riset dataset (79 dataset, katalog lengkap): `laporan.md` + `datasets.csv` di
`~/workspace/goals/data-komoditas-indonesia-berkoordinat-hermes/files/`

### 4.1 Layer poligon — ArcGIS REST, query per viewport
Semua layer di-query langsung dari browser ke layanan ArcGIS resmi (terbuka, tanpa API
key), dengan cap 1.000 fitur/request, `AbortController` saat peta bergerak, dan
min-zoom gating (peta harus cukup dekat sebelum layer dimuat — ada tombol kuning
"ketuk untuk perbesar" yang memanggil `flyTo` ke zoom minimum layer).

| Layer | Layanan | Endpoint query | Fitur | Min zoom |
|---|---|---|---|---|
| Sawit | Kementan Geoportal | `https://geoportal.pertanian.go.id/arcgis/rest/services/Hosted/IGT_Sawit_2023/FeatureServer/0/query` | 212.250 | 10 |
| PITTI Perkebunan | BIG Satu Peta | `https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/PERENCANAAN_RUANG/MapServer/99/query` | 14.281 | 9 |
| IUP Tambang | BIG Satu Peta | `https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/PERIZINAN_DAN_PERTANAHAN/MapServer/4/query` | 4.608 | 8 |
| Perikanan Budidaya | BIG Satu Peta | `https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/51/query` | 48.307 | 10 |
| Lahan Baku Sawah | BIG Satu Peta | `https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/36/query` | 1.242.551 | 12 |

- **PITTI hanya mencakup Kalimantan Tengah** (bukan seluruh Indonesia).
- **Sawit:** Kementan Geoportal hanya menerbitkan edisi IGT Sawit 2023 (+ varian
  Kalteng 2023) — **tidak ada edisi 2024–2026**. Tutupan sawit 2025/2026 yang benar
  hanya bisa didapat lewat klasifikasi citra satelit (Sentinel-2/Landsat via Colab)
  — jalur itu belum dikerjakan.
- Detail layer di halaman "Sumber Data" menautkan langsung ke halaman layanan
  ArcGIS di atas (bukan sekadar nama).

### 4.2 Layer titik — embedded (`__KOM_B64__`, statis)
| Layer | Sumber | Titik | Halaman layanan |
|---|---|---|---|
| Pasar & Harga | WFP Food Prices via HDX (harga 8 bahan pokok, data s.d. 15 Nov 2026) | 223 pasar (222 ber-harga) | https://data.humdata.org/dataset/wfp-food-prices-for-indonesia |
| Mineral Logam | BIG Satu Peta | 2.509 | https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/24 |
| Pelabuhan Perikanan | BIG Satu Peta | 538 | https://kspservices.big.go.id/satupeta/rest/services/PUBLIK/SARANA_PRASARANA/MapServer/0 |

### 4.3 GeoJSON mentah (unduhan terpisah)
Delapan file GeoJSON hasil riset komoditas (poligon + titik, 201 MB total) tersedia
sebagai ZIP di Google Drive:
[komoditas-geojson.zip](https://drive.google.com/file/d/1urJpM7v7Vxkvr82j0f9V9BZXTpUFdZJV/view?usp=drivesdk)
— dipakai untuk analisis di luar peta (QGIS/dll), bukan oleh halaman NUSANTARA
(halaman memakai payload ter-embed + query ArcGIS langsung).

---

## 5. Tempat
| Layer | Sumber | Jumlah | Cara ambil |
|---|---|---|---|
| Stasiun | Dataset GAPEKA (sama seperti kereta) | 995 | Embedded |
| Pelabuhan | BMKG via proxy SEGARA | 676 | `GET /api/ports` |
| Bandara | OurAirports via proxy ANGKASA | 82 | `GET /api/airports` |

---

## 6. Frontend — modul di dalam `template.html`

### Core
Inisialisasi peta (Leaflet, canvas renderer, tile OSM, zoom di kanan bawah), helper
bersama (`distKm`, `fmtHM`, jam WIB), cangkang panel detail (`openDetail` /
`closeDetail`), state layer (`LAYERS = {train, ship, plane}`), legenda kontekstual
(`renderLegend()` — hanya menampilkan keluarga layer yang sedang menyala).

### Kereta (port SEPOOR)
- `loadTrainData()` — decode payload, bangun segmen per kereta dengan jarak
  kumulatif sepanjang polyline rute.
- `posAt(tr, t)` — posisi pada waktu *t* (sebelum / berhenti / berjalan /
  sudah tiba; kereta malam wrap lewat tengah malam).
- `refreshTrains()` — circle marker, override GPS live bila feed < 5 menit, hitungan header.
- `connectWS()` — lihat §1.2.
- Kontrol waktu: scrubber (0–1439 menit), "Sekarang", mode putar (1 menit per 2 detik).
- Detail: tabel jadwal + garis rute + titik stasiun.

### Kapal (klien SEGARA)
- `loadShips()` — fetch bbox dari `/api/ships`; auto-refresh 60 detik selama layer menyala.
- `renderShips()` — panah divIcon berputar sesuai COG (cap 800) + titik canvas selebihnya; 9 filter jenis + hitungan.
- Detail: nama, MMSI, bendera, SOG/COG, tujuan, rute/status PELNI, sumber.

### Pesawat (klien ANGKASA)
- `loadPlanes()` — fetch `/api/planes`; poll 15 detik selama layer menyala.
- `extrapolate(p, now)` — dead-reckoning sepanjang track dengan ground speed, cap 60 detik dari timestamp data; ticker 1 detik menggerakkan marker (lihat §3.3).
- Detail: garis rute + progress bar (% + km sisa), mode "Ikuti".

### Bus (klien MitraDarat FMS)
- `loadBusServices()` → `loadBusLayanan()` → `loadBusKoridor()` → `loadBuses()`
  (AKAP langsung `loadBuses()` tanpa layanan/koridor); poll 30 detik + tiap
  `moveend` (bbox viewport); cap 2.000 marker, ikon 300 pertama.
- `busJSON()` menolak respons bukan-JSON (fallback `index.html` nginx bila
  backend belum terpasang) supaya layer bus gagal dengan pesan ramah, bukan
  merusak halaman. Normalisasi bentuk respons ditoleransi (`buses`/`positions`/
  `data`/`live`, `lat`/`latitude`, `heading`/`direct`).
- Detail: plat, layanan, koridor/rute, kecepatan, arah, update terakhir,
  sumber "MitraDarat FMS". Pencarian plat AKAP via `/api/bus/akap?q=`.

### Komoditas (port KOMODITAS)
- 5 layer poligon ArcGIS per viewport (lihat §4.1); 3 layer titik embedded (lihat §4.2).
- Tombol "Semua Nyala / Semua Mati" untuk komoditas; legenda komoditas ikut
  `renderLegend()`.

### Pencarian & daftar
Satu kolom pencarian untuk kereta, kapal, pesawat, stasiun, pelabuhan, bandara,
pasar. Daftar "DI AREA INI" mengelompokkan kendaraan aktif (25 per jenis);
pesawat diurutkan berdasarkan jarak.

---

## 7. Server side (VPS "uy", 43.159.43.206)
- Container nginx `nusantara` (containerd/nerdctl, `--net host`, restart
  unless-stopped, port **8084**), bind-mount `index.html` + `default.conf`
  (lihat `default.conf` untuk aturan proxy `/api/*`). `default.conf` memakai
  location per endpoint (bukan `/api/*` umum) — endpoint baru wajib
  ditambahkan di sana, lalu container di-restart (`sudo -n nerdctl restart
  nusantara`), kalau tidak request jatuh ke `try_files` dan disajikan
  `index.html`.
- **Backend sendiri:** `proxy/proxy.py` (Python stdlib saja, tanpa dependensi)
  berjalan sebagai systemd user service `nusantara-proxy` di **127.0.0.1:8094**,
  melayani `/api/ships`, `/api/ports`, `/api/planes`, `/api/airports`,
  `/api/bus/*` (lihat §10), `/health`,
  plus menyajikan `index.html` untuk `/` (dipakai saat jalan lokal).
  Isinya salinan mandiri dari logika proxy SEGARA + ANGKASA — NUSANTARA **tidak
  bergantung** pada proxy SEGARA (:8092) maupun ANGKASA (:8093); kedua aplikasi
  itu tetap jalan sendiri dengan proxy mereka. **Perubahan di proxy SEGARA/ANGKASA
  tidak otomatis masuk ke sini** — sinkronkan manual bila perlu.
- **Backend versi Node:** `server.js` — port 1:1 dari `proxy/proxy.py` ke Node.js
  (tanpa dependensi, Node 18+, pakai fetch bawaan). Untuk jalan lokal bila Python
  tidak tersedia: `node server.js` → http://localhost:8094. **Jaga keduanya
  tetap sinkron** bila logika backend berubah.
- **Alternatif lokal lama:** `run-local.py` — menyajikan frontend di :8084 dan
  meneruskan `/api/*` ke backend (seperti nginx). Bukan lagi jalur utama.
- Cloudflare Tunnel "uy" ingress: `nusantara.i-o.my.id → http://localhost:8084`.

### 7.3 Mode file:// (buka langsung index.html) + CORS
- Frontend memakai konstanta `API_BASE` di `template.html`:
  `location.protocol.startsWith("http") ? "" : "https://nusantara.i-o.my.id"`.
  Disajikan lewat http(s) → jalur relatif (same-origin); dibuka sebagai file →
  URL absolut ke backend publik. **Semua fetch `/api/*` baru wajib memakai
  `${API_BASE}`** — fetch relatif mentah akan gagal dari file://.
- Backend mengirim `Access-Control-Allow-Origin: *` di semua respons `/api/*`
  (dan `/health`), supaya fetch lintas-origin dari halaman file:// diizinkan
  browser. Tanpa kredensial, jadi `*` aman di sini. Terverifikasi live dengan
  `curl -H "Origin: null"`.
- Yang tetap butuh internet saat dibuka sebagai file: tile peta OSM, Leaflet CDN
  (unpkg), poligon ArcGIS, WebSocket GPS kereta, dan `/api/*`. Kereta (simulasi
  jadwal) + titik komoditas bekerja penuh offline dari payload ter-embed.
- Batas yang diketahui: browser tes tanpa internet tidak bisa memverifikasi
  fetch file:// → API publik secara end-to-end; yang terverifikasi: header CORS
  live + kereta tampil (186–188) dari file:// + semua endpoint lewat backend
  lokal.
- Deploy: timpa file di tempat (jangan rename — container bind-mount file tunggal
  dan akan terus menyajikan inode lama), lalu `sudo -n nerdctl restart nusantara`,
  lalu verifikasi string versi live (bukan sekadar HTTP 200):
  `curl -s https://nusantara.i-o.my.id/ | grep -o "NUSANTARA v[0-9.]*"`.
  Catatan: containerd berjalan sebagai root — perintah nerdctl butuh `sudo -n`.

---

## 8. Cara nambah fitur / layer baru

NUSANTARA sengaja dibuat supaya nambah fitur itu urusan copy-paste satu pola, bukan
operasi bedah. Langkah umumnya:

1. **Tentukan jenis datanya.**
   - *Statis / GeoJSON* (mis. titik cuaca, titik SPBU, poligon baru) → embed seperti
     titik komoditas: tambah payload di `build.py`, decode di `loadTrainData()`-style.
   - *Live API* (mis. gempa BMKG, prakiraan cuaca) → tambah fetch seperti
     `loadShips()`/`loadPlanes()`. Kalau sumbernya blokir CORS, tambah endpoint
     di `proxy/proxy.py` (backend NUSANTARA sendiri) lalu teruskan lewat
     `default.conf` sebagai `/api/<baru>`.
2. **Tambah toggle di sidebar** (blok TRANSPORTASI / KOMODITAS / TEMPAT) — satu
   tombol + entri di `LAYERS` + fungsi `toggleLayer`/`togglePlace`.
3. **Tambah fungsi render** — marker (divIcon SVG / circleMarker / canvas dot),
   ikut pola cap ikon yang ada (kapal 800, pesawat 600) supaya peta tidak berat.
4. **Daftarkan di legenda** — tambah keluarga warna di `renderLegend()` + token
   warna di `DESIGN.md` (ikuti keluarga `train-*` / `ship-*` / `alt-*` / `poly-*`).
5. **Tambah ke pencarian** bila objeknya bisa dicari (masukkan ke indeks pencarian
   gabungan) dan ke daftar "DI AREA INI" bila berupa kendaraan/objek bergerak.
6. **Tambah sumbernya ke dokumen ini (§1–§5) + panel "Sumber Data" di halaman**
   — nama sumber sebagai **link** ke endpoint/halaman layanan, bukan sekadar nama.
7. **Build → deploy → verifikasi:** `python3 build.py`, timpa `index.html` di VPS,
   `sudo -n nerdctl restart nusantara`, cek string versi + render mobile 390×844.

Contoh nyata: layer "Gempa BMKG" tinggal fetch
`https://data.bmkg.go.id/DataMKG/TEWS/autogempa.json` (CORS-terbuka, bisa langsung
dari browser), toggle + marker + legenda — tanpa menyentuh layer lain.

---

## 9. Verifikasi
- **2026-12-05 (v1.0):** desktop — 197 kereta + 1.029 pesawat + 6.073 kapal
  bersamaan; detail Whoosh; detail KM Labobar PELNI; poligon sawit di Samarinda;
  pencarian Gambir. Mobile 390×844 — kereta + pesawat bersamaan, drawer,
  layer kapal 9.588.
- **2026-12-05 (v1.1):** header mobile ringkas, tombol tutup drawer sticky,
  legenda kontekstual, chip zoom + ketuk-untuk-perbesar, geser-tutup detail,
  titik kereta ikut zoom, pasar masuk pencarian, komoditas Semua Nyala/Mati.
- **2026-12-07 (standalone):** NUSANTARA lepas dari proxy SEGARA (:8092) dan
  ANGKASA (:8093) — backend sendiri `proxy/proxy.py` di :8094 (salinan mandiri
  logika kapal + pesawat), service `nusantara-proxy`, `default.conf` dialihkan
  ke :8094. Verifikasi live: `/api/ships` (KM Gunung Dempo PELNI), `/api/planes`
  (FR24/OpenSky), `/api/ports`, `/api/airports` — semua lewat :8094. Frontend
  tidak berubah (tetap v1.2).
- **2026-12-07 (jalan lokal):** `proxy/proxy.py` juga menyajikan `index.html`
  (rute `/`), jadi jalan lokal cukup 1 perintah (`python3 proxy/proxy.py` →
  http://localhost:8094). Alternatif: `server.js` (port Node 1:1, tanpa
  dependensi, `node server.js` → :8094) + `run-local.py` (frontend :8084).
  Verifikasi lokal: frontend 200 + `/api/ports` + `/api/airports` + `/api/planes`
  lewat backend.
- **2026-12-07 (buka langsung file://):** `template.html` memakai `API_BASE`
  (relatif saat http(s), absolut ke https://nusantara.i-o.my.id saat file://);
  backend mengirim `Access-Control-Allow-Origin: *` (terverifikasi live dengan
  `Origin: null`). Verifikasi file:// di Chromium: kereta tampil 186–188 dari
  payload ter-embed; fetch API publik tidak bisa diuji end-to-end dari browser
  tes (tanpa internet) — yang terverifikasi adalah header CORS + logika API_BASE.

## 10. Bus — MitraDarat FMS GPS (Ditjen Hubdat / Kemenhub)

Backend (2026-12-08); layer peta + pencarian bus di frontend v1.4.0 (2026-12-08, lihat §3.4).

### 10.1 Sumber & auth
- **API:** MitraDarat FMS, `https://mitradarat-fms.dephub.go.id/api/data-integration-service/gps/v1/`
  — API internal/partner, dibagikan pemilik sebagai curl + Postman collection
  (`Open_API_-_Layanan_GPS_Mitradarat.postman_collection.json`); **tidak ada
  dokumentasi publik**. Collection tidak pernah disalin ke VPS/repo.
- **Auth:** `POST .../api/auth-service/auth/open/getToken`, form
  `email`+`password` → `{data:{type_token:"Bearer", token:JWT, expires_in:
  "DD-MM-YYYY HH:MM:SS"}}`. **Token berlaku 2 jam 24 menit (8.640 detik),
  bukan 24 jam.** Proxy me-refresh ~10 menit sebelum kedaluwarsa (token cache
  thread-safe, `fms_token()` di `proxy/proxy.py`).
- **IP allowlist:** FMS menolak IP yang belum terdaftar (401 "IP not allowed").
  IP VPS `43.159.43.206` **sudah di-whitelist** untuk akun ini (terverifikasi
  2026-12-08 14:17 WIB).
- **Kredensial:** hanya dari env `FMS_EMAIL` / `FMS_PASSWORD`, disimpan di
  file `.env` mode 600 di `~/apps/nusantara/` (VPS), dimuat service systemd
  via `EnvironmentFile`. Token JWT dipakai in-memory saja — **tidak pernah
  dicetak, di-log, atau disimpan**.

### 10.2 Endpoint yang disajikan proxy (`proxy/proxy.py` dan `server.js` — keduanya menyajikan permukaan yang sama; `server.js` port Node tanpa dependensi, paritas bus sejak 2026-12-08)
| Endpoint | Isi | Cache |
|---|---|---|
| `GET /api/bus/services` | Daftar layanan keempat service: BRT Nusantara (17), Teman Bus (7), KSPN (15), Perintis (32) — tiap layanan: `code`, `name`, `city`/`bptd`, `koridor_count`, `timezone` | 1 jam |
| `GET /api/bus/koridor?service=brt\|tbs\|kspn\|perintis&code=...` | Koridor/trayek satu layanan: `koridor`, `rute`, `origin`, `toward`, `color`, `jam_operasional`, `is_operasional` | 1 jam |
| `GET /api/bus/live?service=...&code=...&koridor=...` | Posisi live satu koridor, sudah dinormalisasi | 30 dtk |
| `GET /api/bus/akap?bbox=S,W,N,E&q=...` | Semua bus AKAP live (1.485 saat dites 2026-12-08, semua `jenis: "AKAP"`, tanpa field PO); `bbox` + `q` (cari plat/label/jenis/PO) opsional | 45 dtk |
| `GET /api/bus/stream?service=...&code=...&koridor=...` atau `?service=akap&bbox=...` | SSE bus live (v1.5.0, diperbaiki v1.6.0): snapshot tiap 12 dtk + heartbeat 6 dtk, dari cache di atas (detail: §10.7) | 12 dtk |
| `GET /api/bus/koridor/route?service=...&code=...&koridor=...` | Jalur koridor + halte, non-AKAP (v1.6.0): `{polyline:[[lat,lon]...], stops:[{name,lat,lon}], source, note}` — sumber MOTIS GTFS atau OSRM + halte MOTIS (detail: §10.8); AKAP → HTTP 400 | 24 jam |
| `GET /health` | Tambahan field `bus`: `{"ok": true, "services": {brt, tbs, kspn, perintis}}` atau `{"ok": false, "error": ...}` | — |

Semua posisi dinormalisasi ke `{id, label, bus, plate, service, layanan,
koridor, rute, jenis, jenis_label, po, lat, lon, speed, heading,
last_update}`. `jenis` diteruskan dari FMS (AKAP/KSPN) dengan
`jenis_label` bahasa sederhana; `po` hanya terisi bila FMS suatu saat
mengirim field PO/perusahaan/operator — dump raw AKAP 2026-12-08
(1.485 bus, semua `jenis: "AKAP"`) tidak punya field itu, jadi `po: null`
dan panel menampilkan "Tidak tersedia dari FMS". Error upstream → HTTP
502; parameter tidak lengkap/salah → HTTP 400.

### 10.3 BUG UPSTREAM — lat/lon tertukar di BRT & Teman Bus (wajib dibaca)
Di `lastPositionBRT` dan `lastPositionTBS`, field `latitude`/`longitude`
**tertukar**: `longitude` berisi -7.x, `latitude` berisi 110.x. AKAP sudah
benar. Proxy memperbaikinya di `fms_fix_latlon()`: tukar bila lat berlabel di
luar [-11, 6] atau lon berlabel di luar [95, 141] (batas Indonesia); koordinat
yang sudah benar lolos tanpa perubahan; yang tetap di luar batas dibuang.
Terverifikasi live: bus Trans Semarang (TSMG koridor 1) mendarat dekat
Semarang (-7,0, 110,4), bukan di laut/samudra.

### 10.4 "Data Not Found" = kosong, bukan error
Bila satu koridor tidak punya bus live, FMS menjawab `data: null` ("Data Not
Found"). Proxy mengembalikan daftar kosong + `note` ramah — contoh nyata:
KSPN `MDN-Medan` koridor `ID-SU-K01` dan Perintis `BNA-Banda Aceh` koridor
`ID-AC-P03` (dites 2026-12-08, keduanya kosong; dicek ulang 2026-12-08
14:52 WIB — tetap kosong, lihat §10.6).

### 10.5 Contoh hitung live (dites 2026-12-08 14:17–14:18 WIB, dari VPS)
- BRT `TSMG` koridor `1` → 26 bus live; Teman Bus `TBBS` koridor `K1BM` → 13 bus.
- AKAP → 1.484 bus live; contoh: plat `B 7298 FAB`, lat -6,711645, lon
  106,815191, speed 92, update 14:18:49.
- Skema posisi BRT/TBS: `{bus, longitude, latitude, last_update, direct,
  speed}`; AKAP: `{jenis, plate_number, latitude, longitude, last_update,
  direct, speed}`. Amplop: `{status: 1, message: "Success", data: [...]}`.

### 10.6 Spot-check KSPN / Perintis (2026-12-08 14:52 WIB, lewat backend live)
Di luar jam sepi: dicek dalam jam operasional (KSPN 06:00–20:00, Perintis
07:00–18:00) dan tetap **tidak ada bus live** — KSPN `MDN-Medan` koridor
`ID-SU-K01/K02/K03/K04` (0 bus semua), Perintis `BNA-Banda Aceh`
`ID-AC-P03/P04/P05` (0 bus semua). Beberapa layanan mengembalikan **0 koridor**
— KSPN `PAD-Padang` dan `PBR-Pekanbaru`, Perintis `MDN-Medan` dan `PAD-Padang`
— dicek dua kali, konsisten. Artinya bukan integrasi yang rusak (BRT/Teman
Bus/AKAP lewat klien yang sama jalan normal, dan daftar koridornya
terkirim): upstream FMS saat ini tidak menerima posisi GPS live untuk
layanan-layanan itu. Jangan simpulkan layanannya mati — cek lagi di jam
sibuk / hari lain sebelum menyimpulkan. Catatan: pada percobaan pertama
beberapa panggilan sempat putus ("Remote end closed connection without
response") dan berhasil saat diulang — backend sempat tidak stabil sesaat,
bukan pola yang menetap.

### 10.7 Streaming GPS bus — SSE (v1.5.0, 2026-12-08)

FMS hanya menyediakan polling (`lastPosition`) — tidak ada websocket dari
sumber. "Streaming" di sini dibangun di atas polling, di sisi backend:

- **Endpoint:** `GET /api/bus/stream?service=brt|tbs|kspn|perintis&code=...&koridor=...`
  atau `GET /api/bus/stream?service=akap&bbox=S,W,N,E` — `Content-Type:
  text/event-stream`. Event `buses` membawa payload yang sama persis dengan
  `/api/bus/live` / `/api/bus/akap` (posisi sudah dinormalisasi + lat/lon
  sudah dikoreksi, §10.3); event `error` membawa `{"error": "..."}` bila
  snapshot sesaat gagal (stream tetap hidup, coba lagi di tick berikut).
- **Interval:** snapshot pertama langsung saat koneksi dibuka, lalu tiap
  **12 detik**; komentar heartbeat (`: heartbeat`) tiap **6 detik** di
  sela snapshot. Snapshot diambil dari cache live backend yang sudah ada
  (`fms_live` 30 dtk / `fms_akap` 45 dtk) — koneksi SSE **tidak pernah
  memukul FMS langsung**, jadi banyak klien tidak menambah beban upstream.
- **Frontend** (`template.html`, fungsi `startBusStream` /
  `applyBusSnapshot` / `busTick`): EventSource dibuka saat layer Bus
  menyala, dengan URL sesuai layanan/koridor (AKAP: bbox viewport saat ini;
  peta digeser → stream AKAP di-restart dengan bbox baru). Marker
  dipertahankan per id (tidak dihancurkan/dibuat ulang): tiap snapshot
  menyimpan state dead-reckoning (v1.6.1: posisi feed + jangkar
  `last_update` + offset koreksi meluruh 3 detik); tick `setInterval`
  250 ms menggerakkan marker ke posisi tampil fungsi wall-clock
  (dead-reckoning `speed` + `heading`, cap 120 detik). Ikon bus diputar
  mengikuti heading tiap tick. Bila tidak ada
  event 10 detik setelah dibuka (mis. nginx mengembalikan HTML karena
  rute stream belum terpasang), stream ditutup dan polling 30 detik
  mengambil alih; watchdog mematikan stream yang macet >45 detik.
  Stream dijeda saat tab hidden (`visibilitychange`) / layer mati.
- **Perbaikan v1.6.0 — akar defek "marker diam lalu loncat" (verifikasi
  browser 2026-12-08 15:03–15:08):** backend mengirim snapshot tiap 12
  detik dari cache 30 detik, sementara FMS memperbarui tiap bus hanya
  tiap beberapa menit — sebagian besar snapshot **identik** (posisi,
  kecepatan, arah, `last_update` sama persis; terbukti via curl: 0 dari
  27 bus TSMG/1 bergerak dalam 15 detik). `applyBusSnapshot` v1.5.0
  tanpa syarat me-reset animasi dari posisi tampil ke posisi snapshot,
  sehingga tiap snapshot identik menarik marker kembali ke titik lama
  dan membatalkan dead-reckoning yang sedang berjalan — gerak bersih
  ≈ 0, marker tampak diam lalu loncat saat FMS akhirnya update. v1.6.0:
  snapshot identik (`last_update` sama + posisi dalam ~5,5 m) **tidak**
  me-reset animasi — hanya speed/heading/stale animasi yang berjalan
  yang diperbarui. Dua perbaikan data di paket yang sama: (a) heading
  **dibekukan** bila kecepatan <5 km/j (arah GPS berisik saat bus
  berhenti — contoh nyata K1 05: 296° → 7° saat speed 0); (b) bus
  dengan `last_update` >10 menit ditandai `stale`: ikon abu-abu redup,
  panel detail menambah catatan "data lama", dan **tidak di-dead-reckon**
  (ditahan di posisi terakhir yang diketahui). Ketahanan loop: `busTick`
  dibungkus try/catch + finally yang selalu menjadwalkan ulang
  `requestAnimationFrame` (satu throw dulu mematikan loop selamanya),
  ditambah watchdog 1 detik yang menghidupkan ulang loop bila
  `busRaf == null` saat layer menyala. Diverifikasi dengan harness Node
  (matematika lerp/DR, snapshot identik tidak snap-back, heading beku,
  bus basi ditahan, loop selamat dari throw) — **verifikasi gerakan di
  browser nyata tetap harus dilakukan** (parent).
- **Perbaikan v1.6.1 — cek browser nyata v1.6.0 GAGAL (2026-12-08
  15:35–15:44 WIB, TSMG/1):** jalur + 49 halte tampil, tapi marker +
  panel diam total di antara update feed lalu loncat (K1 07 47 km/j
  pixel-identik antar sampel). Akar di jalur browser nyata, dua lapis:
  (1) tick animasi hanya `requestAnimationFrame` — rAF berhenti total
  saat halaman tidak dirender/di-occlude/throttled, beda dengan pesawat
  yang memakai `setInterval` 1 detik + `extrapolate()` dari timestamp
  feed dan terbukti jalan di aplikasi yang sama; harness Node tidak
  bisa menangkap ini. (2) Dead-reckoning dijangkar ke waktu snapshot
  DITERIMA dengan cap 60 detik, padahal feed per bus update ~30–60
  detik + cache backend 30 detik — marker membeku sebelum feed berikut
  tiba. v1.6.1: tick `setInterval` 250 ms; posisi tampil fungsi murni
  wall-clock (`busDisplayPos`): posisi feed + dead-reckoning dari
  `last_update` feed (cap 120 detik; stale >10 menit tetap diam,
  heading beku <5 km/j tetap) + offset koreksi dari posisi tampil lama
  yang meluruh 3 detik (snapshot identik tetap tidak me-reset apa pun;
  koreksi >~2 km dibuang). Ikon marker tidak lagi dibuat ulang tiap
  snapshot (`setIcon` hanya bila warna/ukuran/stale berubah). Panel
  detail menampilkan **"Koordinat tampil (bergerak)"** diperbarui tiap
  tick, terpisah dari "Koordinat GPS terakhir" + `last_update` — sinyal
  objektif untuk cek browser: koordinat tampil harus berubah di antara
  update feed untuk bus berkecepatan >0. Halte: radius 7 +
  popup nama saat klik + tooltip saat hover. Memilih layanan/koridor
  menerbangkan peta ke bounds polyline koridor (`flyToBounds`).
- **nginx** (`default.conf`): `location = /api/bus/stream` (exact match,
  menang atas prefix `/api/bus`) dengan `proxy_buffering off`,
  `proxy_cache off`, `proxy_read_timeout 3600s`, HTTP/1.1 + `Connection:
  ""`. Tanpa ini SSE tertahan buffer nginx dan koneksi diputus tiap 60
  detik. Satu koneksi SSE = satu thread Python (`ThreadingHTTPServer`) /
  satu interval Node — tutup dari frontend saat tidak dipakai.
- **Paritas:** `server.js` menyajikan endpoint SSE yang sama
  (`/api/bus/stream`, interval dan bentuk event identik) untuk jalan lokal
  tanpa Python.
- **Terverifikasi live 2026-12-08 ~15:00 WIB:** Python dan Node di VPS
  (port tes :8099) sama-sama mengirim 2 event `buses` + 1 heartbeat dalam
  15 detik (TSMG koridor 1: 27 bus, contoh K1 05 di -6,98, 110,41);
  stream AKAP berbbox mengembalikan bus di dalam bbox; lewat situs live
  + nginx (`https://nusantara.i-o.my.id/api/bus/stream?...`) event
  pertama tiba langsung (buffering off terbukti).

### 10.8 Jalur koridor + halte (v1.6.0, 2026-12-08)

FMS **tidak** memberi geometri jalur maupun halte — endpoint koridor hanya
mengembalikan teks (`koridor`, `rute`, `origin`, `toward`, `color`,
`jam_operasional`, `is_operasional`). Jalur harus dicari di tempat lain:

- **Endpoint:** `GET /api/bus/koridor/route?service=brt|tbs|kspn|perintis&code=...&koridor=...`
  → `{service, code, koridor, rute, origin, toward, color, polyline: [[lat, lon]...],
  stops: [{name, lat, lon, stopId}], source, note, ts}`. Cache 24 jam
  (`fms:route:...`). AKAP → HTTP 400 (tidak punya trayek tetap — hanya
  marker bergerak, tanpa garis). Koridor tidak ditemukan / terminal tidak
  ketemu → HTTP 200 dengan `polyline: []`, `stops: []`, `source: "none"` +
  `note` penjelasan (bukan error, supaya frontend tidak jatuh).
- **Prioritas sumber.** (a) **MOTIS GTFS** (milik Asca, `https://gtmt.nginovasi.id`,
  Basic auth dari env `MOTIS_API_BASE` / `MOTIS_USER` / `MOTIS_PASS` —
  kredensial hanya di `.env` mode 600 di VPS, tidak pernah dicetak/di-log):
  geocode `origin` + `toward` via `/api/v1/geocode`, rencanakan rute via
  `/api/v6/plan`, ambil geometri leg BUS (`legGeometry.points`, polyline
  Google precision 6) + halte dari `from` / `intermediateStops` / `to`.
  (b) Bila MOTIS tidak punya rute GTFS: **OSRM publik**
  (`router.project-osrm.org`, rute jalan raya driving) untuk garis +
  halte dari MOTIS `/api/v6/map/stops` di bbox garis (±0,03°), yang
  berjarak ≤200 m dari garis (≤100 m bila tanpa mode BUS), dedup maks 60.
  Catatan `note` selalu jujur soal sumber: jalur OSRM diberi label
  "Jalur = rute jalan raya (perkiraan), bukan trayek resmi." — **bukan
  trayek resmi**, jangan diklaim sebaliknya. GPS trail bus live **tidak**
  dipakai sebagai garis (mulai kosong, hanya akan jadi pelengkap).
- **Pencocokan terminal (`_pick_terminal` / `pickTerminal`) — perangkap
  nyata, diperbaiki 2026-12-08:** skor awal memakai kata pertama nama
  ("terminal") + STOP+BUS, sehingga `TERMINAL PASAR PON` (Banyumas)
  salah cocok ke `Terminal Banyumanik - Transit 2` (Semarang) dan
  `TERMINAL AJIBARANG` ke `Terminal Bunder` (Gresik) — lalu MOTIS
  merencanakan rute **Trans Semarang Kor-2 yang salah** untuk koridor
  Teman Bus Banyumas K1BM. Perbaikan: (1) kata generik (`terminal`,
  `halte`, `stasiun`, `shelter`, `pool`, `tipe`) dibuang — kandidat
  wajib mengandung minimal satu **kata pembeda** nama (mis. `pasar`,
  `pon`); (2) **jangkar kota**: kota layanan di-geocode sekali
  (mis. `BANYUMAS`) dan kandidat ≤100 km dari jangkar dapat +3,
  >200 km dapat −5; (3) varian query ditambah frasa pembeda tanpa
  kota ("pasar pon"). Setelah perbaikan: K1BM benar memilih Halte
  Pasar Pon (-7,4236, 109,2210) + Terminal Ajibarang (-7,4166,
  109,0776) → MOTIS tidak punya rute GTFS Banyumas → fallback OSRM.
- **Hasil per layanan (dites live dari VPS, 2026-12-08 ~15:30 WIB):**

  | Koridor | Sumber | Polyline | Halte | Catatan |
  |---|---|---|---|---|
  | BRT TSMG/1 (Mangkang–Penggaron) | `motis-gtfs` | 49 titik | 49 | Jalur trayek resmi (Trans Semarang Kor-1); Terminal Mangkang → Texmaco → Irigasi 1 → Pasar Mangkang 2 … |
  | Teman Bus TBBS/K1BM (Pasar Pon–Ajibarang) | `osrm` | 356 titik | 1 | Rute jalan raya (perkiraan); hanya Halte Pasar Pon yang ketemu ≤200 m dari garis — cakupan halte OSM Banyumas tipis |
  | KSPN MDN/ID-SU-K01 (Silangit–Medan) | `osrm` | 7.183 titik | 5 | Rute jalan raya (perkiraan); halte: Sei Rampah, HALTE STASIUN KERETA API, HALTE SIMPANG PAHLAWAN 2, … |
  | Perintis BNA/ID-AC-P03 | `none` | 0 | 0 | "Koridor tidak ditemukan" — FMS saat dites mengembalikan **0 koridor** untuk Perintis BNA (konsisten dengan §10.6: layanan ini sedang tidak mengirim data koridor) |

- **Frontend** (`template.html`): `loadBusRoute()` dipanggil dari
  `busSourceChanged()` (ganti layanan/koridor) — mengambil rute sekali per
  koridor (`busRouteKey`), menggambar casing gelap (weight 7) + garis
  warna koridor (weight 4, keduanya `interactive:false`) + halte sebagai
  marker DOM `divIcon` lingkaran putih (tooltip nama saat hover, klik →
  popup nama + panel detail halte via `showBusStop()`; `zIndexOffset`
  negatif supaya ikon bus tetap di atas halte). **Jangan kembalikan
  halte ke `circleMarker` canvas (pelajaran v1.6.2):** peta ini punya
  dua canvas full-map bertumpuk di overlayPane — renderer default
  (kereta, garis jalur, halte lama) dan `dotRenderer` (titik
  pesawat/kapal/kopdes) yang terpasang belakangan di atasnya. Leaflet
  mengikat `_onClick`/`_onMouseMove` canvas ke elemen canvas-nya, jadi
  hanya canvas paling atas yang menerima klik/hover; halte di canvas
  bawah tidak pernah menerima event (cek browser v1.6.0/v1.6.1: klik
  persis di lingkaran putih = tidak ada popup/tooltip/panel). Marker
  DOM hidup di markerPane di atas kedua canvas — jalur yang sama dengan
  ikon bus, yang kliknya terbukti jalan. Garis koridor sendiri digambar
  renderer SVG di pane khusus `busRoutePane` (z 450, di atas canvas
  overlay, di bawah markerPane) supaya klik garis memunculkan
  popup/panel nama koridor/rute (`showBusRoute()`) tanpa tertutup canvas
  titik; casing-nya tetap `interactive:false`. Sumber route kosong
  (`source:"none"`) dan AKAP menampilkan catatan jujur di sidebar
  ("Jalur koridor belum tersedia — …" / "AKAP tidak punya
  koridor/jalur tetap …"), dan kegagalan fetch me-reset `busRouteKey`
  supaya bisa dicoba lagi. Garis
  hidup di `busRouteLayer` terpisah: ditambah saat layer Bus menyala,
  dibersihkan saat ganti koridor / ganti ke AKAP / layer dimatikan.
  Catatan sumber ditampilkan di `#busRouteNote` di bawah pemilih koridor.
  Tidak ada binding `.item` global baru — perbaikan klik pencarian
  v1.3.2 tidak tersentuh.
- **Paritas:** `server.js` memuat logika yang sama (`motisPlanBus`,
  `osrmRoute`, `fmsKoridorRoute`, endpoint yang sama) untuk jalan lokal.
- **Perbaikan v1.6.3 (2026-12-08 sore, laporan Asca "selain AKAP ga
  bener"):** pemindaian 254 koridor non-AKAP menunjukkan koordinat bus
  BRT/Teman Bus benar di kotanya, KSPN mentahnya **sudah benar** (bukan
  tertukar; satu-satunya bus KSPN live saat itu CAB031 Manado
  1,532/124,916), Perintis **0 bus** di semua koridor yang dikembalikan
  FMS — yang salah adalah **jalur koridornya**: Perintis BNA
  ID-AC-P03 (Sinabang–Sibigo, Aceh) tergambar di Kalimantan
  (bbox -0,4..0,14 / 117,24..117,46), TJI 2B mengambil leg GTFS 3A,
  koridor loop asal=tujuan mengambil leg lain. Akar: `city` KSPN/
  Perintis kosong di FMS → jangkar kota kosong; kata "bus" bukan kata
  generik sehingga "Terminal Bus Sinabang" cocok ke kandidat mana pun
  yang mengandung "bus"; leg MOTIS pertama diterima tanpa validasi.
  Perbaikan (proxy + server.js): kota diturunkan dari sufiks kode
  layanan; kata generik diperluas (`bus`, `kota`, `kabupaten`, …);
  kata pembeda wajib cocok sebagai kata utuh; kandidat >600 km dari
  jangkar kota ditolak; origin/toward string koordinat dipakai
  langsung; koridor loop → `source:"none"` jujur; leg MOTIS wajib
  cocok nama rute vs kode koridor dan garisnya ≤3 km dari kedua ujung;
  garis akhir divalidasi ke posisi bus live (≥3 bus, <34% dalam 2,5 km
  dari garis → tidak ditampilkan); cache jalur `fms:route:v2:...`.
  Sekalian: Metro Jabar Trans (`layanan_code` null, koridorTBS menolak
  semua kode) ditandai `available:false`; bus live membawa `rute`;
  id bus unik per layanan/koridor.
