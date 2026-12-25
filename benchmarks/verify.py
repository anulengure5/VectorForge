"""Check saved benchmark rankings against source SIFT distances and full-corpus labels."""
import csv
import math
import struct
from pathlib import Path
from download import ROOT, ROW, fetch

RESULTS = Path(__file__).resolve().parents[1] / "results"


def rows(path):
    with path.open(newline="") as file:
        for r in csv.DictReader(file):
            if r["method"] == "Exact" and r["pass"] == "0":
                yield int(r["query"]), list(map(int, r["ids"].split()))


def vector(file, index):
    file.seek(index * ROW)
    return struct.unpack("<128f", file.read(ROW))


def distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def verify():
    with (ROOT / "base.f32").open("rb") as base, (ROOT / "query.f32").open("rb") as queries:
        for n in (1000, 10000, 100000, 1000000):
            path = RESULTS / f"queries-{n}.csv"
            if not path.exists():
                continue
            exact = dict(rows(path))
            if set(exact) != set(range(20, 220)):
                raise ValueError("Missing queries")
            if n < 1000000:
                # Independent scalar Python scans with a full sort.
                for i in (20, 42, 219):
                    query = vector(queries, i)
                    base.seek(0)
                    ranks = sorted((distance(query, struct.unpack("<128f", base.read(ROW))), j)
                                   for j in range(n))
                    if [j for _, j in ranks[:10]] != exact[i]:
                        raise ValueError(f"Incorrect exact IDs at {n} query {i}")
                print(n, "three independent scalar scans passed")
                continue
            labels = ROOT / "labels.bin"
            if not labels.exists():
                labels.write_bytes(fetch(517128288, 220 * 100 * 4))
            raw = labels.read_bytes()
            overlap = 0
            for i, ids in exact.items():
                published = struct.unpack_from("<10i",raw,i*400)
                overlap += len(set(published).intersection(ids))
                query = vector(queries, i)
                actual = [distance(query, vector(base, j)) for j in ids]
                expected = [distance(query, vector(base, j)) for j in published]
                if actual != expected:
                    raise ValueError(f"Distance differs from SIFT ground truth at query {i}")
            print(n, f"all 2,000 distances agree, {overlap}/2000 common IDs including boundary ties")


if __name__ == "__main__":
    verify()
