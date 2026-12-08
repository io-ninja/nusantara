#!/usr/bin/env python3
"""Build NUSANTARA single-file HTML: embed SEPOOR train dataset + komoditas points into template.html."""
import base64, gzip, json, os

BASE = "/home/hatch/workspace/168railway-scrape/data"
KOM_PATH = "/home/hatch/workspace/supoor/data-komoditas/komoditas-points.json"
KOPDES_PATH = "/home/hatch/workspace/kopdes-indonesia/kopdes-points.json"
OUT_DIR = "/home/hatch/workspace/nusantara-app"

def r5(x):
    return round(x, 5) if isinstance(x, float) else x

def main():
    trains_raw = json.load(open(os.path.join(BASE, "gapeka-trains-full.json")))
    routes_raw = json.load(open(os.path.join(BASE, "routes.json")))
    stations_raw = json.load(open(os.path.join(BASE, "stations.json")))
    used_routes = set()
    trains = []
    for t in trains_raw["data"]:
        paths = []
        for p in t.get("paths") or []:
            rid = p.get("route_id")
            try: rid = int(rid) if rid is not None else None
            except (TypeError, ValueError): rid = None
            if rid is not None: used_routes.add(str(rid))
            paths.append([p.get("st_cd"), p.get("st_name"), r5(p.get("lat")), r5(p.get("lng")),
                          p.get("arriv_ms"), p.get("depart_ms"), rid, 1 if p.get("is_pass") else 0])
        trains.append([t.get("tr_cd"), t.get("tr_name"), t.get("tr_type"), t.get("relation"),
                       t.get("depart_ms"), t.get("arriv_ms"), 1 if t.get("is_overnight") else 0, paths])
    routes = {rid: [[r5(c[0]), r5(c[1])] for c in r.get("geometry") or []]
              for rid, r in routes_raw["data"].items() if rid in used_routes}
    stations = [[s.get("station_code"), s.get("station_name"), r5(s.get("latitude")), r5(s.get("longitude"))]
                for s in stations_raw]
    payload = {"trains": trains, "routes": routes, "stations": stations}
    raw = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    b64 = base64.b64encode(gzip.compress(raw, compresslevel=9)).decode("ascii")
    kom_raw = open(KOM_PATH, "rb").read()
    kom_b64 = base64.b64encode(gzip.compress(kom_raw, compresslevel=9)).decode("ascii")
    kopdes_raw = open(KOPDES_PATH, "rb").read()
    kopdes = json.loads(kopdes_raw)
    kopdes_b64 = base64.b64encode(gzip.compress(kopdes_raw, compresslevel=9)).decode("ascii")
    template = open(os.path.join(OUT_DIR, "template.html"), encoding="utf-8").read()
    assert "__DATA_B64__" in template and "__KOM_B64__" in template and "__KOPDES_B64__" in template and "__KOPDES_TOTAL__" in template
    html = template.replace("__DATA_B64__", b64).replace("__KOM_B64__", kom_b64)
    html = html.replace("__KOPDES_B64__", kopdes_b64).replace("__KOPDES_TOTAL__", str(len(kopdes["kopdes"])))
    open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8").write(html)
    by_src = kopdes["meta"].get("by_sumber_koordinat", {})
    print(f"trains {len(trains)} routes {len(routes)} stations {len(stations)} kopdes {len(kopdes['kopdes'])} (portal {by_src.get('portal', 0)}, titik_gerai {by_src.get('titik_gerai', 0)}) index {len(html)/1e6:.2f} MB")

if __name__ == "__main__":
    main()
