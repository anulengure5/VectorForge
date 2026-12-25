"""Fetch the contiguous float32 arrays from the ANN Benchmarks SIFT1M file."""
import argparse
import concurrent.futures
import hashlib
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import time

URL = "https://ann-benchmarks.com/sift-128-euclidean.hdf5"
ROOT = Path(__file__).resolve().parents[1] / "data"
ROW = 128 * 4
# Pin the exact raw inputs used by the published measurements.
DIGESTS = {
    ("query", 10000): "bf4c4c9db385017e63e7b0a9ccd8e3aab3744a02e053c135e000fa0b1dea2d6f",
    ("base", 1000): "5c8325be64f3214fd1d0235199423eeccbf7eb4ac6a765ca6845f61e88e545e3",
    ("base", 10000): "14a29b145a50cd62bf2b184d88dc7180604dadbb0208fb183ea0e2bf7654ad72",
    ("base", 100000): "d0ad618c42429e9e2261e37e7ecaf042af58e47117ad62d5935457e129d0ab21",
    ("base", 1000000): "ac8e11ed111b09e882bcf0ef1a77ebdd36c89f495bce8fd596603f69c35148e6",
}


def verified(name, count):
    path = ROOT / (name + ".f32")
    if not path.is_file() or path.stat().st_size < count * ROW:
        return False
    digest = hashlib.sha256()
    remaining = count * ROW
    with path.open("rb") as source:
        while remaining:
            block = source.read(min(remaining, 1024 * 1024))
            if not block:
                return False
            digest.update(block)
            remaining -= len(block)
    return digest.hexdigest() == DIGESTS[name, count]


def fetch(start, size):
    end = start + size - 1
    received = bytearray()
    failures = 0
    while failures < 5:
        offset = start + len(received)
        result = subprocess.run([
            "curl", "-fsSL", "--max-time", "45", "--max-filesize", str(end-offset+1),
            "--range", f"{offset}-{end}", "--write-out", "%{http_code}", URL
        ], capture_output=True)
        chunk = result.stdout[:-3]
        if result.stdout[-3:] == b"206" and 0 < len(chunk) <= end-offset+1:
            received.extend(chunk)
            if len(received) == size:
                return bytes(received)
            failures = 0
        else:
            failures += 1
            time.sleep(failures)
    raise RuntimeError(f"Range {start}-{end} failed: {result.stderr.decode(errors='replace')}")


def array_offset(header, rows):
    # Match the contiguous storage message by byte count. Fail closed on layout changes.
    matches = [i for i in range(len(header) - 18)
               if header[i:i+2] == b"\x03\x01" and struct.unpack_from("<Q", header, i+10)[0] == rows * ROW]
    if len(matches) != 1:
        raise ValueError("Unexpected HDF5 layout. Check the SIFT mirror.")
    return struct.unpack_from("<Q", header, matches[0] + 2)[0]


def download(name, offset, count, workers):
    path = ROOT / (name + ".f32")
    blocks = ROOT / "parts"
    blocks.mkdir(exist_ok=True)
    size = count * ROW
    if verified(name, count):
        return
    chunk = 1024 * ROW

    def get_part(pos):
        n = min(chunk, size - pos)
        part = blocks / f"{name}-{pos}-{n}"
        if not part.exists() or part.stat().st_size != n:
            data = fetch(offset + pos, n)
            with tempfile.NamedTemporaryFile(dir=blocks, delete=False) as f:
                f.write(data)
            os.replace(f.name, part)
        return part

    digest = hashlib.sha256()
    output = tempfile.NamedTemporaryFile(dir=ROOT, delete=False)
    try:
        with output, concurrent.futures.ThreadPoolExecutor(workers) as pool:
            for i, part in enumerate(pool.map(get_part, range(0, size, chunk))):
                data = part.read_bytes()
                digest.update(data)
                output.write(data)
                if i % 25 == 0:
                    print(name, output.tell() // ROW, "of", count, flush=True)
        if digest.hexdigest() != DIGESTS[name, count]:
            raise ValueError(f"Unexpected {name} checksum. Check files in {blocks}.")
        os.replace(output.name, path)
    finally:
        Path(output.name).unlink(missing_ok=True)
    print(name, digest.hexdigest(), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--rows", type=int, choices=[1000, 10000, 100000, 1000000], default=1000000)
    args = parser.parse_args()
    ROOT.mkdir(exist_ok=True)
    if verified("base", args.rows) and verified("query", 10000):
        print("Verified local SIFT files")
        raise SystemExit(0)
    header = fetch(0, 4096)
    if not header.startswith(b"\x89HDF") or b"euclidean" not in header:
        raise ValueError("Unexpected SIFT file")
    download("query", array_offset(header, 10000), 10000, args.workers)
    base = array_offset(header, 1000000)
    download("base", base, min(args.rows, 100000), args.workers)
    if args.rows > 100000:
        download("base", base, args.rows, args.workers)
