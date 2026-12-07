---
name: NUSANTARA
colors:
  ink: "#141414"
  paper: "#FFF6E9"
  card: "#FFFFFF"
  yellow: "#FFD02F"
  green: "#9BE15D"
  teal: "#4ECDC4"
  red: "#FF6B6B"
  blue: "#4D96FF"
  orange: "#FF9F45"
  purple: "#B983FF"
  pink: "#FF8FAB"
  gray: "#9AA0A6"
  train-krl: "#4D96FF"
  train-intercity: "#FF6B6B"
  train-local: "#2FBF71"
  train-freight: "#FF9F45"
  train-whoosh: "#B983FF"
  train-transfer: "#9AA0A6"
  train-special: "#FF8FAB"
  ship-cargo: "#4D96FF"
  ship-tanker: "#00B8A9"
  ship-passenger: "#FF6B6B"
  ship-fishing: "#2FBF71"
  ship-tug: "#FF9F45"
  ship-hsc: "#B983FF"
  ship-pleasure: "#FF8FAB"
  alt-cruise: "#FFD02F"
  alt-mid: "#4ECDC4"
  alt-low: "#9BE15D"
  alt-ground: "#999999"
  poly-sawit: "#2FBF71"
  poly-pitti: "#00B8A9"
  poly-iup: "#FF9F45"
  poly-budidaya: "#4D96FF"
  poly-sawah: "#FFCF3F"
  route-done: "#0A6C66"
typography:
  display:
    fontFamily: Space Grotesk
    fontWeight: 700
    letterSpacing: 0.5px
  display-lg:
    fontFamily: Space Grotesk
    fontSize: 22px
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: 0.5px
  body:
    fontFamily: Space Grotesk
    fontWeight: 400
  body-bold:
    fontFamily: Space Grotesk
    fontWeight: 700
  label:
    fontFamily: Space Grotesk
    fontSize: 11px
    fontWeight: 700
    letterSpacing: 0.5px
rounded:
  none: 0px
  sm: 0px
  md: 0px
  lg: 0px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  border-sm: 2px
  border: 3px
  shadow-sm: 2px
  shadow: 4px
components:
  header:
    backgroundColor: "{colors.yellow}"
    textColor: "{colors.ink}"
    borderBottom: "{spacing.border} solid {colors.ink}"
  stat-card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    padding: "4px 10px"
  chip:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    typography: "{typography.label}"
  chip-on:
    backgroundColor: "{colors.green}"
    textColor: "{colors.ink}"
  panel:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border} solid {colors.ink}"
    boxShadow: "{spacing.shadow} {spacing.shadow} 0 {colors.ink}"
    padding: "{spacing.md}"
  button:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    typography: "{typography.body-bold}"
  button-active:
    backgroundColor: "{colors.yellow}"
    textColor: "{colors.ink}"
  button-follow-active:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.ink}"
  button-close-panel:
    backgroundColor: "{colors.red}"
    textColor: "#FFFFFF"
  vehicle-card:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    padding: "{spacing.sm}"
  type-badge:
    backgroundColor: "{colors.teal}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    typography: "{typography.label}"
  legend:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    typography: "{typography.label}"
  hint-bar:
    backgroundColor: "{colors.ink}"
    textColor: "#FFFFFF"
    typography: "{typography.body-bold}"
  zoom-hint:
    backgroundColor: "{colors.yellow}"
    textColor: "{colors.ink}"
    border: "{spacing.border-sm} solid {colors.ink}"
    boxShadow: "{spacing.shadow-sm} {spacing.shadow-sm} 0 {colors.ink}"
    typography: "{typography.label}"
  progress-bar:
    backgroundColor: "{colors.teal}"
    border: "{spacing.border-sm} solid {colors.ink}"
  detail-panel:
    backgroundColor: "{colors.card}"
    textColor: "{colors.ink}"
    border: "{spacing.border} solid {colors.ink}"
    boxShadow: "{spacing.shadow} {spacing.shadow} 0 {colors.ink}"
---

## Overview

NUSANTARA memakai bahasa visual yang sama dengan SEPOOR, SEGARA, ANGKASA, dan
KOMODITAS: **neo-brutalism** — sudut tajam (radius 0), border hitam tebal,
shadow keras tanpa blur, warna datar berani. Karena empat aplikasi digabung
dalam satu peta, tantangannya adalah keterbacaan: setiap keluarga objek punya
skema warna sendiri (jenis kereta, jenis kapal, ketinggian pesawat, layer
komoditas) dan legenda berubah mengikuti layer yang sedang menyala. Token di
file ini adalah sumber kebenaran; CSS di `template.html` mengikuti token ini.

## Colors

- **Ink (#141414):** satu-satunya warna garis & teks utama.
- **Paper (#FFF6E9):** latar halaman & sidebar. **Card (#FFFFFF):** latar
  panel, kartu, tombol.
- **Yellow (#FFD02F):** warna brand — header, tombol aktif, pesawat jelajah
  tinggi, tombol petunjuk zoom. Selalu dipasangkan dengan teks ink.
- **Green (#9BE15D):** chip LIVE & pesawat rendah. **Teal (#4ECDC4):**
  pesawat menengah, badge, progress bar, tombol "mengikuti" aktif.
  **Red (#FF6B6B):** hanya tombol "✕ Tutup Panel" (destruktif/keluar).
- Warna per keluarga objek adalah token terpisah supaya legenda, marker peta,
  dan titik canvas selalu sinkron: `train-*` (8 jenis kereta), `ship-*`
  (9 jenis kapal), `alt-*` (4 pita ketinggian pesawat), `poly-*`
  (5 layer poligon komoditas).
- **Route-done (#0A6C66):** garis rute pesawat yang sudah ditempuh (solid);
  sisa rute putus-putus ink 55%. Rute kereta: garis ink 8px di bawah garis
  warna jenis 4px.

## Typography

Satu keluarga: **Space Grotesk**. Judul & angka statistik bold 700,
label uppercase 11px letter-spacing 0.5px. Input pencarian 16px
(mencegah auto-zoom iOS).

## Layout

- Kerangka: header (kuning) → main (sidebar 320px + peta) → footer tipis.
  Body flex-column; main `flex:1; min-height:0`.
- Sidebar berkelompok: CARI SEMUA → TRANSPORTASI (toggle kereta/kapal/
  pesawat + kontrol waktu kereta + filter per jenis) → KOMODITAS
  (Semua Nyala/Mati + poligon + titik) → TEMPAT (stasiun/pelabuhan/bandara)
  → DI AREA INI (daftar gabungan) → Sumber Data.
- Di bawah 900px: sidebar jadi drawer dari kiri (85vw maks 340px) + backdrop
  + tombol "✕ Tutup Panel" merah yang **sticky** di atas drawer; panel detail
  jadi lembar bawah 52dvh dengan drag-handle bar dan bisa digeser ke bawah
  untuk menutup.
- Di bawah 640px: header ringkas (statistik kecil), footer disembunyikan.

## Components

- **Stat card:** tiga kartu header berbahasa awam: KERETA / KAPAL / PESAWAT —
  bukan nama sumber. Layer mati menampilkan "–", memuat menampilkan "…".
- **Tombol:** pola tombol fisik — border 2px, shadow keras 2px, ditekan
  bergeser `translate(1px,1px)`. Target sentuh ≥42px pada pointer kasar.
- **Toggle layer:** tombol lebar penuh dengan emoji + nama + jumlah;
  keadaan aktif = latar yellow.
- **Marker kereta:** circleMarker warna `train-*`, radius mengikuti zoom
  (4,5/6/7,5px); GPS live = border putih 3px + radius lebih besar.
- **Marker kapal:** SVG panah berputar sesuai COG, isi warna `ship-*`
  (maks 800 ikon), sisanya titik canvas radius 4.
- **Marker pesawat:** SVG pesawat berputar sesuai track, isi warna `alt-*`
  (maks 600 ikon), sisanya titik canvas radius 3.
- **Legenda kontekstual:** panel "KETERANGAN WARNA" di dalam sidebar (sejak v1.2,
  sebelumnya kotak melayang) — hanya menampilkan keluarga layer yang menyala:
  jenis kereta, jenis kapal, ketinggian pesawat, poligon + titik komoditas,
  tempat. Karena di dalam sidebar, legenda juga tampil di drawer pada HP.
- **Chip Zoom + petunjuk zoom:** chip "Zoom N" kanan atas; saat layer
  poligon butuh zoom lebih dalam, tombol kuning "… belum tampil — ketuk
  untuk perbesar" melakukan flyTo ke zoom minimum layer tersebut.
- **Hint bar:** batang ink di bawah tengah peta, sekali tampil per sesi,
  hilang otomatis 9 detik atau saat drawer dibuka.
- **Detail panel:** satu cangkang untuk semua jenis objek — judul emoji +
  nama, badge, baris label/nilai, tabel jadwal (kereta), progress bar rute
  (pesawat).

## Interaction & States

- Kereta: simulasi jadwal 2 detik per tick; scrubber waktu + mode putar;
  GPS live menimpa posisi simulasi bila segar (<5 menit).
- Kapal: refresh 60 detik. Pesawat: poll 15 detik + interpolasi
  dead-reckoning tiap 1 detik (maks ekstrapolasi 60 detik).
- Poligon komoditas dimuat per area terlihat (debounce + abort), digating
  zoom minimum per layer dengan petunjuk bahasa awam.
- Pencarian satu pintu: kereta, kapal, pesawat, stasiun, pelabuhan,
  bandara, pasar.
- Keadaan kosong: petunjuk tengah peta bila tidak ada kendaraan di area.
- Esc menutup detail lalu drawer; klik backdrop menutup drawer; geser
  lembar detail ke bawah menutupnya (mobile).

## Aturan pakai

1. Jangan tambah radius, gradasi, atau shadow blur di mana pun.
2. Warna baru hanya lewat token keluarga objek (`train-*`, `ship-*`,
   `alt-*`, `poly-*`) atau peran status (live/on/warn).
3. Border selalu ink; ketebalan hanya 2/3px sesuai skala spacing.
4. Teks UI berbahasa awam Indonesia: "Naik ↑ / Turun ↓ / Datar",
   "Sudah X% perjalanan", statistik tanpa jargon sumber. Nama sumber data
   hanya di panel "Sumber Data" — tanpa tahun, tanpa nama agent internal.
5. Komponen baru mengikuti pola tombol fisik supaya satu keluarga dengan
   SEPOOR/SEGARA/ANGKASA/KOMODITAS.
