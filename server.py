"""Local SIFT and TV series discovery lab."""
import argparse
import atexit
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import subprocess
from threading import Lock
from urllib.parse import urlsplit, parse_qs

from build import ROOT, DATA, RESULTS, binary
from discover.service import discovery

DIST = ROOT / "web" / "dist"


def collections():
    available = []
    for path in RESULTS.glob("build-*.json"):
        meta = json.loads(path.read_text())
        if (DATA / f"{meta['rows']}.vf").is_file():
            available.append(meta)
    return sorted(available, key=lambda m: m["rows"])


class Worker:
    def __init__(self):
        self.process = None
        self.size = None
        self.lock = Lock()

    def close(self):
        if self.process:
            self.process.stdin.close()
            self.process.wait()
            self.process.stdout.close()
            self.process = None

    def run(self, size, query, method, k, budget):
        meta = next((m for m in collections() if m["rows"] == size), None)
        if not meta or not 0 <= query < 10000 or not 1 <= k <= 50 or method not in range(4):
            raise ValueError("Check dataset, query number and K.")
        if method == 1 and (not meta["m"] or not k <= budget <= 512):
            raise ValueError("Choose a valid HNSW budget at least as large as K.")
        if method >= 2 and not 1 <= budget <= meta["cells"]:
            raise ValueError("Probe count is outside the index.")
        with self.lock:
            if self.size != size or self.process is None or self.process.poll() is not None:
                self.close()
                self.process = subprocess.Popen(
                    [binary("engine"), DATA / f"{size}.vf", DATA / "query.f32"],
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
                self.size = size
            self.process.stdin.write(f"{query} {method} {k} {budget}\n")
            self.process.stdin.flush()
            line = self.process.stdout.readline()
            if not line:
                raise RuntimeError("Worker failed to load. Check the snapshot and query data.")
            return json.loads(line)


worker = Worker()
atexit.register(worker.close)


class Handler(BaseHTTPRequestHandler):
    def send(self, payload, kind="application/json", status=200):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlsplit(self.path)
        try:
            if url.path == "/api/discover":
                return self.send(discovery().info)
            if url.path == "/api/discover/suggest":
                return self.send(discovery().suggest(parse_qs(url.query).get("q",[""])[0]))
            if url.path == "/api/discover/search":
                params = parse_qs(url.query, keep_blank_values=True)
                filters = {key:params.get(key,[""])[0] for key in ("language","genre","decade")}
                return self.send(discovery().search(params["mode"][0],params["q"][0],
                                                    int(params.get("budget",["64"])[0]),
                                                    int(params.get("diversity",["30"])[0]),**filters))
            if url.path == "/api/indexes":
                return self.send(collections())
            if url.path == "/api/benchmarks":
                summary = RESULTS / "summary.json"
                return self.send(summary.read_bytes() if summary.exists() else [])
            if url.path == "/api/recall":
                size = int(parse_qs(url.query)["size"][0])
                return self.send((RESULTS / f"recall-{size}.svg").read_bytes(), "image/svg+xml")
            if url.path == "/api/search":
                params = parse_qs(url.query)
                args = [int(params[key][0]) for key in ("size","query","method","k","budget")]
                return self.send(worker.run(*args))
            path = (DIST / (url.path.lstrip("/") or "index.html")).resolve()
            if not path.is_relative_to(DIST.resolve()) or not path.is_file():
                return self.send({"error": "Missing resource"}, status=HTTPStatus.NOT_FOUND)
            mime = "text/javascript" if path.suffix == ".js" else mimetypes.guess_type(path)[0]
            self.send(path.read_bytes(), mime or "application/octet-stream")
        except (KeyError, ValueError) as exc:
            self.send({"error": str(exc)}, status=400)
        except (RuntimeError, OSError) as exc:
            self.send({"error": str(exc)}, status=500)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8787)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        print(f"VectorForge  http://127.0.0.1:{args.port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            worker.close()
