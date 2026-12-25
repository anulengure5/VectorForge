"""Fetch every page of the public TVmaze show index into a resumable local cache."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
import hashlib
import json
import os
from pathlib import Path
from threading import Lock
import time
import urllib.request
import urllib.error

ROOT = Path(__file__).resolve().parents[1] / "data" / "tvmaze"
URL = "https://api.tvmaze.com/shows?page="
gate = Lock()
next_request = 0


def fetch(folder, page):
    global next_request
    path = folder / f"{page}.json.gz"
    if path.exists():
        raw = gzip.decompress(path.read_bytes())
        return hashlib.sha256(raw).hexdigest()
    for attempt in range(7):
        with gate:
            time.sleep(max(0, next_request-time.monotonic()))
            next_request = time.monotonic()+0.54
        try:
            req = urllib.request.Request(URL+str(page), headers={
                "User-Agent":"VectorForge/1.0 (student search demo)", "Accept-Encoding":"gzip"})
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
                if r.headers.get("Content-Encoding") == "gzip":
                    raw = gzip.decompress(raw)
            shows = json.loads(raw)
            if not isinstance(shows, list) or len(shows)>250 or any(
                    s["id"]//250 != page for s in shows):
                raise ValueError(f"Invalid page {page}")
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(gzip.compress(raw, compresslevel=2))
            os.replace(tmp, path)
            return hashlib.sha256(raw).hexdigest()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            if exc.code == 429:
                with gate:
                    next_request = time.monotonic()+10
            print("Retry",page,exc.code,flush=True)
        except (OSError, ValueError, EOFError) as exc:
            print("Retry",page,exc,flush=True)
        time.sleep(min(30, 2**attempt))
    raise RuntimeError(f"Rerun download to resume at page {page}")


def download(folder):
    folder.mkdir(exist_ok=True, parents=True)
    hashes = []
    with ThreadPoolExecutor(6) as pool:
        batch = [pool.submit(fetch, folder, i) for i in range(6)]
        while True:
            digest = batch.pop(0).result()
            if digest is None:
                if not hashes or any(job.result() is not None for job in batch):
                    raise ValueError("Unexpected gap in TVmaze catalogue")
                break
            hashes.append(digest)
            if len(hashes)%25==0:
                print(len(hashes),"pages checked",flush=True)
            batch.append(pool.submit(fetch, folder, len(hashes)+len(batch)))
    meta = dict(source=URL, fetched=datetime.now(timezone.utc).isoformat(),
                first404=len(hashes), sha256=hashes)
    update_ids = folder/"update-ids.json"
    if not update_ids.exists():
        req = urllib.request.Request("https://api.tvmaze.com/updates/shows", headers={
            "User-Agent":"VectorForge/1.0 (student search demo)", "Accept-Encoding":"gzip"})
        with urllib.request.urlopen(req,timeout=60) as r:
            data = r.read()
            if r.headers.get("Content-Encoding")=="gzip":
                data = gzip.decompress(data)
        update_ids.write_text(json.dumps(sorted(map(int,json.loads(data)))))
    (folder/"manifest.json").write_text(json.dumps(meta,indent=2))
    (ROOT/"source").write_text(folder.name)
    print("Complete through page",len(hashes)-1,"then 404")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--refresh",action="store_true")
    args = parser.parse_args()
    if args.refresh or not (ROOT/"pending").exists():
        ROOT.mkdir(exist_ok=True,parents=True)
        (ROOT/"pending").write_text(datetime.now(timezone.utc).strftime("release-%Y%m%dT%H%M%SZ"))
    download(ROOT/(ROOT/"pending").read_text())
