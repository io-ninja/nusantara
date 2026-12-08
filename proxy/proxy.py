#!/usr/bin/env python3
"""NUSANTARA proxy (standalone): kapal + pesawat + bus untuk nusantara.i-o.my.id.

Salinan mandiri dari logika proxy SEGARA (MarineTraffic + Open Waters + PELNI +
BMKG) dan ANGKASA (Flightradar24 + OpenSky + adsb.fi + adsb.lol + OurAirports),
digabung dalam satu proses supaya NUSANTARA tidak bergantung pada proxy SEGARA
(:8092) maupun ANGKASA (:8093). Perubahan di proxy asal TIDAK otomatis masuk ke
sini — sinkronkan manual bila perlu. Pemakaian pribadi.

Bus live ditambah 2026-12-08 dari API MitraDarat FMS (Ditjen Hubdat/Kemenhub):
BRT Nusantara, Teman Bus, KSPN, Perintis, AKAP — lihat bagian "Bus" di bawah.
Kredensial FMS hanya dari env FMS_EMAIL / FMS_PASSWORD (file .env mode 600 di
VPS); token JWT tidak pernah dicetak/disimpan, hanya dipakai in-memory."""
import json, math, os, time, threading, urllib.request, urllib.parse, http.cookiejar, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
MT_REF = "https://www.marinetraffic.com/en/ais/home/centerx:116.0/centery:-6.7/zoom:6"
MT_HEADERS = {
    "User-Agent": UA,
    "Accept": "application/json, text/javascript, */*; q=0.01",
    "X-Requested-With": "XMLHttpRequest",
    "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin",
    "Referer": MT_REF,
}
TYPE_MAP = {  # SHIPTYPE MarineTraffic -> (kategori, label)
    "0": ("unknown", "Tidak Diketahui"), "1": ("other", "Lainnya"),
    "2": ("fishing", "Nelayan"), "3": ("tug", "Tunda & Khusus"),
    "4": ("hsc", "Kapal Cepat"), "6": ("passenger", "Penumpang"),
    "7": ("cargo", "Kargo"), "8": ("tanker", "Tanker"), "9": ("pleasure", "Pesiar"),
}

cache = {}
cache_lock = threading.Lock()
def cached(key, ttl, fn):
    now = time.time()
    with cache_lock:
        hit = cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    val = fn()
    with cache_lock:
        cache[key] = (now, val)
    return val

# ---------- MarineTraffic ----------
mt_jar = http.cookiejar.CookieJar()
mt_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(mt_jar))
mt_lock = threading.Lock()
mt_warmed = [0.0]

def mt_warm():
    if time.time() - mt_warmed[0] < 600:
        return
    try:
        req = urllib.request.Request(MT_REF, headers={"User-Agent": UA})
        mt_opener.open(req, timeout=20).read()
        mt_warmed[0] = time.time()
    except Exception:
        pass

def mt_fetch_tile(z, x, y):
    def go():
        with mt_lock:
            mt_warm()
            url = f"https://www.marinetraffic.com/getData/get_data_json_4/z:{z}/X:{x}/Y:{y}/station:0"
            req = urllib.request.Request(url, headers=MT_HEADERS)
            try:
                raw = mt_opener.open(req, timeout=25).read().decode("utf-8", "ignore")
                d = json.loads(raw)
                return d.get("data", {}).get("rows", []) or []
            except Exception:
                mt_warmed[0] = 0.0
                return []
    return cached(f"mt:{z}:{x}:{y}", 45, go)

def tile_xy(lat, lon, z):
    """Grid data MarineTraffic pada zoom z = slippy zoom z-1."""
    n = 2 ** max(z - 1, 0)
    x = int((lon + 180) / 360 * n)
    latr = math.radians(max(min(lat, 85), -85))
    y = int((1 - math.log(math.tan(latr) + 1 / math.cos(latr)) / math.pi) / 2 * n)
    return max(0, min(x, n - 1)), max(0, min(y, n - 1))

def mt_ships(bbox, zoom):
    latmin, lonmin, latmax, lonmax = bbox
    z = max(4, min(int(zoom), 12))
    while True:
        x0, y1 = tile_xy(latmin, lonmin, z)
        x1, y0 = tile_xy(latmax, lonmax, z)
        tiles = [(x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]
        if len(tiles) <= 20 or z <= 3:
            break
        z -= 1
    ships = {}
    for (x, y) in tiles:
        for r in mt_fetch_tile(z, x, y):
            try:
                lat, lon = float(r["LAT"]), float(r["LON"])
            except Exception:
                continue
            if not (latmin - 0.5 <= lat <= latmax + 0.5 and lonmin - 0.5 <= lon <= lonmax + 0.5):
                continue
            sid = str(r.get("SHIP_ID") or f"{r.get('SHIPNAME')}:{lat}:{lon}")
            cat, label = TYPE_MAP.get(str(r.get("SHIPTYPE")), ("unknown", "Tidak Diketahui"))
            def num(v, div=1):
                try: return float(v) / div
                except Exception: return None
            ships[sid] = {
                "id": "mt:" + sid, "name": (r.get("SHIPNAME") or "").strip() or "(tanpa nama)",
                "lat": lat, "lon": lon, "sog": num(r.get("SPEED"), 10), "cog": num(r.get("COURSE")),
                "heading": num(r.get("HEADING")), "type": cat, "typeLabel": label,
                "flag": r.get("FLAG"), "dest": (r.get("DESTINATION") or "").strip() or None,
                "length": num(r.get("LENGTH")), "width": num(r.get("WIDTH")), "dwt": num(r.get("DWT")),
                "elapsedMin": num(r.get("ELAPSED")), "mmsi": None, "sources": ["MarineTraffic"],
            }
    return ships

# ---------- Open Waters AIS ----------
def ow_fetch_chunk(bbox):
    def go():
        latmin, lonmin, latmax, lonmax = bbox
        url = "https://ais.openwaters.io/v1/vessels?" + urllib.parse.urlencode({"bbox": f"{latmin},{lonmin},{latmax},{lonmax}"})
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            d = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore"))
            return d.get("features", []) or []
        except Exception:
            return []
    return cached(f"ow:{bbox}", 45, go)

def ow_ships(bbox):
    latmin, lonmin, latmax, lonmax = bbox
    # batas anon 100 derajat persegi: pecah per <=8x8 derajat
    chunks = []
    la = latmin
    while la < latmax:
        lo = lonmin
        while lo < lonmax:
            chunks.append((la, lo, min(la + 8, latmax), min(lo + 8, lonmax)))
            lo += 8
        la += 8
    ships = {}
    for c in chunks[:12]:
        for f in ow_fetch_chunk(c):
            p = f.get("properties", {}) or {}
            coords = (f.get("geometry", {}) or {}).get("coordinates") or [None, None]
            if coords[0] is None or not p.get("mmsi"):
                continue
            mmsi = str(p["mmsi"])
            seen = p.get("seen")
            elapsed = None
            if seen:
                try:
                    t = time.strptime(seen, "%Y-%m-%dT%H:%M:%SZ")
                    elapsed = max(0, (time.time() - time.mktime(t) - time.timezone) / 60)
                except Exception:
                    pass
            ships[mmsi] = {
                "id": "ow:" + mmsi, "name": (p.get("name") or "").strip() or "(tanpa nama)",
                "lat": coords[1], "lon": coords[0], "sog": p.get("sog"), "cog": p.get("cog"),
                "heading": p.get("heading"), "type": "unknown", "typeLabel": "Tidak Diketahui",
                "flag": p.get("flag"), "dest": (p.get("destination") or "").strip() or None,
                "length": p.get("length"), "width": p.get("width"), "dwt": None,
                "elapsedMin": elapsed, "mmsi": mmsi, "sources": ["Open Waters AIS"],
                "callsign": p.get("callsign"), "draught": p.get("draught"),
            }
    return ships

# ---------- PELNI (jadwalkapal.id) ----------
def pelni_ships():
    def go():
        try:
            req = urllib.request.Request("https://jadwalkapal.id/api/live/", headers={"User-Agent": UA})
            data = json.loads(urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore"))
            return data if isinstance(data, list) else []
        except Exception:
            return []
    raw = cached("pelni", 120, go)
    ships = {}
    for p in raw:
        if p.get("lat") is None or not p.get("mmsi"):
            continue
        mmsi = str(p["mmsi"])
        ships[mmsi] = {
            "id": "pelni:" + mmsi, "name": "KM " + (p.get("name") or "").strip(),
            "lat": p["lat"], "lon": p["lon"], "sog": p.get("sog"), "cog": p.get("cog"),
            "heading": None, "type": "passenger", "typeLabel": "Penumpang (PELNI)",
            "flag": "ID", "dest": None, "length": None, "width": None, "dwt": None,
            "elapsedMin": (p.get("ais_age_seconds") or 0) / 60 if p.get("ais_age_seconds") else p.get("age_min"),
            "mmsi": mmsi, "sources": ["PELNI (jadwalkapal.id)"],
            "pelni": {"status": p.get("status"), "detail": p.get("detail"), "fresh": p.get("ais_fresh"),
                      "track": (p.get("track") or {}).get("points")},
        }
    return ships

# ---------- BMKG ports ----------
def ports():
    def go():
        try:
            url = "https://dataweb.bmkg.go.id/maritim/fisp/multi-api/wilpro_wport_en-id.json"
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            d = json.loads(urllib.request.urlopen(req, timeout=40).read().decode("utf-8", "ignore"))
            out = []
            for f in d.get("features", []):
                g = f.get("geometry", {}) or {}
                if g.get("type") != "Point":
                    continue
                c = g.get("coordinates") or [None, None]
                if c[0] is None:
                    continue
                props = f.get("properties", {}) or {}
                name = props.get("name") or props.get("Name") or props.get("nama") or props.get("NAME") or "Pelabuhan"
                if isinstance(name, dict):
                    name = name.get("id") or name.get("en") or "Pelabuhan"
                out.append({"name": str(name), "lat": c[1], "lon": c[0]})
            return out
        except Exception:
            return []
    return cached("ports", 86400, go)

# ---------- Merge / dedupe ----------
def norm_name(n):
    n = (n or "").upper()
    n = re.sub(r"^(KM|MV|MT|TB|KLM|KMN|SV|PSV|MV\.|KM\.)[\s.\-]*", "", n)
    return re.sub(r"[^A-Z0-9]", "", n)

def dist_km(a, b):
    R = 6371
    dlat = math.radians(b["lat"] - a["lat"]); dlon = math.radians(b["lon"] - a["lon"])
    h = math.sin(dlat/2)**2 + math.cos(math.radians(a["lat"])) * math.cos(math.radians(b["lat"])) * math.sin(dlon/2)**2
    return 2 * R * math.asin(math.sqrt(h))

def merge_ships(bbox, zoom):
    mt = mt_ships(bbox, zoom)
    ow = ow_ships(bbox)
    pelni = pelni_ships()
    by_name = {}
    for s in mt.values():
        by_name.setdefault(norm_name(s["name"]), []).append(s)
    def find_match(ship, max_km):
        for cand in by_name.get(norm_name(ship["name"]), []):
            if dist_km(ship, cand) <= max_km:
                return cand
        return None
    merged = dict(mt)
    for mmsi, s in ow.items():
        m = find_match(s, 3)
        if m:
            m["mmsi"] = mmsi
            m["sources"] = list(dict.fromkeys(m["sources"] + s["sources"]))
            if (s.get("elapsedMin") is not None and (m.get("elapsedMin") is None or s["elapsedMin"] < m["elapsedMin"])):
                m["lat"], m["lon"], m["elapsedMin"] = s["lat"], s["lon"], s["elapsedMin"]
                if s.get("sog") is not None: m["sog"] = s["sog"]
                if s.get("cog") is not None: m["cog"] = s["cog"]
        else:
            merged[s["id"]] = s
            by_name.setdefault(norm_name(s["name"]), []).append(s)
    latmin, lonmin, latmax, lonmax = bbox
    by_mmsi = {s["mmsi"]: s for s in merged.values() if s.get("mmsi")}
    for mmsi, s in pelni.items():
        if not (latmin - 1 <= s["lat"] <= latmax + 1 and lonmin - 1 <= s["lon"] <= lonmax + 1):
            continue
        m = by_mmsi.get(mmsi) or find_match(s, 25)
        if m:
            m["mmsi"] = mmsi
            m["pelni"] = s["pelni"]
            m["type"] = "passenger"; m["typeLabel"] = "Penumpang (PELNI)"
            m["sources"] = list(dict.fromkeys(m["sources"] + s["sources"]))
        else:
            merged[s["id"]] = s
    ships = list(merged.values())
    ships.sort(key=lambda s: (s.get("elapsedMin") is None, s.get("elapsedMin") or 0))
    total = len(ships)
    truncated = total > 3000
    if truncated:
        pelni_ships_out = [s for s in ships if "pelni" in s]
        rest = [s for s in ships if "pelni" not in s][:3000 - len(pelni_ships_out)]
        ships = pelni_ships_out + rest
    return {
        "ships": ships, "total": total, "truncated": truncated,
        "sources": {"MarineTraffic": len(mt), "Open Waters AIS": len(ow), "PELNI": len(pelni)},
        "ts": int(time.time()),
    }

# ---------- Pesawat (dari ANGKASA) ----------
UA_PLANE = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36"
FR24 = "https://data-cloud.flightradar24.com/zones/fcgi/feed.js"
OSKY = "https://opensky-network.org/api/states/all"
ADSBFI = "https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/250"
ADSBLOL = "https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/250"
AIRPORTS_CSV = "https://davidmegginson.github.io/ourairports-data/airports.csv"

plane_cache = {}  # key -> (ts, data)

def pfetch(url, headers=None, ttl=30, timeout=20):
    now = time.time()
    if url in plane_cache and now - plane_cache[url][0] < ttl:
        return plane_cache[url][1]
    req = urllib.request.Request(url, headers=headers or {"User-Agent": UA_PLANE})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except Exception:
        return plane_cache.get(url, (0, None))[1]
    plane_cache[url] = (now, data)
    return data

def pjfetch(url, headers=None, ttl=30):
    raw = pfetch(url, headers, ttl)
    if not raw: return None
    try: return json.loads(raw)
    except Exception: return None

def fr24(bbox):
    n, s, w, e = bbox
    url = (f"{FR24}?bounds={n},{s},{w},{e}&faa=1&satellite=1&mlat=1&flarm=1&adsb=1"
           f"&gnd=1&air=1&vehicles=0&estimated=1&maxage=14400&gliders=1&stats=0&ems=1")
    d = pjfetch(url, {"User-Agent": UA_PLANE, "Referer": "https://www.flightradar24.com/"}, ttl=10)
    out = []
    if not isinstance(d, dict): return out
    for k, v in d.items():
        if k in ("full_count", "version", "stats") or not isinstance(v, list) or len(v) < 19: continue
        out.append({
            "hex": str(v[0]).lower(), "lat": v[1], "lon": v[2], "track": v[3],
            "alt_ft": v[4], "gs_kt": v[5], "squawk": v[6] or "", "type": v[8] or "",
            "reg": v[9] or "", "ts": v[10], "origin": v[11] or "", "dest": v[12] or "",
            "flight": v[13] or "", "on_ground": bool(v[14]), "vrate_fpm": v[15] or 0,
            "callsign": (v[16] or "").strip(), "airline": v[18] or "", "source": "Flightradar24",
        })
    return out

def opensky(bbox):
    n, s, w, e = bbox
    url = f"{OSKY}?lamin={s}&lomin={w}&lamax={n}&lomax={e}"
    d = pjfetch(url, ttl=900)  # anonymous: 400 kredit/hari, bbox besar = 4 kredit
    out = []
    if not d: return out
    for x in (d.get("states") or []):
        if x[5] is None or x[6] is None: continue
        alt_m = x[13] if x[13] is not None else x[7]
        out.append({
            "hex": str(x[0]).lower(), "lat": x[6], "lon": x[5],
            "track": x[10], "alt_ft": round(alt_m * 3.28084) if alt_m is not None else None,
            "gs_kt": round(x[9] * 1.94384, 1) if x[9] is not None else None,
            "squawk": x[14] or "", "type": "", "reg": "", "ts": x[4] or x[3],
            "origin": "", "dest": "", "flight": "", "on_ground": bool(x[8]),
            "vrate_fpm": round(x[11] * 196.85) if x[11] is not None else 0,
            "callsign": (x[1] or "").strip(), "airline": "", "source": "OpenSky",
        })
    return out

def readsb_grid(base, bbox, source, ttl):
    n, s, w, e = bbox
    pts = []
    lat = s + 1.75
    while lat < n:
        lon = w + 1.75
        while lon < e:
            pts.append((round(lat, 2), round(lon, 2)))
            lon += 3.5
        lat += 3.5
    if not pts: pts = [(round((n+s)/2, 2), round((w+e)/2, 2))]
    if len(pts) > 16: return []
    out = []
    for la, lo in pts:
        d = pjfetch(base.format(lat=la, lon=lo), ttl=ttl)
        if not d: continue
        for a in (d.get("ac") or []):
            if a.get("lat") is None or a.get("lon") is None: continue
            alt = a.get("alt_baro")
            out.append({
                "hex": str(a.get("hex", "")).lower(), "lat": a["lat"], "lon": a["lon"],
                "track": a.get("track"), "alt_ft": alt if isinstance(alt, (int, float)) else 0,
                "gs_kt": a.get("gs"), "squawk": a.get("squawk") or "", "type": a.get("t") or "",
                "reg": a.get("r") or "", "ts": int(time.time() - (a.get("seen_pos") or 0)),
                "origin": "", "dest": "", "flight": "", "on_ground": alt == "ground",
                "vrate_fpm": a.get("baro_rate") or 0,
                "callsign": (a.get("flight") or "").strip(), "airline": "", "source": source,
            })
        time.sleep(0.15)
    return out

def airports():
    raw = pfetch(AIRPORTS_CSV, ttl=86400, timeout=30)
    if not raw: return []
    import csv, io
    out = []
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8", "replace"))):
        if row.get("iso_country") != "ID": continue
        if row.get("type") not in ("large_airport", "medium_airport"): continue
        try:
            out.append({"icao": row["ident"], "iata": row.get("iata_code") or "",
                        "name": row["name"], "city": row.get("municipality") or "",
                        "lat": float(row["latitude_deg"]), "lon": float(row["longitude_deg"]),
                        "type": row["type"]})
        except Exception: continue
    return out

def merge_planes(lists):
    best = {}
    for lst in lists:
        for p in lst:
            h = p["hex"]
            if not h: continue
            cur = best.get(h)
            if cur is None:
                p["sources"] = [p["source"]]
                best[h] = p
            else:
                if p["source"] not in cur["sources"]: cur["sources"].append(p["source"])
                # posisi termuda menang; lengkapi field kosong dari yang lain
                if (p.get("ts") or 0) > (cur.get("ts") or 0):
                    keep_src = cur["sources"]
                    for f in ("origin", "dest", "flight", "airline", "reg", "type"):
                        if not p.get(f) and cur.get(f): p[f] = cur[f]
                    p["sources"] = keep_src
                    best[h] = p
                else:
                    for f in ("origin", "dest", "flight", "airline", "reg", "type"):
                        if not cur.get(f) and p.get(f): cur[f] = p[f]
    return list(best.values())

# ---------- Bus — MitraDarat FMS GPS (Ditjen Hubdat / Kemenhub) ----------
# Sumber: API internal/partner MitraDarat FMS, dibagikan pemilik sebagai curl +
# Postman collection (tidak ada dokumentasi publik). Dites live dari VPS
# 2026-12-08: getToken + 13 endpoint GPS v1 jalan; IP VPS 43.159.43.206 sudah
# di-whitelist untuk akun ini (getToken 401 "IP not allowed" bila IP belum
# terdaftar). Kredensial HANYA dari env FMS_EMAIL / FMS_PASSWORD (file .env
# mode 600 di VPS, dimuat service systemd via EnvironmentFile) — tidak pernah
# di repo, log, atau chat. Token JWT dipakai in-memory saja sebagai header
# Authorization; tidak pernah dicetak/disimpan (di log hanya panjang token).
# Token berlaku 2 jam 24 menit (8640 detik) per expires_in getToken, BUKAN 24 jam.
FMS_BASE = "https://mitradarat-fms.dephub.go.id"
FMS_AUTH_URL = FMS_BASE + "/api/auth-service/auth/open/getToken"
FMS_API = FMS_BASE + "/api/data-integration-service/gps/v1/"
FMS_TOKEN_TTL = 8640  # 2 jam 24 menit
FMS_TOKEN_REFRESH_BEFORE = 600  # refresh 10 menit sebelum kedaluwarsa
# Batas koordinat Indonesia — dipakai untuk mendeteksi lat/lon yang tertukar.
ID_LAT = (-11.0, 6.0)
ID_LON = (95.0, 141.0)

FMS_SERVICES = {  # service: label + endpoint list/koridor/live + nama param kode
    "brt":      {"label": "BRT Nusantara", "list": "listLayananBRT",
                 "koridor": "koridorBRT", "live": "lastPositionBRT",
                 "code_param": "brt_code", "code_field": "brt_code"},
    "tbs":      {"label": "Teman Bus", "list": "listLayananTBS",
                 "koridor": "koridorTBS", "live": "lastPositionTBS",
                 "code_param": "layanan_code", "code_field": "layanan_code"},
    "kspn":     {"label": "KSPN", "list": "listLayananKSPN",
                 "koridor": "koridorKSPN", "live": "lastPositionKSPN",
                 "code_param": "layanan_code", "code_field": "layanan_code"},
    "perintis": {"label": "Bus Perintis", "list": "listLayananPerintis",
                 "koridor": "koridorPerintis", "live": "lastPositionPerintis",
                 "code_param": "layanan_code", "code_field": "layanan_code"},
}

_fms_lock = threading.Lock()
_fms_token = {"token": None, "exp": 0.0}

def _fms_parse_expiry(expires_in):
    """expires_in getToken berbentuk 'DD-MM-YYYY HH:MM:SS' (WIB) -> epoch."""
    try:
        import calendar
        t = time.strptime(expires_in, "%d-%m-%Y %H:%M:%S")
        return calendar.timegm(t) - 7 * 3600
    except Exception:
        return 0.0

def fms_token(force=False):
    """Token Bearer FMS, di-cache thread-safe; refresh ~10 menit sebelum
    kedaluwarsa (masa berlaku 2j24m)."""
    with _fms_lock:
        now = time.time()
        if (not force and _fms_token["token"]
                and now < _fms_token["exp"] - FMS_TOKEN_REFRESH_BEFORE):
            return _fms_token["token"]
        email = os.environ.get("FMS_EMAIL")
        password = os.environ.get("FMS_PASSWORD")
        if not email or not password:
            raise RuntimeError("FMS_EMAIL / FMS_PASSWORD belum disetel di environment")
        body = urllib.parse.urlencode({"email": email, "password": password}).encode()
        req = urllib.request.Request(
            FMS_AUTH_URL, data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                j = json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            raise RuntimeError(f"getToken FMS gagal: {e}")
        data = (j or {}).get("data") or {}
        token = data.get("token")
        if not token:
            raise RuntimeError(f"getToken FMS tanpa token (success={j.get('success')})")
        exp = _fms_parse_expiry(data.get("expires_in") or "")
        if exp <= now:
            exp = now + FMS_TOKEN_TTL
        _fms_token["token"] = token
        _fms_token["exp"] = exp
        return token

def fms_get(path, params=None):
    """GET ke FMS GPS v1; kembalikan j['data'] (list/dict/None).
    401 -> refresh token sekali lalu ulangi. 'Data Not Found' (data null)
    adalah hasil kosong yang normal, bukan error."""
    url = FMS_API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    for attempt in (False, True):
        token = fms_token(force=attempt)
        req = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + token, "User-Agent": UA})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                j = json.loads(r.read().decode("utf-8", "ignore"))
        except urllib.error.HTTPError as e:
            if e.code == 401 and not attempt:
                continue
            raise RuntimeError(f"FMS {path} HTTP {e.code}")
        except Exception as e:
            raise RuntimeError(f"FMS {path} gagal: {e}")
        return (j or {}).get("data")
    raise RuntimeError(f"FMS {path} gagal setelah refresh token")

def fms_fix_latlon(lat, lon):
    """Koreksi BUG UPSTREAM: di lastPosition BRT & Teman Bus, field latitude /
    longitude TERTUKAR (longitude berisi -7.x, latitude berisi 110.x). AKAP
    sudah benar. Deteksi dari rentang: lat Indonesia [-11, 6], lon [95, 141].
    Bila label terbalik (lat di luar [-11,6] atau lon di luar [95,141]), tukar
    kembali. Koordinat yang sudah benar lolos tanpa perubahan; yang tetap di
    luar Indonesia setelah ditukar dibuang (None, None)."""
    try:
        lat = float(lat); lon = float(lon)
    except (TypeError, ValueError):
        return None, None
    if not (ID_LAT[0] <= lat <= ID_LAT[1]) or not (ID_LON[0] <= lon <= ID_LON[1]):
        lat, lon = lon, lat
    if not (ID_LAT[0] <= lat <= ID_LAT[1]) or not (ID_LON[0] <= lon <= ID_LON[1]):
        return None, None
    return lat, lon

def fms_jenis_label(jenis):
    """Label bahasa sederhana untuk field jenis FMS (mis. AKAP/BARANG)."""
    j = (jenis or "").strip()
    u = j.upper()
    if u == "AKAP":
        return "AKAP (angkutan penumpang antarkota antarprovinsi)"
    if "BARANG" in u:
        return "Barang (angkutan barang)"
    return j or None

def fms_po(raw):
    """Nama PO/perusahaan bila FMS suatu saat menyediakannya.

    Dump raw lastPositionAKAP 2026-12-08 (1.485 bus) hanya berisi
    jenis/plate_number/latitude/longitude/last_update/direct/speed —
    tidak ada field PO/operator/perusahaan, jadi hasil saat ini None.
    Jangan menebak PO dari plat/nomor lambung.
    """
    for key in ("po", "nama_po", "perusahaan", "nama_perusahaan",
                "perusahaan_otobus", "operator", "company", "company_name"):
        v = raw.get(key)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None

def fms_norm_bus(raw, service, layanan=None, koridor=None, rute=None):
    """Normalisasi satu posisi bus ke skema bersama NUSANTARA. Kembalikan None
    bila koordinat tidak bisa dipakai."""
    lat, lon = fms_fix_latlon(raw.get("latitude"), raw.get("longitude"))
    if lat is None:
        return None
    bus = (raw.get("bus") or "").strip()
    plate = (raw.get("plate_number") or "").strip() or None
    label = bus or plate or "(tanpa nama)"
    def num(v):
        try: return float(v)
        except (TypeError, ValueError): return None
    return {
        "id": ":".join(x for x in ["fms", service, layanan or "", koridor or "",
                                   bus or plate or ""] if x),
        "label": label, "bus": bus or None, "plate": plate,
        "service": service, "layanan": layanan, "koridor": koridor, "rute": rute,
        "jenis": (raw.get("jenis") or "").strip() or None,
        "jenis_label": fms_jenis_label(raw.get("jenis")),
        "po": fms_po(raw),
        "lat": lat, "lon": lon,
        "speed": num(raw.get("speed")), "heading": num(raw.get("direct")),
        "last_update": raw.get("last_update"),
    }

def fms_services():
    """Daftar layanan keempat service bus (cache 1 jam)."""
    def go():
        out = []
        for key, cfg in FMS_SERVICES.items():
            data = fms_get(cfg["list"])
            layanan = []
            for item in (data or []):
                if not isinstance(item, dict):
                    continue
                code = item.get(cfg["code_field"]) or None
                # KSPN/Perintis: city kosong di FMS, tapi kode berbentuk
                # "MDN-Medan" / "BNA-Banda Aceh" — sufiksnya kota layanan.
                # Tanpa kota ini jangkar geocode jalur koridor kosong dan
                # terminal bisa salah cocok ke pulau lain (kasus Perintis
                # Sinabang-Sibigo -> Kalimantan, 2026-12-08).
                city = item.get("city")
                if not city and code and "-" in str(code):
                    city = str(code).split("-", 1)[1].replace("-", " ").strip() or None
                try:
                    koridor_count = int(item.get("jml_koridor") or item.get("jml_trayek"))
                except (TypeError, ValueError):
                    koridor_count = None
                layanan.append({
                    "code": code,
                    "name": item.get("nama_layanan") or item.get("bptd_name") or code,
                    "city": city,
                    "bptd": item.get("bptd_name"),
                    "koridor_count": koridor_count,
                    "timezone": item.get("timezone"),
                    # Metro Jabar Trans (TBS): layanan_code null di FMS dan
                    # koridorTBS menolak semua tebakan kode — tandai tidak
                    # tersedia, jangan tampilkan seolah bisa dipilih.
                    "available": bool(code),
                })
            out.append({"service": key, "label": cfg["label"],
                        "count": len(layanan), "layanan": layanan})
        return out
    return cached("fms:services", 3600, go)

def fms_koridor(service, code):
    """Daftar koridor/trayek satu layanan (cache 1 jam)."""
    cfg = FMS_SERVICES[service]
    def go():
        data = fms_get(cfg["koridor"], {cfg["code_param"]: code})
        out = []
        for item in (data or []):
            if not isinstance(item, dict):
                continue
            is_ops = item.get("is_operasional")
            if is_ops is None:
                is_ops = item.get("is_ops")
            out.append({
                "koridor": item.get("koridor"),
                "rute": item.get("rute"),
                "origin": item.get("origin"), "toward": item.get("toward"),
                "color": item.get("color_koridor"),
                "jam_operasional": item.get("jam_operasional") or item.get("jam_ops"),
                "is_operasional": is_ops,
            })
        return out
    return cached(f"fms:koridor:{service}:{code}", 3600, go)

def fms_live(service, code, koridor):
    """Posisi live satu koridor (cache 30 detik). data null dari FMS
    ('Data Not Found') = koridor tanpa bus live, bukan error."""
    cfg = FMS_SERVICES[service]
    def go():
        data = fms_get(cfg["live"], {cfg["code_param"]: code, "koridor": koridor})
        rute = None
        try:
            item_kor = next((k for k in fms_koridor(service, code)
                             if str(k.get("koridor")) == str(koridor)), None)
            rute = item_kor.get("rute") if item_kor else None
        except Exception:
            rute = None
        buses, skipped = [], 0
        for item in (data or []):
            b = fms_norm_bus(item, service, layanan=code, koridor=koridor, rute=rute)
            if b:
                buses.append(b)
            else:
                skipped += 1
        return {"buses": buses, "total": len(buses), "skipped": skipped,
                "empty": data is None}
    return cached(f"fms:live:{service}:{code}:{koridor}", 30, go)

def fms_akap():
    """Semua posisi live AKAP (cache 45 detik)."""
    def go():
        data = fms_get("lastPositionAKAP")
        buses, skipped = [], 0
        for item in (data or []):
            b = fms_norm_bus(item, "akap", layanan="AKAP")
            if b:
                buses.append(b)
            else:
                skipped += 1
        return {"buses": buses, "total": len(buses), "skipped": skipped}
    return cached("fms:akap", 45, go)

# ---------- Jalur koridor + halte (MOTIS / OSRM) ----------
# FMS TIDAK memberi geometri jalur maupun halte (endpoint koridor hanya
# mengembalikan teks: koridor, rute, origin, toward, warna, jam). Jalur
# diambil dari MOTIS (milik Asca, OSM+GTFS) bila ada, kalau tidak dari
# OSRM (rute jalan raya) + halte MOTIS map/stops di dekat garis.
MOTIS_BASE = os.environ.get("MOTIS_API_BASE", "https://gtmt.nginovasi.id").rstrip("/")
OSRM_URL = "https://router.project-osrm.org/route/v1/driving"

def motis_headers():
    h = {"User-Agent": "nusantara/1.6"}
    user = os.environ.get("MOTIS_USER")
    pw = os.environ.get("MOTIS_PASS")
    if user and pw:
        import base64
        h["Authorization"] = "Basic " + base64.b64encode(
            f"{user}:{pw}".encode()).decode()
    return h

def motis_get(path, params=None, timeout=30):
    url = MOTIS_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=motis_headers())
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "ignore"))

def motis_geocode(q, n=5):
    try:
        d = motis_get("/api/v1/geocode", {"text": q, "numResults": str(n)})
    except Exception:
        return []
    arr = d if isinstance(d, list) else (d.get("results") or [])
    out = []
    for r in arr:
        if isinstance(r.get("lat"), (int, float)) and isinstance(r.get("lon"), (int, float)):
            out.append({"name": r.get("name"), "lat": r.get("lat"), "lon": r.get("lon"),
                        "type": r.get("type"), "stopId": r.get("id"),
                        "modes": [str(m).upper() for m in (r.get("modes") or [])]})
    return out

def decode_polyline(s, precision=6):
    """Google encoded polyline -> [[lat, lon], ...] (MOTIS pakai precision 6)."""
    out, lat, lon, i = [], 0, 0, 0
    f = 10 ** precision
    while i < len(s):
        for which in (0, 1):
            shift = res = 0
            while True:
                b = ord(s[i]) - 63
                i += 1
                res |= (b & 0x1F) << shift
                shift += 5
                if b < 0x20:
                    break
            d = ~(res >> 1) if (res & 1) else (res >> 1)
            if which == 0:
                lat += d
            else:
                lon += d
        out.append([lat / f, lon / f])
    return out

def _seg_dist_m(p, a, b):
    """Jarak (meter) titik p ke segmen a-b, pendekatan equirectangular."""
    lat0 = math.radians(p[0])
    def xy(q):
        return ((q[1] - p[1]) * 111320 * math.cos(lat0), (q[0] - p[0]) * 110540)
    ax, ay = xy(a)
    bx, by = xy(b)
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = 0 if l2 == 0 else max(0, min(1, (-ax * dx + -ay * dy) / l2))
    return math.hypot(ax + dx * t, ay + dy * t)

def _dist_to_polyline_m(p, poly):
    if not poly:
        return 1e9
    if len(poly) == 1:
        return _seg_dist_m(p, poly[0], poly[0])
    return min(_seg_dist_m(p, poly[i], poly[i + 1]) for i in range(len(poly) - 1))

_GENERIC_TERMINAL_WORDS = {"terminal", "halte", "stasiun", "shelter", "pool",
                           "tipe", "bus", "kota", "kabupaten", "kab", "provinsi",
                           "prov", "angkutan", "umum", "jalan", "jl", "raya",
                           "kelas", "transferpoint", "transit", "puskesmas",
                           "bandara", "pelabuhan", "tugu", "simpang", "masjid",
                           "kantor", "gedung", "spbu", "empat"}

def _distinctive_tokens(name):
    """Kata pembeda dari nama terminal: buang kata generik ('terminal',
    'halte', ...) yang ada di hampir semua nama dan menyesatkan skor."""
    return [w for w in re.findall(r"[a-z0-9]+", (name or "").lower())
            if w not in _GENERIC_TERMINAL_WORDS]

_city_anchor_cache = {}

def _city_anchor(city):
    """Koordinat kota/kabupaten layanan (geocode MOTIS) sebagai jangkar:
    terminal koridor harus berada di dekat kota layanannya. Tanpa jangkar,
    'Terminal Pasar Pon' (Banyumas) bisa salah cocok ke 'Terminal
    Banyumanik' (Semarang) — keduanya STOP+BUS dan sama-sama mengandung
    kata 'terminal' (kasus nyata TBBS/K1BM, 2026-12-08)."""
    if not city:
        return None
    key = city.strip().lower()
    if key in _city_anchor_cache:
        return _city_anchor_cache[key]
    clean = city.replace("KAB.", "").replace("KOTA", "").replace("Kab.", "").strip(" .")
    anchor = None
    for c in motis_geocode(clean, n=3):
        if isinstance(c.get("lat"), (int, float)):
            anchor = c
            break
    _city_anchor_cache[key] = anchor
    return anchor

def _pick_terminal(name, city, other=None):
    """Geocode ujung koridor. Varian query + skor: STOP+BUS didahulukan,
    kata pembeda nama harus cocok (bukan sekadar 'terminal'), dekat
    dengan kota layanan dan dengan ujung satunya didahulukan."""
    if not name:
        return None
    # Sebagian origin/toward Perintis berupa string koordinat mentah
    # ("3.1959,97.3430") — pakai langsung, jangan di-geocode sebagai nama.
    m = re.match(r"^\s*(-?\d+\.\d+)\s*,\s*(-?\d+\.\d+)\s*$", str(name))
    if m:
        lat, lon = float(m.group(1)), float(m.group(2))
        if ID_LAT[0] <= lat <= ID_LAT[1] and ID_LON[0] <= lon <= ID_LON[1]:
            return {"name": str(name), "lat": lat, "lon": lon,
                    "type": "COORD", "stopId": None, "modes": []}
    city_clean = ""
    if city:
        city_clean = city.replace("KAB.", "").replace("KOTA", "").replace("Kab.", "").strip(" .")
    tokens = _distinctive_tokens(name)
    if not tokens:  # nama hanya kata generik, mis. "Pelabuhan"
        tokens = re.findall(r"[a-z0-9]+", str(name).lower())
    distinct = " ".join(tokens)
    queries = []
    for q in (f"{distinct} {city_clean}".strip(), f"{name} {city_clean}".strip(),
              distinct, name.strip()):
        if q and q not in queries:
            queries.append(q)
    if not name.lower().startswith("terminal"):
        q = f"Terminal {name} {city_clean}".strip()
        if q not in queries:
            queries.append(q)
    cands = []
    for q in queries:
        for c in motis_geocode(q):
            cands.append(c)
    if not cands:
        return None
    anchor = _city_anchor(city)
    def score(c):
        s = 0
        if c["type"] == "STOP":
            s += 3
        if "BUS" in c["modes"]:
            s += 2
        cand_tokens = set(re.findall(r"[a-z0-9]+", (c["name"] or "").lower()))
        if tokens:
            # Kata pembeda harus cocok sebagai kata utuh, bukan substring
            # dan bukan kata generik ("bus" sudah dibuang dari tokens):
            # "Terminal Bus Sinabang" hanya boleh cocok ke kandidat yang
            # benar-benar mengandung "sinabang".
            hits = sum(1 for t in tokens if t in cand_tokens)
            if "".join(tokens) in cand_tokens:  # "Gunung Pati" -> "gunungpati"
                hits = len(tokens)
            if hits == 0:
                return -99  # tidak mengandung satu pun kata pembeda -> tolak
            s += 2 * hits
            if hits == len(tokens):
                s += 2
        if anchor:
            d = math.hypot((c["lat"] - anchor["lat"]) * 111,
                           (c["lon"] - anchor["lon"]) * 111)
            if d <= 50:
                s += 4
            elif d <= 150:
                s += 2
            elif d > 600:
                return -99  # beda pulau dari kota layanan -> tolak
            elif d > 300:
                s -= 2  # koridor rural bisa jauh dari kota layanan (Sinabang ~340 km dari Banda Aceh)
        if other:
            d = math.hypot((c["lat"] - other["lat"]) * 111, (c["lon"] - other["lon"]) * 111)
            if 0.5 < d < 300:
                s += 2
            elif d >= 300:
                s -= 5
        return s
    cands.sort(key=score, reverse=True)
    return cands[0] if score(cands[0]) >= 0 else None

def _motis_plan_bus(a, b, koridor=None):
    """Rencanakan rute A->B lewat MOTIS; kembalikan (leg BUS, polyline, stops)
    dari itinerary pertama yang punya leg BUS, atau None."""
    try:
        d = motis_get("/api/v6/plan", {
            "fromPlace": a["stopId"] if a.get("stopId") and a["type"] == "STOP" else f"{a['lat']},{a['lon']}",
            "toPlace": b["stopId"] if b.get("stopId") and b["type"] == "STOP" else f"{b['lat']},{b['lon']}",
            "numItineraries": "3", "withFares": "false"}, timeout=60)
    except Exception:
        return None
    for it in (d.get("itineraries") or []):
        for leg in (it.get("legs") or []):
            if str(leg.get("mode")).upper() not in ("BUS", "TRANSIT"):
                continue
            lg = leg.get("legGeometry") or {}
            pts = lg.get("points") or ""
            try:
                poly = decode_polyline(pts, int(lg.get("precision") or 6))
            except Exception:
                poly = []
            if len(poly) < 2:
                continue
            # Leg harus benar-benar koridor ini, bukan leg BUS pertama
            # yang kebetulan lewat (kasus TJI 2B -> leg 3A, 2026-12-08):
            # nama rute GTFS harus cocok dengan kode koridor FMS, dan
            # garisnya harus menjangkau kedua ujung koridor.
            leg_route = leg.get("displayName") or leg.get("routeShortName") or ""
            def _norm_route(x):
                return re.sub(r"[^a-z0-9]", "", str(x or "").lower())
            kr, lr = _norm_route(koridor), _norm_route(leg_route)
            if kr and lr and kr not in lr and lr not in kr:
                continue
            if (_dist_to_polyline_m((a["lat"], a["lon"]), poly) > 3000
                    or _dist_to_polyline_m((b["lat"], b["lon"]), poly) > 3000):
                continue
            stops, seen = [], set()
            for st in [leg.get("from")] + list(leg.get("intermediateStops") or []) + [leg.get("to")]:
                if not isinstance(st, dict) or st.get("lat") is None:
                    continue
                key = st.get("stopId") or (st.get("name"), round(st["lat"], 4), round(st["lon"], 4))
                if key in seen:
                    continue
                seen.add(key)
                stops.append({"name": st.get("name") or "Halte", "lat": st["lat"],
                              "lon": st["lon"], "stopId": st.get("stopId")})
            return {"leg": leg, "polyline": poly, "stops": stops,
                    "route": leg.get("displayName") or leg.get("routeShortName"),
                    "agency": leg.get("agencyName")}
    return None

def _motis_stops_near(poly, max_m=200, cap=60):
    """Halte (MOTIS map/stops, berbasis OSM) di dekat garis rute."""
    if len(poly) < 2:
        return []
    lats = [p[0] for p in poly]
    lons = [p[1] for p in poly]
    try:
        d = motis_get("/api/v6/map/stops", {
            "min": f"{min(lats) - 0.03},{min(lons) - 0.03}",
            "max": f"{max(lats) + 0.03},{max(lons) + 0.03}"}, timeout=30)
    except Exception:
        return []
    arr = d if isinstance(d, list) else (d.get("stops") or [])
    scored = []
    for st in arr:
        if st.get("lat") is None:
            continue
        modes = [str(m).upper() for m in (st.get("modes") or [])]
        dist = _dist_to_polyline_m((st["lat"], st["lon"]), poly)
        if dist > max_m:
            continue
        if "BUS" not in modes and dist > 100:
            continue
        scored.append((dist, {"name": st.get("name") or "Halte", "lat": st["lat"],
                              "lon": st["lon"], "stopId": st.get("stopId")}))
    scored.sort(key=lambda t: t[0])
    out, seen = [], set()
    for _, st in scored:
        key = (st["name"].lower(), round(st["lat"], 4), round(st["lon"], 4))
        if key in seen:
            continue
        seen.add(key)
        out.append(st)
        if len(out) >= cap:
            break
    return out

def _osrm_route(a, b):
    """Rute jalan raya via OSRM publik -> polyline [[lat, lon]] atau None."""
    url = (f"{OSRM_URL}/{a['lon']},{a['lat']};{b['lon']},{b['lat']}"
           "?overview=full&geometries=geojson")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read().decode("utf-8", "ignore"))
        routes = d.get("routes") or []
        if not routes:
            return None
        coords = routes[0]["geometry"]["coordinates"]
        return [[c[1], c[0]] for c in coords if len(c) == 2]
    except Exception:
        return None

def _route_matches_buses(poly, service, code, koridor):
    """Garis hasil pencocokan terminal harus cocok dengan posisi bus live
    koridor ini. Tanpa bus live / bus sedikit: tidak bisa divalidasi,
    terima. >=3 bus dan <34% dalam 2,5 km dari garis: garis salah tempat."""
    if not poly or len(poly) < 2:
        return False
    try:
        buses = fms_live(service, code, koridor)["buses"]
    except Exception:
        return True
    if len(buses) < 3:
        return True
    step = max(1, len(poly) // 800)
    sample = poly[::step]
    near = sum(1 for bus in buses
               if _dist_to_polyline_m((bus["lat"], bus["lon"]), sample) <= 2500)
    return near / len(buses) >= 0.34

def fms_koridor_route(service, code, koridor):
    """Jalur + halte satu koridor (cache 24 jam). Prioritas: (a) MOTIS GTFS
    — geometri trayek resmi + halte dari leg BUS; (b) OSRM (rute jalan raya,
    perkiraan) + halte MOTIS map/stops di dekat garis. AKAP tidak punya
    koridor dan tidak pernah masuk ke sini."""
    def go():
        kor_list = fms_koridor(service, code)
        item = next((k for k in kor_list if str(k.get("koridor")) == str(koridor)), None)
        if not item:
            return {"service": service, "code": code, "koridor": koridor,
                    "polyline": [], "stops": [], "source": "none",
                    "note": "Koridor tidak ditemukan."}
        base = {"service": service, "code": code, "koridor": koridor,
                "rute": item.get("rute"), "origin": item.get("origin"),
                "toward": item.get("toward"), "color": item.get("color")}
        city = None
        try:
            for s in fms_services():
                for lay in (s.get("layanan") or []):
                    if str(lay.get("code")) == str(code):
                        city = lay.get("city")
        except Exception:
            pass
        # Pasangan ujung yang dicoba: (origin, toward) dari FMS, lalu
        # ujung teks rute — origin/toward kadang hanya nama kota
        # (TJTM JTM4: Gresik->Lamongan, padahal rutenya Terminal Bunder
        # - Pelabuhan Paciran) atau tidak konsisten dengan rute.
        pairs = [(item.get("origin"), item.get("toward"))]
        rute = item.get("rute") or ""
        parts = [x.strip() for x in re.split(r"\s+-\s+", rute) if x.strip()]
        if len(parts) >= 2:
            pair = (parts[0], parts[-1])
            if pair not in pairs:
                pairs.append(pair)
        last_note = "Jalur koridor ini belum tersedia."
        for a_name, b_name in pairs:
            a = _pick_terminal(a_name, city)
            b = _pick_terminal(b_name, city, other=a) if a else None
            if not a or not b:
                last_note = "Terminal koridor ini tidak ditemukan di peta."
                continue
            # Ujung koridor harus masuk akal terhadap bus live-nya:
            # "Asrama Haji" Palembang pernah cocok ke Asrama Haji
            # Jakarta, "Taman Lansia" Solo ke Jawa Timur — garisnya
            # melewati bus di awal sehingga validasi garis saja lolos.
            try:
                live_buses = fms_live(service, code, koridor)["buses"]
            except Exception:
                live_buses = []
            if len(live_buses) >= 3:
                def _nearest_km(pt):
                    return min(math.hypot((pt["lat"] - bus["lat"]) * 111,
                                          (pt["lon"] - bus["lon"]) * 111)
                               for bus in live_buses)
                if _nearest_km(a) > 60 or _nearest_km(b) > 60:
                    last_note = ("Jalur hasil pencocokan terminal tidak cocok dengan "
                                 "posisi bus live koridor ini, jadi tidak ditampilkan.")
                    continue
            if math.hypot((a["lat"] - b["lat"]) * 111, (a["lon"] - b["lon"]) * 111) < 0.5:
                # Koridor loop (asal = tujuan): plan A->B akan mengambil
                # leg koridor lain yang salah. Jujur: belum tersedia.
                last_note = "Koridor loop (asal dan tujuan sama) — jalur belum tersedia."
                continue
            # (a) MOTIS GTFS
            try:
                res = _motis_plan_bus(a, b, koridor=koridor)
            except Exception:
                res = None
            if res:  # leg GTFS sudah divalidasi nama rute + kedua ujung
                return {**base, "polyline": res["polyline"], "stops": res["stops"],
                        "source": "motis-gtfs",
                        "note": (f"Jalur trayek resmi ({res.get('agency') or ''} "
                                 f"{res.get('route') or ''}).".strip())}
            # (b) OSRM + halte MOTIS di dekat garis
            poly = _osrm_route(a, b)
            if poly and len(poly) >= 2:
                if not _route_matches_buses(poly, service, code, koridor):
                    last_note = ("Jalur hasil pencocokan terminal tidak cocok dengan "
                                 "posisi bus live koridor ini, jadi tidak ditampilkan.")
                    continue
                stops = _motis_stops_near(poly)
                return {**base, "polyline": poly, "stops": stops, "source": "osrm",
                        "note": "Jalur = rute jalan raya (perkiraan), bukan trayek resmi."}
        return {**base, "polyline": [], "stops": [], "source": "none",
                "note": last_note}
    return cached(f"fms:route:v7:{service}:{code}:{koridor}", 86400, go)

class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass
    def send_json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def send_html(self, path):
        try:
            with open(path, "rb") as f:
                body = f.read()
        except OSError:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def stream_buses(self, service, code, koridor, bbox):
        """SSE bus live: snapshot tiap 12 detik + heartbeat tiap 6 detik.

        Snapshot diambil dari cache live yang sudah ada (fms_live 30 dtk /
        fms_akap 45 dtk) — koneksi SSE tidak pernah memukul FMS langsung,
        jadi 100 klien pun tetap hemat kuota upstream. Error upstream sesaat
        dikirim sebagai event 'error' dan stream tetap hidup (coba lagi di
        tick berikut); bila snapshot pertama gagal, kirim error lalu tutup
        supaya frontend jatuh ke polling. Putusnya koneksi klien terdeteksi
        saat tulis gagal (BrokenPipe/ConnectionReset) lalu thread selesai
        dengan bersih."""
        def snapshot():
            if service == "akap":
                res = fms_akap()
                buses = res["buses"]
                if bbox:
                    try:
                        s, w, n, e = [float(x) for x in bbox.split(",")]
                        buses = [b for b in buses
                                 if s <= b["lat"] <= n and w <= b["lon"] <= e]
                    except Exception:
                        pass
                return {"service": "akap", "buses": buses, "total": len(buses),
                        "total_live": res["total"], "ts": int(time.time())}
            res = fms_live(service, code, koridor)
            return {"service": service, "code": code, "koridor": koridor,
                    "buses": res["buses"], "total": res["total"],
                    "note": "Tidak ada bus live di koridor ini saat dicek." if res["empty"] else None,
                    "ts": int(time.time())}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        def emit(event, obj):
            payload = ("event: %s\ndata: %s\n\n" % (event, json.dumps(obj))).encode()
            self.wfile.write(payload)
            self.wfile.flush()
        try:
            emit("buses", snapshot())
        except Exception as e:
            try:
                emit("error", {"error": str(e)[:200]})
            except Exception:
                pass
            return
        tick = 0
        try:
            while True:
                time.sleep(1)
                tick += 1
                if tick % 12 == 0:
                    try:
                        emit("buses", snapshot())
                    except Exception as e:
                        emit("error", {"error": str(e)[:200]})
                elif tick % 6 == 0:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception:
            pass
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                # Sajikan frontend (1 file) langsung dari backend — untuk jalan
                # lokal cukup: python3 proxy/proxy.py, buka http://localhost:8094/
                # Di VPS, nginx yang menyajikan index.html; rute ini tidak dipakai.
                idx = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "index.html")
                self.send_html(os.path.normpath(idx))
            elif u.path == "/api/ships":
                bbox = [float(v) for v in q["bbox"][0].split(",")]
                zoom = float(q.get("z", ["6"])[0])
                self.send_json(merge_ships(bbox, zoom))
            elif u.path == "/api/ports":
                self.send_json({"ports": ports()})
            elif u.path == "/api/airports":
                self.send_json({"airports": airports()})
            elif u.path == "/api/planes":
                try:
                    s, w, n, e = [float(x) for x in q["bbox"][0].split(",")]
                except Exception:
                    s, w, n, e = -11, 95, 6, 141
                bbox = (n, s, w, e)
                lists = [fr24(bbox), opensky(bbox),
                         readsb_grid(ADSBFI, bbox, "adsb.fi", 45)]
                if (n - s) <= 14 and (e - w) <= 14:
                    lists.append(readsb_grid(ADSBLOL, bbox, "adsb.lol", 90))
                planes = merge_planes(lists)
                counts = {}
                for lst, name in zip(lists, ["Flightradar24", "OpenSky", "adsb.fi", "adsb.lol"]):
                    counts[name] = len(lst)
                self.send_json({"planes": planes, "total": len(planes),
                                "sources": counts, "ts": int(time.time())})
            elif u.path == "/api/bus/services":
                # Daftar layanan BRT (17), Teman Bus (7), KSPN (15), Perintis (32)
                try:
                    services = fms_services()
                    self.send_json({"services": services,
                                    "total_layanan": sum(s["count"] for s in services),
                                    "ts": int(time.time())})
                except Exception as e:
                    self.send_json({"error": str(e)}, 502)
            elif u.path == "/api/bus/koridor":
                service = (q.get("service") or [""])[0]
                code = (q.get("code") or [""])[0]
                if service not in FMS_SERVICES or not code:
                    self.send_json({"error": "butuh ?service=brt|tbs|kspn|perintis&code=..."}, 400)
                else:
                    try:
                        kor = fms_koridor(service, code)
                        self.send_json({"service": service, "code": code,
                                        "koridor": kor, "total": len(kor),
                                        "ts": int(time.time())})
                    except Exception as e:
                        self.send_json({"error": str(e)}, 502)
            elif u.path == "/api/bus/koridor/route":
                # Jalur + halte satu koridor (v1.6.0, non-AKAP). FMS tidak
                # memberi geometri/halte, jadi diambil dari MOTIS (GTFS bila
                # ada) atau OSRM (rute jalan, perkiraan) — lihat fms_koridor_route.
                # AKAP tidak punya koridor: 400.
                service = (q.get("service") or [""])[0]
                code = (q.get("code") or [""])[0]
                koridor = (q.get("koridor") or [""])[0]
                if service == "akap":
                    self.send_json({"error": "AKAP tidak punya koridor / jalur tetap"}, 400)
                elif service not in FMS_SERVICES or not code or not koridor:
                    self.send_json({"error": "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=..."}, 400)
                else:
                    try:
                        route = fms_koridor_route(service, code, koridor)
                        route["ts"] = int(time.time())
                        self.send_json(route)
                    except Exception as e:
                        self.send_json({"service": service, "code": code, "koridor": koridor,
                                        "polyline": [], "stops": [], "source": "none",
                                        "note": "Jalur koridor ini belum tersedia: " + str(e)[:120],
                                        "ts": int(time.time())})
            elif u.path == "/api/bus/live":
                service = (q.get("service") or [""])[0]
                code = (q.get("code") or [""])[0]
                koridor = (q.get("koridor") or [""])[0]
                if service not in FMS_SERVICES or not code or not koridor:
                    self.send_json({"error": "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=..."}, 400)
                else:
                    try:
                        res = fms_live(service, code, koridor)
                        self.send_json({"service": service, "code": code,
                                        "koridor": koridor, "buses": res["buses"],
                                        "total": res["total"],
                                        "note": "Tidak ada bus live di koridor ini saat dicek." if res["empty"] else None,
                                        "ts": int(time.time())})
                    except Exception as e:
                        self.send_json({"error": str(e)}, 502)
            elif u.path == "/api/bus/stream":
                # SSE bus live (v1.5.0): snapshot posisi tiap 12 detik dari cache
                # live yang sudah ada (30/45 dtk) + heartbeat tiap 6 detik.
                # Satu koneksi = satu thread (ThreadingHTTPServer); tutup dari
                # frontend saat layer bus mati / tab hidden. Format event sama
                # seperti /api/bus/live dan /api/bus/akap supaya frontend bisa
                # memakai normBusList yang sama. Contoh:
                #   /api/bus/stream?service=brt&code=TSMG&koridor=1
                #   /api/bus/stream?service=akap&bbox=S,W,N,E
                service = (q.get("service") or [""])[0]
                code = (q.get("code") or [""])[0]
                koridor = (q.get("koridor") or [""])[0]
                bbox = (q.get("bbox") or [""])[0] or None
                if service != "akap" and (service not in FMS_SERVICES or not code or not koridor):
                    self.send_json({"error": "butuh ?service=brt|tbs|kspn|perintis&code=...&koridor=... atau ?service=akap&bbox=..."}, 400)
                else:
                    self.stream_buses(service, code, koridor, bbox)
            elif u.path == "/api/bus/akap":
                # Semua bus AKAP live; opsional ?bbox=S,W,N,E dan ?q= (cari plat/label)
                try:
                    res = fms_akap()
                    buses = res["buses"]
                    if "bbox" in q:
                        try:
                            s, w, n, e = [float(x) for x in q["bbox"][0].split(",")]
                            buses = [b for b in buses
                                     if s <= b["lat"] <= n and w <= b["lon"] <= e]
                        except Exception:
                            pass
                    if "q" in q:
                        needle = q["q"][0].lower()
                        buses = [b for b in buses
                                 if needle in (b.get("plate") or "").lower()
                                 or needle in (b.get("label") or "").lower()
                                 or needle in (b.get("jenis") or "").lower()
                                 or needle in (b.get("jenis_label") or "").lower()
                                 or needle in (b.get("po") or "").lower()]
                    self.send_json({"buses": buses, "total": len(buses),
                                    "total_live": res["total"],
                                    "ts": int(time.time())})
                except Exception as e:
                    self.send_json({"error": str(e)}, 502)
            elif u.path == "/health":
                health = {"ok": True, "proxy": "nusantara"}
                try:
                    services = fms_services()
                    health["bus"] = {"ok": True,
                                     "services": {s["service"]: s["count"] for s in services}}
                except Exception as e:
                    health["bus"] = {"ok": False, "error": str(e)[:120]}
                self.send_json(health)
            else:
                self.send_json({"error": "not found"}, 404)
        except Exception as e:
            self.send_json({"error": str(e)}, 500)

if __name__ == "__main__":
    # PORT/HOST bisa diubah lewat env (dipakai Docker; default sama seperti
    # service systemd di VPS). Jangan ubah default tanpa alasan — 127.0.0.1
    # berarti hanya nginx/tunnel lokal yang bisa mencapai backend ini.
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8094"))
    ThreadingHTTPServer((host, port), H).serve_forever()
