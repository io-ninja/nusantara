#!/usr/bin/env python3
"""Jalankan NUSANTARA di lokal (Mac/PC) — tanpa nginx, tanpa install apa pun.

Cara pakai (dua terminal, di folder hasil unzip):
  Terminal 1:  python3 proxy/proxy.py     # backend, di 127.0.0.1:8094
  Terminal 2:  python3 run-local.py       # frontend, di http://localhost:8084

File ini menyajikan index.html + meneruskan /api/* ke backend di :8094,
persis seperti yang dilakukan nginx di VPS (lihat default.conf).
Python 3.7+ saja, tanpa dependensi tambahan."""
import http.server
import os
import socketserver
import urllib.request

PORT = 8084
BACKEND = "http://127.0.0.1:8094"
HERE = os.path.dirname(os.path.abspath(__file__))


class H(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=HERE, **kw)

    def do_GET(self):
        if self.path.startswith("/api/"):
            try:
                req = urllib.request.Request(BACKEND + self.path)
                with urllib.request.urlopen(req, timeout=60) as r:
                    body = r.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self.send_error(502, "backend tidak jalan? jalankan dulu: python3 proxy/proxy.py (%s)" % e)
            return
        return super().do_GET()

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    print("NUSANTARA lokal: http://localhost:%d" % PORT)
    print("Backend harus jalan dulu di terminal lain: python3 proxy/proxy.py")
    socketserver.ThreadingTCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", PORT), H) as srv:
        srv.serve_forever()
