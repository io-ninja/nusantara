#!/usr/bin/env node
/**
 * NUSANTARA server (Node.js) — alternatif dari proxy/proxy.py (Python).
 *
 * Satu file, tanpa dependensi (Node 18+ saja, pakai fetch bawaan).
 * Menjalankan backend kapal + pesawat + bus DAN menyajikan frontend (index.html).
 * Frontend yang disajikan sudah termasuk layer Koperasi Desa Merah Putih
 * v1.3.1 (83.308 titik, embedded gzip+base64 di index.html — tidak butuh
 * endpoint API tambahan; server ini membaca index.html dari disk setiap
 * request, jadi rebuild template.html + build.py langsung tersaji) dan layer
 * Bus MitraDarat FMS v1.6.0 (lihat bagian "Bus" di bawah — paritas penuh
 * dengan proxy/proxy.py sejak 2026-12-08, termasuk /api/bus/koridor/route
 * untuk jalur koridor + halte dan perbaikan animasi streaming).
 *
 * Cara pakai (di folder hasil unzip):
 *   node server.js
 * Lalu buka http://localhost:8094 di browser.
 *
 * Salinan logika dari proxy/proxy.py: MarineTraffic + Open Waters + PELNI +
 * BMKG (kapal), Flightradar24 + OpenSky + adsb.fi + adsb.lol + OurAirports
 * (pesawat), MitraDarat FMS (bus). Pemakaian pribadi.
 */
const http = require("http");
const fs = require("fs");
const path = require("path");

const PORT = process.env.PORT ? Number(process.env.PORT) : 8094;

const UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36";
const UA_PLANE =
  "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36";
const MT_REF =
  "https://www.marinetraffic.com/en/ais/home/centerx:116.0/centery:-6.7/zoom:6";
const MT_HEADERS = {
  "User-Agent": UA,
  Accept: "application/json, text/javascript, */*; q=0.01",
  "X-Requested-With": "XMLHttpRequest",
  "Sec-Fetch-Dest": "empty",
  "Sec-Fetch-Mode": "cors",
  "Sec-Fetch-Site": "same-origin",
  Referer: MT_REF,
};
const TYPE_MAP = {
  0: ["unknown", "Tidak Diketahui"],
  1: ["other", "Lainnya"],
  2: ["fishing", "Nelayan"],
  3: ["tug", "Tunda & Khusus"],
  4: ["hsc", "Kapal Cepat"],
  6: ["passenger", "Penumpang"],
  7: ["cargo", "Kargo"],
  8: ["tanker", "Tanker"],
  9: ["pleasure", "Pesiar"],
};
const FR24 = "https://data-cloud.flightradar24.com/zones/fcgi/feed.js";
const OSKY = "https://opensky-network.org/api/states/all";
const ADSBFI = "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/250";
const ADSBLOL = "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/250";
const AIRPORTS_CSV =
  "https://davidmegginson.github.io/ourairports-data/airports.csv";

// ---------- cache ----------
const cache = new Map(); // key -> {ts, val}
function cached(key, ttlSec, fn) {
  const now = Date.now() / 1000;
  const hit = cache.get(key);
  if (hit && now - hit.ts < ttlSec) return hit.val;
  return Promise.resolve(fn()).then((val) => {
    cache.set(key, { ts: now, val });
    return val;
  });
}

const planeCache = new Map(); // url -> {ts, data}
async function pfetch(url, headers, ttlSec = 30, timeoutMs = 20000) {
  const now = Date.now() / 1000;
  const hit = planeCache.get(url);
  if (hit && now - hit.ts < ttlSec) return hit.data;
  try {
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), timeoutMs);
    const res = await fetch(url, { headers: headers || { "User-Agent": UA_PLANE }, signal: ctrl.signal });
    clearTimeout(t);
    const data = Buffer.from(await res.arrayBuffer());
    planeCache.set(url, { ts: now, data });
    return data;
  } catch {
    return hit ? hit.data : null;
  }
}
async function pjfetch(url, headers, ttlSec = 30) {
  const raw = await pfetch(url, headers, ttlSec);
  if (!raw) return null;
  try {
    return JSON.parse(raw.toString("utf-8"));
  } catch {
    return null;
  }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- MarineTraffic ----------
let mtCookies = "";
let mtWarmedAt = 0;
async function mtWarm() {
  if (Date.now() / 1000 - mtWarmedAt < 600) return;
  try {
    const res = await fetch(MT_REF, { headers: { "User-Agent": UA } });
    const setCookie = res.headers.getSetCookie ? res.headers.getSetCookie() : [];
    if (setCookie.length) mtCookies = setCookie.map((c) => c.split(";")[0]).join("; ");
    await res.arrayBuffer();
    mtWarmedAt = Date.now() / 1000;
  } catch {}
}
async function mtFetchTile(z, x, y) {
  return cached(`mt:${z}:${x}:${y}`, 45, async () => {
    await mtWarm();
    const url = `https://www.marinetraffic.com/getData/get_data_json_4/z:${z}/X:${x}/Y:${y}/station:0`;
    const headers = { ...MT_HEADERS };
    if (mtCookies) headers.Cookie = mtCookies;
    try {
      const res = await fetch(url, { headers });
      const setCookie = res.headers.getSetCookie ? res.headers.getSetCookie() : [];
      if (setCookie.length) mtCookies = setCookie.map((c) => c.split(";")[0]).join("; ");
      const d = await res.json();
      return (d.data && d.data.rows) || [];
    } catch {
      mtWarmedAt = 0;
      return [];
    }
  });
}
function tileXy(lat, lon, z) {
  const n = 2 ** Math.max(z - 1, 0);
  const x = Math.floor(((lon + 180) / 360) * n);
  const latr = Math.max(Math.min(lat, 85), -85) * (Math.PI / 180);
  const y = Math.floor(((1 - Math.log(Math.tan(latr) + 1 / Math.cos(latr)) / Math.PI) / 2) * n);
  return [Math.max(0, Math.min(x, n - 1)), Math.max(0, Math.min(y, n - 1))];
}
async function mtShips(bbox, zoom) {
  const [latmin, lonmin, latmax, lonmax] = bbox;
  let z = Math.max(4, Math.min(Math.floor(zoom), 12));
  let tiles;
  for (;;) {
    const [x0, y1] = tileXy(latmin, lonmin, z);
    const [x1, y0] = tileXy(latmax, lonmax, z);
    tiles = [];
    for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) tiles.push([x, y]);
    if (tiles.length <= 20 || z <= 3) break;
    z--;
  }
  const ships = {};
  for (const [x, y] of tiles) {
    const rows = await mtFetchTile(z, x, y);
    for (const r of rows) {
      const lat = parseFloat(r.LAT);
      const lon = parseFloat(r.LON);
      if (Number.isNaN(lat) || Number.isNaN(lon)) continue;
      if (!(latmin - 0.5 <= lat && lat <= latmax + 0.5 && lonmin - 0.5 <= lon && lon <= lonmax + 0.5)) continue;
      const sid = String(r.SHIP_ID || `${r.SHIPNAME}:${lat}:${lon}`);
      const [cat, label] = TYPE_MAP[String(r.SHIPTYPE)] || ["unknown", "Tidak Diketahui"];
      const num = (v, div = 1) => {
        const n = parseFloat(v);
        return Number.isNaN(n) ? null : n / div;
      };
      ships[sid] = {
        id: "mt:" + sid,
        name: (r.SHIPNAME || "").trim() || "(tanpa nama)",
        lat, lon,
        sog: num(r.SPEED, 10),
        cog: num(r.COURSE),
        heading: num(r.HEADING),
        type: cat, typeLabel: label,
        flag: r.FLAG,
        dest: (r.DESTINATION || "").trim() || null,
        length: num(r.LENGTH), width: num(r.WIDTH), dwt: num(r.DWT),
        elapsedMin: num(r.ELAPSED),
        mmsi: null,
        sources: ["MarineTraffic"],
      };
    }
  }
  return ships;
}

// ---------- Open Waters AIS ----------
async function owFetchChunk(bbox) {
  return cached(`ow:${bbox}`, 45, async () => {
    const [latmin, lonmin, latmax, lonmax] = bbox;
    const url = "https://ais.openwaters.io/v1/vessels?" + new URLSearchParams({ bbox: `${latmin},${lonmin},${latmax},${lonmax}` });
    try {
      const res = await fetch(url, { headers: { "User-Agent": UA } });
      const d = await res.json();
      return d.features || [];
    } catch {
      return [];
    }
  });
}
async function owShips(bbox) {
  const [latmin, lonmin, latmax, lonmax] = bbox;
  const chunks = [];
  for (let la = latmin; la < latmax; la += 8)
    for (let lo = lonmin; lo < lonmax; lo += 8)
      chunks.push([la, lo, Math.min(la + 8, latmax), Math.min(lo + 8, lonmax)]);
  const ships = {};
  for (const c of chunks.slice(0, 12)) {
    for (const f of await owFetchChunk(c)) {
      const p = f.properties || {};
      const coords = (f.geometry || {}).coordinates || [null, null];
      if (coords[0] == null || !p.mmsi) continue;
      const mmsi = String(p.mmsi);
      let elapsed = null;
      if (p.seen) {
        const t = Date.parse(p.seen);
        if (!Number.isNaN(t)) elapsed = Math.max(0, (Date.now() - t) / 60000);
      }
      ships[mmsi] = {
        id: "ow:" + mmsi,
        name: (p.name || "").trim() || "(tanpa nama)",
        lat: coords[1], lon: coords[0],
        sog: p.sog, cog: p.cog, heading: p.heading,
        type: "unknown", typeLabel: "Tidak Diketahui",
        flag: p.flag,
        dest: (p.destination || "").trim() || null,
        length: p.length, width: p.width, dwt: null,
        elapsedMin: elapsed, mmsi,
        sources: ["Open Waters AIS"],
        callsign: p.callsign, draught: p.draught,
      };
    }
  }
  return ships;
}

// ---------- PELNI ----------
async function pelniShips() {
  const raw = await cached("pelni", 120, async () => {
    try {
      const res = await fetch("https://jadwalkapal.id/api/live/", { headers: { "User-Agent": UA } });
      const data = await res.json();
      return Array.isArray(data) ? data : [];
    } catch {
      return [];
    }
  });
  const ships = {};
  for (const p of raw) {
    if (p.lat == null || !p.mmsi) continue;
    const mmsi = String(p.mmsi);
    ships[mmsi] = {
      id: "pelni:" + mmsi,
      name: "KM " + (p.name || "").trim(),
      lat: p.lat, lon: p.lon,
      sog: p.sog, cog: p.cog, heading: null,
      type: "passenger", typeLabel: "Penumpang (PELNI)",
      flag: "ID", dest: null, length: null, width: null, dwt: null,
      elapsedMin: p.ais_age_seconds ? p.ais_age_seconds / 60 : p.age_min,
      mmsi,
      sources: ["PELNI (jadwalkapal.id)"],
      pelni: { status: p.status, detail: p.detail, fresh: p.ais_fresh, track: (p.track || {}).points },
    };
  }
  return ships;
}

// ---------- BMKG ports ----------
async function ports() {
  return cached("ports", 86400, async () => {
    try {
      const res = await fetch("https://dataweb.bmkg.go.id/maritim/fisp/multi-api/wilpro_wport_en-id.json", { headers: { "User-Agent": UA } });
      const d = await res.json();
      const out = [];
      for (const f of d.features || []) {
        const g = f.geometry || {};
        if (g.type !== "Point") continue;
        const c = g.coordinates || [null, null];
        if (c[0] == null) continue;
        const props = f.properties || {};
        let name = props.name || props.Name || props.nama || props.NAME || "Pelabuhan";
        if (typeof name === "object") name = name.id || name.en || "Pelabuhan";
        out.push({ name: String(name), lat: c[1], lon: c[0] });
      }
      return out;
    } catch {
      return [];
    }
  });
}

// ---------- merge kapal ----------
function normName(n) {
  return (n || "").toUpperCase().replace(/^(KM|MV|MT|TB|KLM|KMN|SV|PSV|MV\.|KM\.)[\s.\-]*/, "").replace(/[^A-Z0-9]/g, "");
}
function distKm(a, b) {
  const R = 6371;
  const dlat = ((b.lat - a.lat) * Math.PI) / 180;
  const dlon = ((b.lon - a.lon) * Math.PI) / 180;
  const h =
    Math.sin(dlat / 2) ** 2 +
    Math.cos((a.lat * Math.PI) / 180) * Math.cos((b.lat * Math.PI) / 180) * Math.sin(dlon / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
async function mergeShips(bbox, zoom) {
  const mt = await mtShips(bbox, zoom);
  const ow = await owShips(bbox);
  const pelni = await pelniShips();
  const byName = {};
  for (const s of Object.values(mt)) (byName[normName(s.name)] = byName[normName(s.name)] || []).push(s);
  const findMatch = (ship, maxKm) => {
    for (const cand of byName[normName(ship.name)] || []) if (distKm(ship, cand) <= maxKm) return cand;
    return null;
  };
  const merged = { ...mt };
  for (const [mmsi, s] of Object.entries(ow)) {
    const m = findMatch(s, 3);
    if (m) {
      m.mmsi = mmsi;
      m.sources = [...new Set([...m.sources, ...s.sources])];
      if (s.elapsedMin != null && (m.elapsedMin == null || s.elapsedMin < m.elapsedMin)) {
        m.lat = s.lat; m.lon = s.lon; m.elapsedMin = s.elapsedMin;
        if (s.sog != null) m.sog = s.sog;
        if (s.cog != null) m.cog = s.cog;
      }
    } else {
      merged[s.id] = s;
      (byName[normName(s.name)] = byName[normName(s.name)] || []).push(s);
    }
  }
  const [latmin, lonmin, latmax, lonmax] = bbox;
  const byMmsi = {};
  for (const s of Object.values(merged)) if (s.mmsi) byMmsi[s.mmsi] = s;
  for (const [mmsi, s] of Object.entries(pelni)) {
    if (!(latmin - 1 <= s.lat && s.lat <= latmax + 1 && lonmin - 1 <= s.lon && s.lon <= lonmax + 1)) continue;
    const m = byMmsi[mmsi] || findMatch(s, 25);
    if (m) {
      m.mmsi = mmsi;
      m.pelni = s.pelni;
      m.type = "passenger"; m.typeLabel = "Penumpang (PELNI)";
      m.sources = [...new Set([...m.sources, ...s.sources])];
    } else merged[s.id] = s;
  }
  let ships = Object.values(merged);
  ships.sort((a, b) => (a.elapsedMin == null) - (b.elapsedMin == null) || (a.elapsedMin || 0) - (b.elapsedMin || 0));
  const total = ships.length;
  const truncated = total > 3000;
  if (truncated) {
    const pelniOut = ships.filter((s) => "pelni" in s);
    const rest = ships.filter((s) => !("pelni" in s)).slice(0, 3000 - pelniOut.length);
    ships = [...pelniOut, ...rest];
  }
  return { ships, total, truncated, sources: { MarineTraffic: Object.keys(mt).length, "Open Waters AIS": Object.keys(ow).length, PELNI: Object.keys(pelni).length }, ts: Math.floor(Date.now() / 1000) };
}

// ---------- pesawat ----------
async function fr24(bbox) {
  const [n, s, w, e] = bbox;
  const url = `${FR24}?bounds=${n},${s},${w},${e}&faa=1&satellite=1&mlat=1&flarm=1&adsb=1&gnd=1&air=1&vehicles=0&estimated=1&maxage=14400&gliders=1&stats=0&ems=1`;
  const d = await pjfetch(url, { "User-Agent": UA_PLANE, Referer: "https://www.flightradar24.com/" }, 10);
  const out = [];
  if (!d || typeof d !== "object") return out;
  for (const [k, v] of Object.entries(d)) {
    if (["full_count", "version", "stats"].includes(k) || !Array.isArray(v) || v.length < 19) continue;
    out.push({
      hex: String(v[0]).toLowerCase(), lat: v[1], lon: v[2], track: v[3],
      alt_ft: v[4], gs_kt: v[5], squawk: v[6] || "", type: v[8] || "",
      reg: v[9] || "", ts: v[10], origin: v[11] || "", dest: v[12] || "",
      flight: v[13] || "", on_ground: Boolean(v[14]), vrate_fpm: v[15] || 0,
      callsign: (v[16] || "").trim(), airline: v[18] || "", source: "Flightradar24",
    });
  }
  return out;
}
async function opensky(bbox) {
  const [n, s, w, e] = bbox;
  const url = `${OSKY}?lamin=${s}&lomin=${w}&lamax=${n}&lomax=${e}`;
  const d = await pjfetch(url, undefined, 900);
  const out = [];
  if (!d) return out;
  for (const x of d.states || []) {
    if (x[5] == null || x[6] == null) continue;
    const altM = x[13] != null ? x[13] : x[7];
    out.push({
      hex: String(x[0]).toLowerCase(), lat: x[6], lon: x[5],
      track: x[10], alt_ft: altM != null ? Math.round(altM * 3.28084) : null,
      gs_kt: x[9] != null ? Math.round(x[9] * 1.94384 * 10) / 10 : null,
      squawk: x[14] || "", type: "", reg: "", ts: x[4] || x[3],
      origin: "", dest: "", flight: "", on_ground: Boolean(x[8]),
      vrate_fpm: x[11] != null ? Math.round(x[11] * 196.85) : 0,
      callsign: (x[1] || "").trim(), airline: "", source: "OpenSky",
    });
  }
  return out;
}
async function readsbGrid(base, bbox, source, ttlSec) {
  const [n, s, w, e] = bbox;
  const pts = [];
  for (let lat = s + 1.75; lat < n; lat += 3.5)
    for (let lon = w + 1.75; lon < e; lon += 3.5)
      pts.push([Math.round(lat * 100) / 100, Math.round(lon * 100) / 100]);
  if (!pts.length) pts.push([Math.round(((n + s) / 2) * 100) / 100, Math.round(((w + e) / 2) * 100) / 100]);
  if (pts.length > 16) return [];
  const out = [];
  for (const [la, lo] of pts) {
    const d = await pjfetch(base.replace("{lat}", la).replace("{lon}", lo), undefined, ttlSec);
    if (!d) continue;
    for (const a of d.ac || []) {
      if (a.lat == null || a.lon == null) continue;
      const alt = a.alt_baro;
      out.push({
        hex: String(a.hex || "").toLowerCase(), lat: a.lat, lon: a.lon,
        track: a.track, alt_ft: typeof alt === "number" ? alt : 0,
        gs_kt: a.gs, squawk: a.squawk || "", type: a.t || "",
        reg: a.r || "", ts: Math.floor(Date.now() / 1000 - (a.seen_pos || 0)),
        origin: "", dest: "", flight: "", on_ground: alt === "ground",
        vrate_fpm: a.baro_rate || 0,
        callsign: (a.flight || "").trim(), airline: "", source,
      });
    }
    await sleep(150);
  }
  return out;
}
function parseCsv(text) {
  const rows = [];
  let row = [], cur = "", inQ = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQ) {
      if (c === '"') {
        if (text[i + 1] === '"') { cur += '"'; i++; } else inQ = false;
      } else cur += c;
    } else if (c === '"') inQ = true;
    else if (c === ",") { row.push(cur); cur = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(cur); cur = "";
      if (row.length > 1 || row[0] !== "") rows.push(row);
      row = [];
    } else cur += c;
  }
  if (cur !== "" || row.length) { row.push(cur); rows.push(row); }
  return rows;
}
async function airports() {
  const raw = await pfetch(AIRPORTS_CSV, undefined, 86400, 30000);
  if (!raw) return [];
  const rows = parseCsv(raw.toString("utf-8"));
  if (!rows.length) return [];
  const head = rows[0];
  const idx = (name) => head.indexOf(name);
  const out = [];
  for (const r of rows.slice(1)) {
    if (r[idx("iso_country")] !== "ID") continue;
    if (!["large_airport", "medium_airport"].includes(r[idx("type")])) continue;
    const lat = parseFloat(r[idx("latitude_deg")]);
    const lon = parseFloat(r[idx("longitude_deg")]);
    if (Number.isNaN(lat) || Number.isNaN(lon)) continue;
    out.push({
      icao: r[idx("ident")], iata: r[idx("iata_code")] || "",
      name: r[idx("name")], city: r[idx("municipality")] || "",
      lat, lon, type: r[idx("type")],
    });
  }
  return out;
}
function mergePlanes(lists) {
  const best = {};
  for (const lst of lists) {
    for (const p of lst) {
      const h = p.hex;
      if (!h) continue;
      const cur = best[h];
      if (!cur) {
        p.sources = [p.source];
        best[h] = p;
      } else {
        if (!cur.sources.includes(p.source)) cur.sources.push(p.source);
        if ((p.ts || 0) > (cur.ts || 0)) {
          const keepSrc = cur.sources;
          for (const f of ["origin", "dest", "flight", "airline", "reg", "type"])
            if (!p[f] && cur[f]) p[f] = cur[f];
          p.sources = keepSrc;
          best[h] = p;
        } else {
          for (const f of ["origin", "dest", "flight", "airline", "reg", "type"])
            if (!cur[f] && p[f]) cur[f] = p[f];
        }
      }
    }
  }
  return Object.values(best);
}

// ---------- Bus — MitraDarat FMS GPS (Ditjen Hubdat / Kemenhub) ----------
// Paritas penuh dengan bagian "Bus" di proxy/proxy.py (2026-12-08).
// API internal/partner, tidak ada dokumentasi publik. IP VPS 43.159.43.206
// sudah di-whitelist untuk akun ini; IP lain ditolak 401 "IP not allowed".
// Kredensial HANYA dari env FMS_EMAIL / FMS_PASSWORD (file .env mode 600 di
// VPS) — tidak pernah di repo, log, atau chat. Token JWT dipakai in-memory
// saja sebagai header Authorization; tidak pernah dicetak/disimpan.
// Token berlaku 2 jam 24 menit (8640 detik), BUKAN 24 jam.
const FMS_BASE = "https://mitradarat-fms.dephub.go.id";
const FMS_AUTH_URL = FMS_BASE + "/api/auth-service/auth/open/getToken";
const FMS_API = FMS_BASE + "/api/data-integration-service/gps/v1/";
const FMS_TOKEN_TTL_SEC = 8640; // 2 jam 24 menit
const FMS_TOKEN_REFRESH_BEFORE_SEC = 600; // refresh 10 menit sebelum kedaluwarsa
// Batas koordinat Indonesia — dipakai untuk mendeteksi lat/lon yang tertukar.
const ID_LAT = [-11.0, 6.0];
const ID_LON = [95.0, 141.0];

const FMS_SERVICES = { // service: label + endpoint list/koridor/live + nama param kode
  brt: { label: "BRT Nusantara", list: "listLayananBRT", koridor: "koridorBRT", live: "lastPositionBRT", codeParam: "brt_code", codeField: "brt_code" },
  tbs: { label: "Teman Bus", list: "listLayananTBS", koridor: "koridorTBS", live: "lastPositionTBS", codeParam: "layanan_code", codeField: "layanan_code" },
  kspn: { label: "KSPN", list: "listLayananKSPN", koridor: "koridorKSPN", live: "lastPositionKSPN", codeParam: "layanan_code", codeField: "layanan_code" },
  perintis: { label: "Bus Perintis", list: "listLayananPerintis", koridor: "koridorPerintis", live: "lastPositionPerintis", codeParam: "layanan_code", codeField: "layanan_code" },
};

let fmsTokenCache = { token: null, exp: 0 }; // exp = epoch detik
let fmsTokenInflight = null;

function fmsParseExpiry(expiresIn) {
  // expires_in getToken berbentuk 'DD-MM-YYYY HH:MM:SS' (WIB) -> epoch detik.
  const m = /^(\d{2})-(\d{2})-(\d{4}) (\d{2}):(\d{2}):(\d{2})$/.exec(expiresIn || "");
  if (!m) return 0;
  const [, dd, mm, yyyy, hh, mi, ss] = m;
  return Date.UTC(Number(yyyy), Number(mm) - 1, Number(dd), Number(hh), Number(mi), Number(ss)) / 1000 - 7 * 3600;
}

async function fmsToken(force = false) {
  // Token Bearer FMS, di-cache; refresh ~10 menit sebelum kedaluwarsa
  // (masa berlaku 2j24m). Satu refresh berjalan dalam satu waktu.
  const now = Date.now() / 1000;
  if (!force && fmsTokenCache.token && now < fmsTokenCache.exp - FMS_TOKEN_REFRESH_BEFORE_SEC) {
    return fmsTokenCache.token;
  }
  if (fmsTokenInflight) return fmsTokenInflight;
  fmsTokenInflight = (async () => {
    const email = process.env.FMS_EMAIL;
    const password = process.env.FMS_PASSWORD;
    if (!email || !password) throw new Error("FMS_EMAIL / FMS_PASSWORD belum disetel di environment");
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 20000);
    try {
      const res = await fetch(FMS_AUTH_URL, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA },
        body: new URLSearchParams({ email, password }),
        signal: ctrl.signal,
      });
      const j = await res.json();
      const data = (j || {}).data || {};
      if (!data.token) throw new Error(`getToken FMS tanpa token (success=${j.success})`);
      let exp = fmsParseExpiry(data.expires_in || "");
      if (exp <= Date.now() / 1000) exp = Date.now() / 1000 + FMS_TOKEN_TTL_SEC;
      fmsTokenCache = { token: data.token, exp };
      return data.token;
    } finally {
      clearTimeout(t);
      fmsTokenInflight = null;
    }
  })();
  return fmsTokenInflight;
}

async function fmsGet(pathName, params) {
  // GET ke FMS GPS v1; kembalikan j.data (list/dict/null).
  // 401 -> refresh token sekali lalu ulangi. 'Data Not Found' (data null)
  // adalah hasil kosong yang normal, bukan error.
  let url = FMS_API + pathName;
  if (params) url += "?" + new URLSearchParams(params).toString();
  for (const attempt of [false, true]) {
    const token = await fmsToken(attempt);
    const ctrl = new AbortController();
    const t = setTimeout(() => ctrl.abort(), 25000);
    try {
      const res = await fetch(url, { headers: { Authorization: "Bearer " + token, "User-Agent": UA }, signal: ctrl.signal });
      if (res.status === 401 && !attempt) continue;
      if (!res.ok) throw new Error(`FMS ${pathName} HTTP ${res.status}`);
      const j = await res.json();
      return (j || {}).data;
    } finally {
      clearTimeout(t);
    }
  }
  throw new Error(`FMS ${pathName} gagal setelah refresh token`);
}

function fmsFixLatLon(lat, lon) {
  // Koreksi BUG UPSTREAM: di lastPosition BRT & Teman Bus, field latitude /
  // longitude TERTUKAR (longitude berisi -7.x, latitude berisi 110.x). AKAP
  // sudah benar. Deteksi dari rentang: lat Indonesia [-11, 6], lon [95, 141].
  // Bila label terbalik, tukar kembali. Koordinat yang sudah benar lolos
  // tanpa perubahan; yang tetap di luar Indonesia setelah ditukar dibuang.
  lat = parseFloat(lat);
  lon = parseFloat(lon);
  if (Number.isNaN(lat) || Number.isNaN(lon)) return [null, null];
  if (!(ID_LAT[0] <= lat && lat <= ID_LAT[1]) || !(ID_LON[0] <= lon && lon <= ID_LON[1])) {
    [lat, lon] = [lon, lat];
  }
  if (!(ID_LAT[0] <= lat && lat <= ID_LAT[1]) || !(ID_LON[0] <= lon && lon <= ID_LON[1])) {
    return [null, null];
  }
  return [lat, lon];
}

function fmsJenisLabel(jenis) {
  const j = String(jenis || "").trim();
  const u = j.toUpperCase();
  if (u === "AKAP") return "AKAP (angkutan penumpang antarkota antarprovinsi)";
  if (u.includes("BARANG")) return "Barang (angkutan barang)";
  return j || null;
}

function fmsPo(raw) {
  // Dump raw lastPositionAKAP 2026-12-08 (1.485 bus): tidak ada field
  // PO/operator/perusahaan; jangan menebak PO dari plat/nomor lambung.
  for (const key of ["po", "nama_po", "perusahaan", "nama_perusahaan",
                     "perusahaan_otobus", "operator", "company", "company_name"]) {
    const v = raw[key];
    if (typeof v === "string" && v.trim()) return v.trim();
  }
  return null;
}

function fmsNormBus(raw, service, layanan, koridor, rute) {
  // Normalisasi satu posisi bus ke skema bersama NUSANTARA. Kembalikan null
  // bila koordinat tidak bisa dipakai.
  const [lat, lon] = fmsFixLatLon(raw.latitude, raw.longitude);
  if (lat == null) return null;
  const bus = (raw.bus || "").trim();
  const plate = (raw.plate_number || "").trim() || null;
  const label = bus || plate || "(tanpa nama)";
  const num = (v) => {
    const n = parseFloat(v);
    return Number.isNaN(n) ? null : n;
  };
  return {
    id: ["fms", service, layanan || "", koridor || "", bus || plate || ""].filter(Boolean).join(":"),
    label, bus: bus || null, plate,
    service, layanan, koridor, rute: rute ?? null,
    jenis: String(raw.jenis || "").trim() || null,
    jenis_label: fmsJenisLabel(raw.jenis),
    po: fmsPo(raw),
    lat, lon,
    speed: num(raw.speed), heading: num(raw.direct),
    last_update: raw.last_update,
  };
}

async function fmsServices() {
  // Daftar layanan keempat service bus (cache 1 jam).
  return cached("fms:services", 3600, async () => {
    const out = [];
    for (const [key, cfg] of Object.entries(FMS_SERVICES)) {
      const data = await fmsGet(cfg.list);
      const layanan = [];
      for (const item of data || []) {
        if (!item || typeof item !== "object") continue;
        const code = item[cfg.codeField] || null;
        // KSPN/Perintis: city kosong di FMS, tapi kode berbentuk
        // "MDN-Medan" / "BNA-Banda Aceh" — sufiksnya kota layanan.
        // Tanpa kota ini jangkar geocode jalur koridor kosong dan
        // terminal bisa salah cocok ke pulau lain (kasus Perintis
        // Sinabang-Sibigo -> Kalimantan, 2026-12-08).
        let city = item.city;
        if (!city && code && String(code).includes("-")) {
          city = String(code).split("-").slice(1).join(" ").trim() || null;
        }
        const koridorCount = parseInt(item.jml_koridor || item.jml_trayek, 10);
        layanan.push({
          code,
          name: item.nama_layanan || item.bptd_name || code,
          city,
          bptd: item.bptd_name,
          koridor_count: Number.isNaN(koridorCount) ? null : koridorCount,
          timezone: item.timezone,
          // Metro Jabar Trans (TBS): layanan_code null di FMS dan
          // koridorTBS menolak semua tebakan kode — tandai tidak
          // tersedia, jangan tampilkan seolah bisa dipilih.
          available: Boolean(code),
        });
      }
      out.push({ service: key, label: cfg.label, count: layanan.length, layanan });
    }
    return out;
  });
}

async function fmsKoridor(service, code) {
  // Daftar koridor/trayek satu layanan (cache 1 jam).
  const cfg = FMS_SERVICES[service];
  return cached(`fms:koridor:${service}:${code}`, 3600, async () => {
    const data = await fmsGet(cfg.koridor, { [cfg.codeParam]: code });
    const out = [];
    for (const item of data || []) {
      if (!item || typeof item !== "object") continue;
      const isOps = item.is_operasional != null ? item.is_operasional : item.is_ops;
      out.push({
        koridor: item.koridor,
        rute: item.rute,
        origin: item.origin, toward: item.toward,
        color: item.color_koridor,
        jam_operasional: item.jam_operasional || item.jam_ops,
        is_operasional: isOps,
      });
    }
    return out;
  });
}

async function fmsLive(service, code, koridor) {
  // Posisi live satu koridor (cache 30 detik). data null dari FMS
  // ('Data Not Found') = koridor tanpa bus live, bukan error.
  const cfg = FMS_SERVICES[service];
  return cached(`fms:live:${service}:${code}:${koridor}`, 30, async () => {
    const data = await fmsGet(cfg.live, { [cfg.codeParam]: code, koridor });
    let rute = null;
    try {
      const itemKor = (await fmsKoridor(service, code)).find((k) => String(k.koridor) === String(koridor));
      rute = itemKor ? itemKor.rute : null;
    } catch {}
    const buses = [];
    let skipped = 0;
    for (const item of data || []) {
      const b = fmsNormBus(item, service, code, koridor, rute);
      if (b) buses.push(b);
      else skipped++;
    }
    return { buses, total: buses.length, skipped, empty: data == null };
  });
}

async function fmsAkap() {
  // Semua posisi live AKAP (cache 45 detik).
  return cached("fms:akap", 45, async () => {
    const data = await fmsGet("lastPositionAKAP");
    const buses = [];
    let skipped = 0;
    for (const item of data || []) {
      const b = fmsNormBus(item, "akap", "AKAP");
      if (b) buses.push(b);
      else skipped++;
    }
    return { buses, total: buses.length, skipped };
  });
}

// ---------- Jalur koridor + halte (MOTIS / OSRM) — v1.6.0 ----------
// FMS TIDAK memberi geometri jalur maupun halte (endpoint koridor hanya
// mengembalikan teks: koridor, rute, origin, toward, warna, jam). Jalur
// diambil dari MOTIS (milik Asca, OSM+GTFS) bila ada, kalau tidak dari
// OSRM (rute jalan raya) + halte MOTIS map/stops di dekat garis.
// Paritas dengan proxy/proxy.py; kredensial MOTIS dari environment
// (MOTIS_API_BASE / MOTIS_USER / MOTIS_PASS), tidak pernah dicatat.
const MOTIS_BASE = (process.env.MOTIS_API_BASE || "https://gtmt.nginovasi.id").replace(/\/+$/, "");
const OSRM_URL = "https://router.project-osrm.org/route/v1/driving";

function motisHeaders() {
  const h = { "User-Agent": "nusantara/1.6" };
  const user = process.env.MOTIS_USER;
  const pw = process.env.MOTIS_PASS;
  if (user && pw) h.Authorization = "Basic " + Buffer.from(`${user}:${pw}`).toString("base64");
  return h;
}

async function motisGet(pathName, params, timeoutMs = 30000) {
  let url = MOTIS_BASE + pathName;
  if (params) url += "?" + new URLSearchParams(params).toString();
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(url, { headers: motisHeaders(), signal: ctrl.signal });
    if (!res.ok) throw new Error(`MOTIS ${pathName} HTTP ${res.status}`);
    return await res.json();
  } finally {
    clearTimeout(t);
  }
}

async function motisGeocode(q, n = 5) {
  try {
    const d = await motisGet("/api/v1/geocode", { text: q, numResults: String(n) });
    const arr = Array.isArray(d) ? d : (d.results || []);
    const out = [];
    for (const r of arr) {
      if (typeof r.lat === "number" && typeof r.lon === "number") {
        out.push({ name: r.name, lat: r.lat, lon: r.lon, type: r.type, stopId: r.id,
                   modes: (r.modes || []).map((m) => String(m).toUpperCase()) });
      }
    }
    return out;
  } catch {
    return [];
  }
}

function decodePolyline(s, precision = 6) {
  // Google encoded polyline -> [[lat, lon], ...] (MOTIS pakai precision 6).
  const out = [];
  let lat = 0, lon = 0, i = 0;
  const f = 10 ** precision;
  while (i < s.length) {
    for (let which = 0; which < 2; which++) {
      let shift = 0, res = 0;
      for (;;) {
        const b = s.charCodeAt(i++) - 63;
        res |= (b & 0x1f) << shift;
        shift += 5;
        if (b < 0x20) break;
      }
      const d = (res & 1) ? ~(res >> 1) : (res >> 1);
      if (which === 0) lat += d; else lon += d;
    }
    out.push([lat / f, lon / f]);
  }
  return out;
}

function segDistM(p, a, b) {
  // Jarak (meter) titik p ke segmen a-b, pendekatan equirectangular.
  const lat0 = (p[0] * Math.PI) / 180;
  const xy = (q) => [(q[1] - p[1]) * 111320 * Math.cos(lat0), (q[0] - p[0]) * 110540];
  const [ax, ay] = xy(a);
  const [bx, by] = xy(b);
  const dx = bx - ax, dy = by - ay;
  const l2 = dx * dx + dy * dy;
  const t = l2 === 0 ? 0 : Math.max(0, Math.min(1, (-ax * dx + -ay * dy) / l2));
  return Math.hypot(ax + dx * t, ay + dy * t);
}

function distToPolylineM(p, poly) {
  if (!poly.length) return 1e9;
  if (poly.length === 1) return segDistM(p, poly[0], poly[0]);
  let best = 1e9;
  for (let i = 0; i < poly.length - 1; i++) best = Math.min(best, segDistM(p, poly[i], poly[i + 1]));
  return best;
}

const GENERIC_TERMINAL_WORDS = new Set(["terminal", "halte", "stasiun", "shelter", "pool",
  "tipe", "bus", "kota", "kabupaten", "kab", "provinsi", "prov", "angkutan",
  "umum", "jalan", "jl", "raya", "kelas", "transferpoint", "transit",
  "puskesmas", "bandara", "pelabuhan", "tugu", "simpang", "masjid",
  "kantor", "gedung", "spbu", "empat"]);

function distinctiveTokens(name) {
  // Kata pembeda dari nama terminal: buang kata generik ('terminal',
  // 'halte', ...) yang ada di hampir semua nama dan menyesatkan skor.
  return ((name || "").toLowerCase().match(/[a-z0-9]+/g) || [])
    .filter((w) => !GENERIC_TERMINAL_WORDS.has(w));
}

const cityAnchorCache = new Map();

async function cityAnchor(city) {
  // Koordinat kota/kabupaten layanan (geocode MOTIS) sebagai jangkar:
  // terminal koridor harus berada di dekat kota layanannya. Tanpa jangkar,
  // 'Terminal Pasar Pon' (Banyumas) bisa salah cocok ke 'Terminal
  // Banyumanik' (Semarang) — keduanya STOP+BUS dan sama-sama mengandung
  // kata 'terminal' (kasus nyata TBBS/K1BM, 2026-12-08).
  if (!city) return null;
  const key = city.trim().toLowerCase();
  if (cityAnchorCache.has(key)) return cityAnchorCache.get(key);
  const clean = city.replace("KAB.", "").replace("KOTA", "").replace("Kab.", "").trim().replace(/^[ .]+|[ .]+$/g, "");
  let anchor = null;
  for (const c of await motisGeocode(clean, 3)) {
    if (typeof c.lat === "number") { anchor = c; break; }
  }
  cityAnchorCache.set(key, anchor);
  return anchor;
}

async function pickTerminal(name, city, other = null) {
  // Geocode ujung koridor. Varian query + skor: STOP+BUS didahulukan,
  // kata pembeda nama harus cocok (bukan sekadar 'terminal'), dekat
  // dengan kota layanan dan dengan ujung satunya didahulukan.
  if (!name) return null;
  // Sebagian origin/toward Perintis berupa string koordinat mentah
  // ("3.1959,97.3430") — pakai langsung, jangan di-geocode sebagai nama.
  const cm = String(name).match(/^\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*$/);
  if (cm) {
    const lat = parseFloat(cm[1]), lon = parseFloat(cm[2]);
    if (ID_LAT[0] <= lat && lat <= ID_LAT[1] && ID_LON[0] <= lon && lon <= ID_LON[1]) {
      return { name: String(name), lat, lon, type: "COORD", stopId: null, modes: [] };
    }
  }
  let cityClean = "";
  if (city) cityClean = city.replace("KAB.", "").replace("KOTA", "").replace("Kab.", "").trim().replace(/^[ .]+|[ .]+$/g, "");
  let tokens = distinctiveTokens(name);
  if (!tokens.length) tokens = String(name).toLowerCase().match(/[a-z0-9]+/g) || []; // nama hanya kata generik, mis. "Pelabuhan"
  const distinct = tokens.join(" ");
  const queries = [];
  for (const q of [`${distinct} ${cityClean}`.trim(), `${name} ${cityClean}`.trim(), distinct, name.trim()]) {
    if (q && !queries.includes(q)) queries.push(q);
  }
  if (!name.toLowerCase().startsWith("terminal")) {
    const q = `Terminal ${name} ${cityClean}`.trim();
    if (!queries.includes(q)) queries.push(q);
  }
  const cands = [];
  for (const q of queries) cands.push(...(await motisGeocode(q)));
  if (!cands.length) return null;
  const anchor = await cityAnchor(city);
  const score = (c) => {
    let s = 0;
    if (c.type === "STOP") s += 3;
    if (c.modes.includes("BUS")) s += 2;
    const candTokens = new Set((c.name || "").toLowerCase().match(/[a-z0-9]+/g) || []);
    if (tokens.length) {
      // Kata pembeda harus cocok sebagai kata utuh, bukan substring dan
      // bukan kata generik ("bus" sudah dibuang dari tokens):
      // "Terminal Bus Sinabang" hanya boleh cocok ke kandidat yang
      // benar-benar mengandung "sinabang".
      let hits = tokens.filter((t) => candTokens.has(t)).length;
      if (candTokens.has(tokens.join(""))) hits = tokens.length; // "Gunung Pati" -> "gunungpati"
      if (hits === 0) return -99; // tidak mengandung satu pun kata pembeda -> tolak
      s += 2 * hits;
      if (hits === tokens.length) s += 2;
    }
    if (anchor) {
      const d = Math.hypot((c.lat - anchor.lat) * 111, (c.lon - anchor.lon) * 111);
      if (d <= 50) s += 4;
      else if (d <= 150) s += 2;
      else if (d > 600) return -99; // beda pulau dari kota layanan -> tolak
      else if (d > 300) s -= 2; // koridor rural bisa jauh dari kota layanan (Sinabang ~340 km dari Banda Aceh)
    }
    if (other) {
      const d = Math.hypot((c.lat - other.lat) * 111, (c.lon - other.lon) * 111);
      if (d > 0.5 && d < 300) s += 2;
      else if (d >= 300) s -= 5;
    }
    return s;
  };
  cands.sort((a, b) => score(b) - score(a));
  return score(cands[0]) >= 0 ? cands[0] : null;
}

async function motisPlanBus(a, b, koridor = null) {
  // Rencanakan rute A->B lewat MOTIS; kembalikan leg BUS + polyline + stops
  // dari itinerary pertama yang punya leg BUS, atau null.
  let d;
  try {
    d = await motisGet("/api/v6/plan", {
      fromPlace: a.stopId && a.type === "STOP" ? a.stopId : `${a.lat},${a.lon}`,
      toPlace: b.stopId && b.type === "STOP" ? b.stopId : `${b.lat},${b.lon}`,
      numItineraries: "3", withFares: "false",
    }, 60000);
  } catch {
    return null;
  }
  for (const it of (d.itineraries || [])) {
    for (const leg of (it.legs || [])) {
      if (!["BUS", "TRANSIT"].includes(String(leg.mode).toUpperCase())) continue;
      const lg = leg.legGeometry || {};
      let poly = [];
      try {
        poly = decodePolyline(lg.points || "", Number(lg.precision) || 6);
      } catch {
        poly = [];
      }
      if (poly.length < 2) continue;
      // Leg harus benar-benar koridor ini, bukan leg BUS pertama yang
      // kebetulan lewat (kasus TJI 2B -> leg 3A, 2026-12-08): nama rute
      // GTFS harus cocok dengan kode koridor FMS, dan garisnya harus
      // menjangkau kedua ujung koridor.
      const normRoute = (x) => String(x || "").toLowerCase().replace(/[^a-z0-9]/g, "");
      const kr = normRoute(koridor);
      const lr = normRoute(leg.displayName || leg.routeShortName || "");
      if (kr && lr && !lr.includes(kr) && !kr.includes(lr)) continue;
      if (distToPolylineM([a.lat, a.lon], poly) > 3000
          || distToPolylineM([b.lat, b.lon], poly) > 3000) continue;
      const stops = [];
      const seen = new Set();
      for (const st of [leg.from, ...(leg.intermediateStops || []), leg.to]) {
        if (!st || typeof st !== "object" || st.lat == null) continue;
        const key = st.stopId || `${st.name}|${st.lat.toFixed(4)}|${st.lon.toFixed(4)}`;
        if (seen.has(key)) continue;
        seen.add(key);
        stops.push({ name: st.name || "Halte", lat: st.lat, lon: st.lon, stopId: st.stopId || null });
      }
      return { leg, polyline: poly, stops,
               route: leg.displayName || leg.routeShortName || null,
               agency: leg.agencyName || null };
    }
  }
  return null;
}

async function motisStopsNear(poly, maxM = 200, cap = 60) {
  // Halte (MOTIS map/stops, berbasis OSM) di dekat garis rute.
  if (poly.length < 2) return [];
  const lats = poly.map((p) => p[0]);
  const lons = poly.map((p) => p[1]);
  let d;
  try {
    d = await motisGet("/api/v6/map/stops", {
      min: `${Math.min(...lats) - 0.03},${Math.min(...lons) - 0.03}`,
      max: `${Math.max(...lats) + 0.03},${Math.max(...lons) + 0.03}`,
    });
  } catch {
    return [];
  }
  const arr = Array.isArray(d) ? d : (d.stops || []);
  const scored = [];
  for (const st of arr) {
    if (st.lat == null) continue;
    const modes = (st.modes || []).map((m) => String(m).toUpperCase());
    const dist = distToPolylineM([st.lat, st.lon], poly);
    if (dist > maxM) continue;
    if (!modes.includes("BUS") && dist > 100) continue;
    scored.push([dist, { name: st.name || "Halte", lat: st.lat, lon: st.lon, stopId: st.stopId || null }]);
  }
  scored.sort((x, y) => x[0] - y[0]);
  const out = [];
  const seen = new Set();
  for (const [, st] of scored) {
    const key = `${st.name.toLowerCase()}|${st.lat.toFixed(4)}|${st.lon.toFixed(4)}`;
    if (seen.has(key)) continue;
    seen.add(key);
    out.push(st);
    if (out.length >= cap) break;
  }
  return out;
}

async function osrmRoute(a, b) {
  // Rute jalan raya via OSRM publik -> polyline [[lat, lon]] atau null.
  const url = `${OSRM_URL}/${a.lon},${a.lat};${b.lon},${b.lat}?overview=full&geometries=geojson`;
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 30000);
  try {
    const res = await fetch(url, { headers: { "User-Agent": UA }, signal: ctrl.signal });
    const d = await res.json();
    const routes = d.routes || [];
    if (!routes.length) return null;
    const coords = routes[0].geometry.coordinates;
    return coords.filter((c) => c.length === 2).map((c) => [c[1], c[0]]);
  } catch {
    return null;
  } finally {
    clearTimeout(t);
  }
}

async function routeMatchesBuses(poly, service, code, koridor) {
  // Garis hasil pencocokan terminal harus cocok dengan posisi bus live
  // koridor ini. Tanpa bus live / bus sedikit: tidak bisa divalidasi,
  // terima. >=3 bus dan <34% dalam 2,5 km dari garis: garis salah tempat.
  if (!poly || poly.length < 2) return false;
  let buses = [];
  try {
    buses = (await fmsLive(service, code, koridor)).buses;
  } catch {
    return true;
  }
  if (buses.length < 3) return true;
  const step = Math.max(1, Math.floor(poly.length / 800));
  const sample = poly.filter((_, i) => i % step === 0);
  const near = buses.filter((bus) => distToPolylineM([bus.lat, bus.lon], sample) <= 2500).length;
  return near / buses.length >= 0.34;
}

async function fmsKoridorRoute(service, code, koridor) {
  // Jalur + halte satu koridor (cache 24 jam). Prioritas: (a) MOTIS GTFS
  // — geometri trayek resmi + halte dari leg BUS; (b) OSRM (rute jalan raya,
  // perkiraan) + halte MOTIS map/stops di dekat garis. AKAP tidak punya
  // koridor dan tidak pernah masuk ke sini.
  return cached(`fms:route:v7:${service}:${code}:${koridor}`, 86400, async () => {
    const korList = await fmsKoridor(service, code);
    const item = korList.find((k) => String(k.koridor) === String(koridor));
    if (!item) {
      return { service, code, koridor, polyline: [], stops: [], source: "none", note: "Koridor tidak ditemukan." };
    }
    const base = { service, code, koridor, rute: item.rute, origin: item.origin, toward: item.toward, color: item.color };
    let city = null;
    try {
      const services = await fmsServices();
      for (const s of services) {
        for (const lay of (s.layanan || [])) {
          if (String(lay.code) === String(code)) city = lay.city;
        }
      }
    } catch {}
    // Pasangan ujung yang dicoba: (origin, toward) dari FMS, lalu ujung
    // teks rute — origin/toward kadang hanya nama kota (TJTM JTM4:
    // Gresik->Lamongan, padahal rutenya Terminal Bunder - Pelabuhan
    // Paciran) atau tidak konsisten dengan rute.
    const pairs = [[item.origin, item.toward]];
    const parts = String(item.rute || "").split(/\s+-\s+/).map((x) => x.trim()).filter(Boolean);
    if (parts.length >= 2) {
      const pair = [parts[0], parts[parts.length - 1]];
      if (JSON.stringify(pair) !== JSON.stringify(pairs[0])) pairs.push(pair);
    }
    let lastNote = "Jalur koridor ini belum tersedia.";
    for (const [aName, bName] of pairs) {
      const a = await pickTerminal(aName, city);
      const b = a ? await pickTerminal(bName, city, a) : null;
      if (!a || !b) {
        lastNote = "Terminal koridor ini tidak ditemukan di peta.";
        continue;
      }
      // Ujung koridor harus masuk akal terhadap bus live-nya:
      // "Asrama Haji" Palembang pernah cocok ke Asrama Haji Jakarta,
      // "Taman Lansia" Solo ke Jawa Timur — garisnya melewati bus di
      // awal sehingga validasi garis saja lolos.
      let liveBuses = [];
      try {
        liveBuses = (await fmsLive(service, code, koridor)).buses;
      } catch {}
      if (liveBuses.length >= 3) {
        const nearestKm = (pt) => Math.min(...liveBuses.map((bus) =>
          Math.hypot((pt.lat - bus.lat) * 111, (pt.lon - bus.lon) * 111)));
        if (nearestKm(a) > 60 || nearestKm(b) > 60) {
          lastNote = "Jalur hasil pencocokan terminal tidak cocok dengan posisi bus live koridor ini, jadi tidak ditampilkan.";
          continue;
        }
      }
      if (Math.hypot((a.lat - b.lat) * 111, (a.lon - b.lon) * 111) < 0.5) {
        // Koridor loop (asal = tujuan): plan A->B akan mengambil leg
        // koridor lain yang salah. Jujur saja: jalur belum tersedia.
        lastNote = "Koridor loop (asal dan tujuan sama) — jalur belum tersedia.";
        continue;
      }
      // (a) MOTIS GTFS
      let res = null;
      try {
        res = await motisPlanBus(a, b, koridor);
      } catch {
        res = null;
      }
      if (res) { // leg GTFS sudah divalidasi nama rute + kedua ujung
        return { ...base, polyline: res.polyline, stops: res.stops, source: "motis-gtfs",
                 note: `Jalur trayek resmi (${res.agency || ""} ${res.route || ""}).`.trim() };
      }
      // (b) OSRM + halte MOTIS di dekat garis
      const poly = await osrmRoute(a, b);
      if (poly && poly.length >= 2) {
        if (!await routeMatchesBuses(poly, service, code, koridor)) {
          lastNote = "Jalur hasil pencocokan terminal tidak cocok dengan posisi bus live koridor ini, jadi tidak ditampilkan.";
          continue;
        }
        const stops = await motisStopsNear(poly);
        return { ...base, polyline: poly, stops, source: "osrm",
                 note: "Jalur = rute jalan raya (perkiraan), bukan trayek resmi." };
      }
    }
    return { ...base, polyline: [], stops: [], source: "none", note: lastNote };
  });
}

// ---------- server ----------
function sendJson(res, obj, code = 200) {
  const body = Buffer.from(JSON.stringify(obj));
  res.writeHead(code, { "Content-Type": "application/json", "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store", "Content-Length": body.length });
  res.end(body);
}
function sendHtml(res, file) {
  fs.readFile(file, (err, body) => {
    if (err) { res.writeHead(404); res.end(); return; }
    res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Length": body.length });
    res.end(body);
  });
}
const server = http.createServer(async (req, res) => {
  try {
    const u = new URL(req.url, "http://localhost");
    const q = u.searchParams;
    if (u.pathname === "/" || u.pathname === "/index.html") {
      return sendHtml(res, path.join(__dirname, "index.html"));
    }
    if (u.pathname === "/api/ships") {
      const bbox = q.get("bbox").split(",").map(Number);
      const zoom = Number(q.get("z") || 6);
      return sendJson(res, await mergeShips(bbox, zoom));
    }
    if (u.pathname === "/api/ports") return sendJson(res, { ports: await ports() });
    if (u.pathname === "/api/airports") return sendJson(res, { airports: await airports() });
    if (u.pathname === "/api/planes") {
      let s, w, n, e;
      try { [s, w, n, e] = q.get("bbox").split(",").map(Number); }
      catch { [s, w, n, e] = [-11, 95, 6, 141]; }
      const bbox = [n, s, w, e];
      const lists = [await fr24(bbox), await opensky(bbox), await readsbGrid(ADSBFI, bbox, "adsb.fi", 45)];
      if (n - s <= 14 && e - w <= 14) lists.push(await readsbGrid(ADSBLOL, bbox, "adsb.lol", 90));
      const planes = mergePlanes(lists);
      const counts = {};
      ["Flightradar24", "OpenSky", "adsb.fi", "adsb.lol"].forEach((name, i) => (counts[name] = lists[i] ? lists[i].length : 0));
      return sendJson(res, { planes, total: planes.length, sources: counts, ts: Math.floor(Date.now() / 1000) });
    }
    if (u.pathname === "/api/bus/services") {
      // Daftar layanan BRT (17), Teman Bus (7), KSPN (15), Perintis (32)
      try {
        const services = await fmsServices();
        return sendJson(res, { services, total_layanan: services.reduce((a, s) => a + s.count, 0), ts: Math.floor(Date.now() / 1000) });
      } catch (e) {
        return sendJson(res, { error: String(e) }, 502);
      }
    }
    if (u.pathname === "/api/bus/koridor") {
      const service = q.get("service") || "";
      const code = q.get("code") || "";
      if (!FMS_SERVICES[service] || !code) {
        return sendJson(res, { error: "butuh ?service=brt|tbs|kspn|perintis&code=..." }, 400);
      }
      try {
        const kor = await fmsKoridor(service, code);
        return sendJson(res, { service, code, koridor: kor, total: kor.length, ts: Math.floor(Date.now() / 1000) });
      } catch (e) {
        return sendJson(res, { error: String(e) }, 502);
      }
    }
    if (u.pathname === "/api/bus/koridor/route") {
      // Jalur + halte satu koridor (v1.6.0, non-AKAP). FMS tidak memberi
      // geometri/halte, jadi diambil dari MOTIS (GTFS bila ada) atau OSRM
      // (rute jalan, perkiraan) — lihat fmsKoridorRoute. AKAP: 400.
      const service = q.get("service") || "";
      const code = q.get("code") || "";
      const koridor = q.get("koridor") || "";
      if (service === "akap") {
        return sendJson(res, { error: "AKAP tidak punya koridor / jalur tetap" }, 400);
      }
      if (!FMS_SERVICES[service] || !code || !koridor) {
        return sendJson(res, { error: "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=..." }, 400);
      }
      try {
        const route = await fmsKoridorRoute(service, code, koridor);
        route.ts = Math.floor(Date.now() / 1000);
        return sendJson(res, route);
      } catch (e) {
        return sendJson(res, { service, code, koridor, polyline: [], stops: [], source: "none",
          note: "Jalur koridor ini belum tersedia: " + String(e).slice(0, 120), ts: Math.floor(Date.now() / 1000) });
      }
    }
    if (u.pathname === "/api/bus/live") {
      const service = q.get("service") || "";
      const code = q.get("code") || "";
      const koridor = q.get("koridor") || "";
      if (!FMS_SERVICES[service] || !code || !koridor) {
        return sendJson(res, { error: "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=..." }, 400);
      }
      try {
        const r = await fmsLive(service, code, koridor);
        return sendJson(res, { service, code, koridor, buses: r.buses, total: r.total, note: r.empty ? "Tidak ada bus live di koridor ini saat dicek." : null, ts: Math.floor(Date.now() / 1000) });
      } catch (e) {
        return sendJson(res, { error: String(e) }, 502);
      }
    }
    if (u.pathname === "/api/bus/akap") {
      // Semua bus AKAP live; opsional ?bbox=S,W,N,E dan ?q= (cari plat/label)
      try {
        const r = await fmsAkap();
        let buses = r.buses;
        if (q.get("bbox")) {
          try {
            const [s, w, n, e] = q.get("bbox").split(",").map(Number);
            buses = buses.filter((b) => s <= b.lat && b.lat <= n && w <= b.lon && b.lon <= e);
          } catch {}
        }
        if (q.get("q")) {
          const needle = q.get("q").toLowerCase();
          buses = buses.filter((b) => [b.plate, b.label, b.jenis, b.jenis_label, b.po].some((v) => (v || "").toLowerCase().includes(needle)));
        }
        return sendJson(res, { buses, total: buses.length, total_live: r.total, ts: Math.floor(Date.now() / 1000) });
      } catch (e) {
        return sendJson(res, { error: String(e) }, 502);
      }
    }
    if (u.pathname === "/api/bus/stream") {
      // SSE bus live (v1.5.0): snapshot tiap 12 detik dari cache live yang
      // sudah ada (30/45 dtk) + heartbeat tiap 6 detik. Satu koneksi = satu
      // interval; dibersihkan saat klien putus (req/res 'close').
      //   /api/bus/stream?service=brt&code=TSMG&koridor=1
      //   /api/bus/stream?service=akap&bbox=S,W,N,E
      const service = q.get("service") || "";
      const code = q.get("code") || "";
      const koridor = q.get("koridor") || "";
      const bbox = q.get("bbox") || "";
      if (service !== "akap" && (!FMS_SERVICES[service] || !code || !koridor)) {
        return sendJson(res, { error: "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=... atau ?service=akap&bbox=..." }, 400);
      }
      res.writeHead(200, { "Content-Type": "text/event-stream", "Cache-Control": "no-cache", Connection: "keep-alive", "Access-Control-Allow-Origin": "*" });
      let closed = false;
      const snapshot = async () => {
        if (service === "akap") {
          const r = await fmsAkap();
          let buses = r.buses;
          if (bbox) {
            try {
              const [s, w, n, e] = bbox.split(",").map(Number);
              buses = buses.filter((b) => s <= b.lat && b.lat <= n && w <= b.lon && b.lon <= e);
            } catch {}
          }
          return { service: "akap", buses, total: buses.length, total_live: r.total, ts: Math.floor(Date.now() / 1000) };
        }
        const r = await fmsLive(service, code, koridor);
        return { service, code, koridor, buses: r.buses, total: r.total, note: r.empty ? "Tidak ada bus live di koridor ini saat dicek." : null, ts: Math.floor(Date.now() / 1000) };
      };
      const emit = (event, obj) => {
        if (closed) return;
        try { res.write(`event: ${event}\ndata: ${JSON.stringify(obj)}\n\n`); } catch { closed = true; }
      };
      const errMsg = (e) => (e && e.message ? e.message : String(e)).slice(0, 200);
      snapshot().then((d) => emit("buses", d)).catch((e) => emit("error", { error: errMsg(e) }));
      let tick = 0;
      const iv = setInterval(async () => {
        if (closed) { clearInterval(iv); return; }
        tick++;
        if (tick % 12 === 0) {
          try { emit("buses", await snapshot()); } catch (e) { emit("error", { error: errMsg(e) }); }
        } else if (tick % 6 === 0) {
          try { res.write(": heartbeat\n\n"); } catch { closed = true; }
        }
      }, 1000);
      const cleanup = () => { closed = true; clearInterval(iv); };
      req.on("close", cleanup);
      res.on("close", cleanup);
      return;
    }
    if (u.pathname === "/health") {
      const health = { ok: true, proxy: "nusantara-node" };
      try {
        const services = await fmsServices();
        health.bus = { ok: true, services: Object.fromEntries(services.map((s) => [s.service, s.count])) };
      } catch (e) {
        health.bus = { ok: false, error: String(e).slice(0, 120) };
      }
      return sendJson(res, health);
    }
    return sendJson(res, { error: "not found" }, 404);
  } catch (e) {
    return sendJson(res, { error: String(e) }, 500);
  }
});
server.listen(PORT, "127.0.0.1", () => {
  console.log(`NUSANTARA lokal (Node): http://localhost:${PORT}`);
  console.log("Buka URL itu di browser — frontend + backend jalan dari satu proses ini.");
});
