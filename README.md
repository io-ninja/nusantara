# NUSANTARA

Satu peta live Indonesia: kereta, kapal, pesawat, dan lapisan komoditas dalam satu
halaman. Gabungan dari empat aplikasi — **SEPOOR** (kereta), **SEGARA** (kapal),
**ANGKASA** (pesawat), **KOMODITAS** (komoditas) — yang masing-masing tetap hidup
sebagai aplikasi sendiri.

**Live:** https://nusantara.i-o.my.id
**Repo:** https://github.com/io-ninja/nusantara (private)

## Yang terlihat di peta

- **🚂 Kereta** — 3.700 kereta GAPEKA disimulasikan dari jadwal, ditimpa posisi GPS
  live bila tersedia; scrubber waktu + mode putar; jadwal + rute per kereta.
  ([SEPOOR](https://sepoor.i-o.my.id) · [repo](https://github.com/io-ninja/sepoor))
- **🚢 Kapal** — AIS digabung dari tiga sumber, didedupe; 9 filter jenis kapal;
  kapal PELNI lengkap dengan rute. ([SEGARA](https://segara.i-o.my.id) ·
  [repo](https://github.com/io-ninja/segara))
- **✈️ Pesawat** — ADS-B digabung dari empat sumber, didedupe; gerakan mulus
  (dead-reckoning) antar polling; progress rute + mode Ikuti.
  ([ANGKASA](https://angkasa.i-o.my.id) · [repo](https://github.com/io-ninja/angkasa))
- **🌴 Komoditas** — poligon sawit, perkebunan (PITTI), izin tambang, budidaya
  perikanan, dan lahan sawah dari layanan geospasial resmi, plus titik pasar &
  harga, mineral, dan pelabuhan perikanan.
  ([KOMODITAS](https://komoditas.i-o.my.id) · [repo](https://github.com/io-ninja/komiditas))
- **🏠 Koperasi Desa Merah Putih** — 83.308 kopdes se-Indonesia (38 provinsi).
  Titik = posisi desa dari SIMKOPDES (snapshot 13 Agu 2026), bukan lokasi gerai
  — hanya 1.039 titik gerai asli. Layer default mati, min zoom 7, maks 2.000
  marker per area peta; masuk pencarian juga.
- **🚌 Bus** — posisi live BRT Nusantara, Teman Bus, KSPN, Perintis, dan
  AKAP (±1.480 bus AKAP live) dari MitraDarat FMS (Ditjen Hubdat, Kemenhub);
  gerak mulus di peta lewat streaming SSE + dead-reckoning (bukan loncat
  tiap polling). Layer default mati; pilih layanan + koridor, detail plat /
  kecepatan / arah / koordinat + sumber MitraDarat FMS.
- **📍 Tempat** — 995 stasiun, 676 pelabuhan BMKG, 82 bandara.
- **🔍 Satu pencarian** untuk kereta, kapal, pesawat, bus (plat/nama),
  stasiun, pelabuhan, bandara, pasar, dan kopdes.

Setiap layer bisa dinyalakan/dimatikan sendiri; layer yang mati tidak mengambil data.
Default: kereta + pesawat menyala.

## Dari mana datanya — ringkas

Detail lengkap (endpoint, parameter, cache, aturan dedupe) ada di
[ARCHITECTURE.md](ARCHITECTURE.md). Ringkasnya:

### Kereta — SEPOOR
- **Jadwal:** dataset GAPEKA 3.700 kereta (di-embed ke halaman).
- **GPS live:** WebSocket `wss://realtime.168railway.com/ws/trains?v=2`
  (posisi agregat per kereta; field `usernames` tidak pernah dibaca).
- **Endpoint REST terkait:** `realtime.168railway.com/api/stations`,
  `realtime.168railway.com/api/active-train-list`,
  `168railway.com/api/web/simulation/trains` dan `/routes`.

### Kapal — SEGARA (via proxy `:8092`, endpoint `/api/ships` + `/api/ports`)
- **MarineTraffic** — `marinetraffic.com/getData/get_data_json_4/z:{z}/X:{x}/Y:{y}/station:0`
  (endpoint internal peta publik; tidak resmi).
- **Open Waters AIS** — `ais.openwaters.io/v1/vessels`.
- **PELNI** — `jadwalkapal.id/api/live/`.
- **Pelabuhan BMKG** — `dataweb.bmkg.go.id/maritim/fisp/multi-api/wilpro_wport_en-id.json`.

### Pesawat — ANGKASA (via proxy `:8093`, endpoint `/api/planes` + `/api/airports`)
- **Flightradar24** — `data-cloud.flightradar24.com/zones/fcgi/feed.js`
  (feed publik; tidak resmi, ToS §2.3).
- **OpenSky Network** — `opensky-network.org/api/states/all` (anonim 400 kredit/hari).
- **adsb.fi** — `opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/250`.
- **adsb.lol** — `api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/250`.
- **Bandara OurAirports** — `davidmegginson.github.io/ourairports-data/airports.csv`.

### Bus — MitraDarat FMS GPS (layer live + streaming SSE)
- **Sumber:** API internal/partner MitraDarat FMS (Ditjen Hubdat/Kemenhub),
  `mitradarat-fms.dephub.go.id/api/data-integration-service/gps/v1/` — tidak
  ada dokumentasi publik; IP VPS sudah di-whitelist. Auth getToken (JWT,
  berlaku 2 jam 24 menit), kredensial hanya dari env di VPS.
- **Endpoint proxy:** `/api/bus/services` (BRT 17, Teman Bus 7, KSPN 15,
  Perintis 32 layanan), `/api/bus/koridor`, `/api/bus/live`, `/api/bus/akap`
  (1.484 bus live saat dites 2026-12-08), plus status bus di `/health`.
- **Streaming (v1.5.0, diperbaiki v1.6.0 + v1.6.1):** `GET /api/bus/stream?service=...&code=...&koridor=...`
  (atau `?service=akap&bbox=...`) — SSE, snapshot posisi tiap 12 detik dari
  cache backend (live 30–45 dtk) + heartbeat 6 detik. Frontend
  menggerakkan marker mulus dengan tick `setInterval` 250 ms (seperti
  pesawat): posisi tampil = fungsi wall-clock dari `last_update` feed +
  dead-reckoning kecepatan/arah (cap 120 detik) + offset koreksi meluruh
  3 detik; polling 30 detik sebagai fallback bila SSE gagal. Cap 2.000
  marker. **v1.6.1:** tick lama `requestAnimationFrame` berhenti saat
  halaman tidak dirender/di-occlude (cek browser nyata v1.6.0: marker
  diam lalu loncat walau harness Node lolos) — diganti interval; panel
  detail kini menampilkan "Koordinat tampil (bergerak)" yang berubah
  tiap tick, terpisah dari koordinat GPS terakhir; halte klik/hover
  menampilkan nama (popup+tooltip); memilih layanan/koridor menerbangkan
  peta ke bounds jalur koridor.
  **v1.6.0 memperbaiki defek v1.5.0** (marker tampak diam lalu loncat karena
  snapshot identik tiap 12 detik selalu me-reset animasi dan membatalkan
  dead-reckoning): snapshot identik kini tidak me-reset animasi; heading
  dibekukan saat kecepatan <5 km/j; bus dengan `last_update` >10 menit
  ditampilkan redup/abu-abu dengan catatan "data lama" dan tidak di-dead-reckon.
- **Jalur koridor + halte (v1.6.0, non-AKAP):** `GET /api/bus/koridor/route?service=...&code=...&koridor=...`
  — FMS tidak memberi geometri/halte, jadi jalur diambil dari MOTIS (GTFS
  bila ada: Trans Semarang koridor 1 = trayek resmi 49 titik + 49 halte)
  atau OSRM (rute jalan raya, perkiraan — Teman Bus Banyumas K1BM, KSPN)
  + halte MOTIS `map/stops` di dekat garis; cache 24 jam. AKAP tidak punya
  trayek tetap: tanpa garis, hanya marker bergerak. Garis digambar warna
  koridor + halte sebagai penanda putih yang bisa diklik. Detail:
  [ARCHITECTURE.md §10.8](ARCHITECTURE.md).
- **Bug upstream yang diperbaiki proxy:** di BRT & Teman Bus, field
  latitude/longitude tertukar — proxy menukar kembali berdasarkan rentang
  Indonesia (lat [-11, 6], lon [95, 141]); AKAP sudah benar. Detail:
  [ARCHITECTURE.md §10](ARCHITECTURE.md).

### Komoditas — ArcGIS REST (query langsung dari browser, tanpa API key)
- **Sawit (Kementan)** — `geoportal.pertanian.go.id/arcgis/rest/services/Hosted/IGT_Sawit_2023/FeatureServer/0/query`
  (hanya edisi 2023 yang diterbitkan; tidak ada 2024–2026).
- **PITTI Perkebunan (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/PERENCANAAN_RUANG/MapServer/99/query`
  (hanya Kalimantan Tengah).
- **IUP Tambang (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/PERIZINAN_DAN_PERTANAHAN/MapServer/4/query`.
- **Perikanan Budidaya (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/51/query`.
- **Lahan Baku Sawah (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/36/query`.
- **Titik Pasar & Harga (WFP via HDX)** — `data.humdata.org/dataset/wfp-food-prices-for-indonesia`.
- **Titik Mineral (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/SUMBER_DAYA_ALAM_DAN_LINGKUNGAN/MapServer/24`.
- **Titik Pelabuhan Perikanan (BIG)** — `kspservices.big.go.id/satupeta/rest/services/PUBLIK/SARANA_PRASARANA/MapServer/0`.

### Koperasi Desa Merah Putih — SIMKOPDES (di-embed, 83.308 titik)
- **Sumber:** snapshot SIMKOPDES 13 Agu 2026 via mirror
  [danylaksono kopdes-report](https://danylaksono.is-a.dev/kopdes-report/data/web/kopdes_points.parquet)
  (CC-BY-4.0), diperkaya titik gerai asli (dashboard/geoportal kabupaten) +
  data operasional RMS simkopdes.com.
- **Label jujur:** titik = posisi desa, bukan lokasi gerai; hanya 1.039 titik
  gerai asli (Jabar 582, Jatim 257, Jateng 186, DIY 14). 427 titik ditandai
  `koordinat_meragukan` (koordinat portal >25 km dari centroid desanya).
- **Render:** layer default mati, min zoom 7, filter viewport + cap 2.000 marker.

### GeoJSON mentah (di luar peta)
Delapan file GeoJSON hasil riset komoditas (201 MB):
[komoditas-geojson.zip](https://drive.google.com/file/d/1urJpM7v7Vxkvr82j0f9V9BZXTpUFdZJV/view?usp=drivesdk)
(Google Drive). Katalog lengkap 79 dataset ada di `laporan.md` / `datasets.csv`
hasil riset komoditas.

## Build & jalan
```bash
python3 build.py   # template.html + dataset ter-embed -> index.html (~4,0 MB)
```
Dataset dibaca dari folder data lokal SEPOOR/KOMODITAS (tidak ada di repo). `index.html`
hasil build ikut di-commit supaya halaman bisa disajikan apa adanya — **halaman yang
jalan tetap single file**.

Jalankan `index.html` secara statis, dengan semua `/api/*` diteruskan ke proxy
NUSANTARA sendiri (`proxy/proxy.py`, port 8094 — lihat `default.conf`). Kereta dan
titik komoditas bekerja penuh dari payload ter-embed; poligon komoditas butuh
internet ke layanan ArcGIS. **Satu repo, satu kesatuan:** frontend + backend
(proxy) + konfigurasi nginx semuanya ada di repo ini — NUSANTARA tidak bergantung
pada repo atau proxy SEPOOR/SEGARA/ANGKASA/KOMODITAS.

## Jalan di lokal (Mac/PC)
**Cara paling gampang — buka langsung file-nya:** double-click `index.html` di
folder hasil unzip. Halaman akan jalan di browser (alamat `file://...`): kereta
+ titik komoditas langsung tampil dari data yang ter-embed, dan kapal/pesawat
diambil dari `https://nusantara.i-o.my.id/api/*` (backend mengizinkan CORS). Yang
dibutuhkan hanya internet — tidak perlu menjalankan server apa pun. Kalau
dibuka lewat `http(s)` (mis. dari situsnya sendiri), halaman otomatis memakai
jalur relatif (same-origin).

**Alternatif — jalankan server lokal** (kalau mau semua data lewat mesin sendiri):
```bash
python3 proxy/proxy.py   # lalu buka http://localhost:8094
# atau, kalau Python tidak jalan:
node server.js           # lalu buka http://localhost:8094 (Node 18+)
```
`server.js` adalah versi Node dari `proxy/proxy.py` — backend + frontend dalam
satu proses, sama persis perilakunya. `run-local.py` adalah alternatif lain
(frontend di :8084, meneruskan `/api/*` ke backend, seperti nginx di VPS).

**Docker** (alternatif deployment server, bukan untuk buka lokal biasa):
```bash
docker compose up -d --build   # nginx :8084 + proxy :8094, host network
docker compose logs -f
```
Compose memakai `network_mode: host` supaya nginx bisa mencapai proxy di
`127.0.0.1:8094` persis seperti `default.conf` sekarang. Ini **alternatif**
dari deployment live (container nginx `nusantara` + service systemd
`nusantara-proxy`) — keduanya memakai port yang sama, jangan jalankan
bersamaan; detailnya ada di `docker-compose.yml`.

**Kenapa sebelumnya tidak bisa buka file langsung?** Browser memblokir halaman
`file://` mengambil data dari `/api/*` (jalur relatif, tidak ada server). Sekarang
halaman memakai URL absolut ke backend publik saat dibuka sebagai file, dan
backend mengirim header `Access-Control-Allow-Origin: *`. Catatan: data kapal
dari MarineTraffic kemungkinan tidak muncul di lokal (endpoint itu hanya bisa
diakses dari IP VPS) — kapal tetap muncul dari Open Waters + PELNI.

## Nambah fitur / layer baru
Gampang — tiap layer punya pola yang sama (toggle → ambil data → gambar marker →
panel detail → legenda). Langkah lengkapnya ada di
[ARCHITECTURE.md §8](ARCHITECTURE.md#8-cara-nambah-fitur--layer-baru):
data statis/GeoJSON tinggal di-embed seperti titik komoditas; API live tinggal
tambah fetch seperti kapal/pesawat (kalau sumbernya blokir CORS, lewatkan proxy
Python yang sudah ada); lalu daftarkan toggle, marker, legenda, dan sumbernya.

## Download
- Source bundle (v1.2, ZIP): [nusantara-source-v1.2.zip](https://drive.google.com/file/d/1ZNL-iY8cL0z-MKp3ZpEhPNAIVoc87iQS/view?usp=drivesdk) (Google Drive)

## Dokumen lain
- [ARCHITECTURE.md](ARCHITECTURE.md) — semua sumber data + endpoint + aliran data + cara nambah fitur.
- [AGENT.md](AGENT.md) — panduan kerja untuk agent (file mana yang diedit, aturan keras, deploy).
- [DESIGN.md](DESIGN.md) — token desain neo-brutalism (warna, tipografi, komponen).

## Riwayat versi
- **v1.0** (2026-12-05) — gabungan empat aplikasi; verifikasi desktop + mobile.
- **v1.1** (2026-12-05) — polish responsive/intuitif (header ringkas, legenda kontekstual, pasar masuk pencarian).
- **v1.2** (2026-12-07) — perbaikan legenda: legenda pindah ke panel "KETERANGAN WARNA" di sidebar (muncul juga di drawer HP), hanya menampilkan layer yang menyala; chip zoom disembunyikan saat panel detail/drawer terbuka.
- **v1.3** (2026-12-08) — layer Koperasi Desa Merah Putih: 83.308 kopdes se-Indonesia (SIMKOPDES snapshot 13 Agu 2026, 1.039 titik gerai asli, label kejujuran di panel detail); min zoom 7 + cap 2.000 marker per viewport; masuk pencarian; footer + README diperbarui.
- **v1.3.1** (2026-12-08) — panel detail Kopdes disamakan dengan gaya KOMODITAS v1.7: chip Layer + Total nasional, kotak kejujuran di atas baris, Jenis titik jadi baris (bukan badge), footer sumber + tautan Data titik (Parquet).
- **v1.3.2** (2026-12-08) — perbaiki klik hasil pencarian terpadu yang mati: `renderList()` dulu mengikat `onclick` ke semua `.item` di halaman (termasuk hasil pencarian di `#searchRes`), menimpa handler pencarian — sekarang dibatasi ke `#list` saja.
- **v1.6.4** (2026-12-08) — panel detail AKAP kini menampilkan **Jenis**
  dari field `jenis` FMS dengan label sederhana (mis. "AKAP (angkutan
  penumpang antarkota antarprovinsi)"; "Barang (angkutan barang)" bila
  FMS mengirimnya) dan baris **PO / Perusahaan**. Dump raw
  `lastPositionAKAP` 2026-12-08 (1.485 bus, semuanya `jenis: "AKAP"`)
  membuktikan FMS tidak mengirim nama PO/operator/perusahaan sama
  sekali (keys hanya `jenis/plate_number/latitude/longitude/
  last_update/direct/speed`), jadi PO ditampilkan "Tidak tersedia dari
  FMS" — tidak ditebak dari plat. Backend (`proxy.py` + `server.js`)
  meneruskan `jenis`, `jenis_label`, `po`; pencarian AKAP bisa per jenis.
- **v1.6.3** (2026-12-08) — perbaiki data non-AKAP yang "aneh": (1) jalur
  koridor KSPN/Perintis bisa salah pulau (Perintis Sinabang–Sibigo
  tergambar di Kalimantan) karena kota layanan kosong di FMS sehingga
  jangkar geocode tidak ada dan kata generik "bus" lolos sebagai kata
  pembeda — kota kini diturunkan dari kode (`BNA-Banda Aceh`), kata
  generik diperluas, kandidat wajib mengandung kata pembeda sebagai kata
  utuh, kandidat >600 km dari kota layanan ditolak, origin/toward berupa
  string koordinat dipakai langsung, koridor loop (asal=tujuan) tidak
  lagi mengambil leg koridor lain, leg MOTIS wajib cocok nama rutenya
  dengan kode koridor + menjangkau kedua ujung, dan garis divalidasi
  terhadap posisi bus live sebelum ditampilkan (cache jalur v2);
  (2) Metro Jabar Trans (`layanan_code` null di FMS) ditandai
  `available:false` dan tampil nonaktif di picker, bukan hilang;
  (3) bus live kini membawa `rute` dan id unik per layanan/koridor;
  label koridor di picker menyertakan kode koridor.
- **v1.6.2** (2026-12-08) — perbaiki klik halte bus yang mati: halte dulu
  `circleMarker` di canvas renderer default, yang tertutup canvas
  `dotRenderer` (titik pesawat/kopdes) di atasnya — hanya canvas paling
  atas yang menerima klik/hover, jadi popup/tooltip nama halte tidak
  pernah muncul. Halte kini marker DOM (`divIcon`) di markerPane, seperti
  ikon bus; garis koridor digambar renderer SVG di pane sendiri supaya
  bisa diklik (popup/panel nama koridor/rute) tanpa tertutup canvas titik.
  Koridor tanpa sumber jalur (dan AKAP) menampilkan catatan jujur di
  sidebar, bukan diam saja.
- **v1.6.1** (2026-12-08) — perbaikan gerak bus putaran kedua: tick animasi
  `requestAnimationFrame` → `setInterval` 250 ms, dead-reckoning dijangkar
  ke `last_update` feed (cap 120 detik) + offset koreksi meluruh 3 detik,
  koordinat tampil bergerak di panel detail, halte popup/tooltip nama,
  pilih koridor → peta terbang ke bounds jalur.
- **v1.6.0** (2026-12-08) — perbaikan animasi streaming bus + jalur koridor
  & halte: (1) snapshot SSE identik tidak lagi me-reset animasi (akar defek
  "marker diam lalu loncat" v1.5.0), heading beku saat <5 km/j, bus basi
  >10 menit diredupkan + tidak di-dead-reckon, cap dead-reckoning 30→60
  detik, loop `requestAnimationFrame` tahan terhadap throw + watchdog 1
  detik; (2) `GET /api/bus/koridor/route` (proxy + `server.js`) + gambar
  garis koridor warna koridor & halte klikable di peta — sumber MOTIS GTFS
  (Trans Semarang) atau OSRM jalan raya + halte MOTIS (Teman Bus, KSPN),
  cache 24 jam; AKAP tanpa garis. Perangkap yang ketemu saat pengujian:
  pencocokan terminal sempat salah ambil Terminal Banyumanik (Semarang)
  untuk koridor Banyumas — diperbaiki dengan kata pembeda nama + jangkar
  kota layanan (lihat ARCHITECTURE.md §10.8).
- **v1.5.0** (2026-12-08) — streaming GPS bus: `GET /api/bus/stream` (SSE,
  snapshot tiap 12 detik + heartbeat 6 detik, dari cache backend) di
  `proxy/proxy.py` dan `server.js`; frontend memakai EventSource saat layer
  Bus nyala — marker dipertahankan per id, lerp ~2 detik + dead-reckoning
  dari kecepatan/arah, putar ikon mengikuti heading, jeda saat tab hidden /
  layer mati, fallback polling 30 detik bila SSE gagal; panel detail bus
  kini menampilkan koordinat lat/lon; nginx `location = /api/bus/stream`
  (proxy_buffering off, read timeout 3600 dtk).
- **v1.4.0** (2026-12-08) — layer Bus (MitraDarat FMS): 5 layanan (BRT Nusantara, Teman Bus, KSPN, Perintis, AKAP), pilih layanan + koridor, polling live per viewport (30 detik), cap 2.000 marker, warna beda per layanan, detail plat/kecepatan/arah/update terakhir + sumber MitraDarat FMS; pencarian plat bus masuk pencarian terpadu (AKAP via `?q=`); "tidak ada bus live" ditampilkan sebagai pesan ramah, bukan error. Koordinat sudah dikoreksi backend (lat/lon BRT & Teman Bus tertukar di API mentah).
- **Backend bus (2026-12-08, layer peta menyusul di v1.4.0):** endpoint bus MitraDarat FMS di `proxy/proxy.py` — `/api/bus/services`, `/api/bus/koridor`, `/api/bus/live`, `/api/bus/akap` + status bus di `/health`; koreksi lat/lon tertukar (BRT & Teman Bus) di backend.
- **Backend mandiri + jalan lokal (2026-12-07, frontend tetap v1.2):** NUSANTARA lepas dari proxy SEGARA (:8092) dan ANGKASA (:8093) — backend sendiri `proxy/proxy.py` di :8094 (juga menyajikan `index.html`), alternatif Node `server.js`, plus mode buka-langsung `index.html` (file://) lewat `API_BASE` + CORS. Detail: [ARCHITECTURE.md §7–§9](ARCHITECTURE.md).

Pemakaian pribadi, non-komersial. Sebagian feed tidak resmi dan bisa berubah atau
berhenti kapan saja.
