"""Summarize raw runs and draw the benchmark figures with the Python standard library."""
from collections import defaultdict
import csv
import json
import math
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parents[1] / "results"
METHODS = ["Exact", "HNSW", "IVF-Flat", "IVF-PQ"]
COLORS = ["#242424", "#234fd9", "#b0440a", "#c81a54"]


def summarize(path):
    size = int(path.stem.split("-")[1])
    build = json.loads((ROOT / f"build-{size}.json").read_text())
    base, graph, flat, pq = build["timings"]
    builds = dict(zip(METHODS, [base, base+graph, base+flat, base+flat+pq]))
    groups = defaultdict(list)
    with path.open(newline="") as file:
        for row in csv.DictReader(file):
            groups[row["method"], int(row["budget"]), int(row["workers"])].append(row)
    summary = []
    expected = {(p, q) for p in range(3) for q in range(20, 220)}
    for (method, budget, workers), rows in groups.items():
        if len(rows) != 600 or {(int(r["pass"]), int(r["query"])) for r in rows} != expected:
            raise ValueError(f"Incomplete run in {path}")
        latency = sorted(float(r["us"]) for r in rows)
        walls = {r["pass"]: float(r["wall_s"]) for r in rows}
        ids = {}
        for r in rows:
            key = r["query"]
            if ids.setdefault(key, r["ids"]) != r["ids"]:
                raise ValueError("Inconsistent ranks across passes")
        if workers > 1:
            serial = groups[method, budget, 1]
            if any(ids[r["query"]] != r["ids"] for r in serial):
                raise ValueError("Parallel ranking mismatch")
        sample = rows[0]
        summary.append(dict(size=size, method=method, budget=budget, workers=workers,
                            mean_us=round(mean(latency), 3), p95_us=latency[569],
                            recall=round(mean(int(r["hits"]) for r in rows)/10, 5),
                            qps=round(len(rows)/sum(walls.values()), 1),
                            examined=round(mean(int(r["examined"]) for r in rows), 1),
                            build_s=round(builds[method], 6), index_bytes=int(sample["index_bytes"]),
                            vector_bytes=int(sample["vector_bytes"])))
    baseline = next(r["mean_us"] for r in summary if r["method"] == "Exact")
    for r in summary:
        r["speedup"] = round(baseline / r["mean_us"], 3)
    return summary


def plot(size, rows):
    rows = [r for r in rows if r["workers"] == 1]
    # Logarithmic x axis keeps exact and approximate latencies legible together.
    left = math.floor(math.log10(min(r["mean_us"] for r in rows)))
    right = math.ceil(math.log10(max(r["mean_us"] for r in rows)))
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" width="1080" height="610" font-family="Arial" font-size="16" fill="#151515">',
           '<rect width="100%" height="100%" fill="#fffdf6"/>',
           f'<text x="50" y="45" font-size="24" font-weight="bold">SIFT · {size:,} vectors · Recall@10 vs mean latency</text>',
           '<text x="50" y="76">Labels show efSearch or lists probed. Each point averages 200 queries over three passes.</text>']
    for i in range(6):
        y = 495 - 70*i
        svg.append(f'<path d="M85 {y}H1015" stroke="#dad8ce"/><text x="28" y="{y+6}">{20*i}%</text>')
    for i in range(left, right+1):
        x = 85 + (i-left)*930/(right-left)
        svg.append(f'<path d="M{x} 145V495" stroke="#dad8ce"/><text x="{x}" y="525" text-anchor="middle">{10**i:g}</text>')
    svg.append('<text x="550" y="572" text-anchor="middle">Query time (µs, log scale) · single worker</text>')
    label_boxes = []
    for i, (method, color) in enumerate(zip(METHODS, COLORS)):
        series = sorted((r for r in rows if r["method"] == method), key=lambda r:r["budget"])
        if not series:
            continue
        svg.append(f'<text x="{85+220*i}" y="114" fill="{color}" font-weight="bold">● {method}</text>')
        points = [(85+(math.log10(r["mean_us"])-left)*930/(right-left),495-r["recall"]*350) for r in series]
        coords = " ".join(f"{x},{y}" for x,y in points)
        svg.append(f'<polyline points="{coords}" fill="none" stroke="{color}" stroke-width="2"/>')
        for (x,y), r in zip(points,series):
            svg.append(f'<circle cx="{x}" cy="{y}" r="5" fill="{color}"/>')
            if not r["budget"]:
                continue
            dy = -10
            while any(abs(x-a)<36 and abs(y+dy-b)<17 for a,b in label_boxes):
                dy += 18
            label_boxes.append((x,y+dy))
            svg.append(f'<text x="{x+7}" y="{y+dy}" fill="{color}" font-weight="bold">{r["budget"]}</text>')
    (ROOT / f"recall-{size}.svg").write_text("".join(svg)+"</svg>", encoding="utf8")


def comparison(rows):
    # Compare fixed budgets across dataset sizes, keeping the shared raw vectors visible.
    presets = {"Exact":0, "HNSW":64, "IVF-Flat":16, "IVF-PQ":16}
    selected = [r for r in rows if r["workers"] == 1 and r["budget"] == presets[r["method"]]]
    height = 155+len(selected)*38
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="1160" height="{height}" font-family="Arial" font-size="15">',
           '<rect width="100%" height="100%" fill="#fffdf6"/>',
           '<text x="30" y="40" font-size="23" font-weight="bold">SIFT · HNSW ef 64 · IVF 16 probes · K = 10</text>']
    for i, label in enumerate(["Recall@10", "Speedup ×", "Build time (s)", "Vectors + index (MiB)"]):
        x = 225+i*230
        svg.append(f'<text x="{x}" y="82" font-weight="bold">{label}</text>')
        for j, r in enumerate(selected):
            y=112+j*38
            color=COLORS[METHODS.index(r["method"])]
            if i == 0:
                svg.append(f'<text x="24" y="{y+5}">{r["size"]:,} · {r["method"]}</text>')
            def value(row):
                return [row["recall"], row["speedup"], row["build_s"],
                        (row["vector_bytes"]+row["index_bytes"])/1048576][i]
            scale = max(value(item) for item in selected if item["size"] == r["size"])
            width = 128*value(r)/scale if scale else 0
            svg.append(f'<rect x="{x}" y="{y-8}" width="{width}" height="16" fill="{color}"/>')
            svg.append(f'<text x="{x+width+5}" y="{y+5}">{value(r):.3g}</text>')
    svg.append(f'<text x="24" y="{height-16}">Each bar is scaled to its dataset group. Memory includes retained float32 vectors and IDs.</text></svg>')
    (ROOT / "comparison.svg").write_text("".join(svg),encoding="utf8")


if __name__ == "__main__":
    results = []
    for file in sorted(ROOT.glob("queries-*.csv"), key=lambda p:int(p.stem.split("-")[1])):
        group = summarize(file)
        plot(group[0]["size"], group)
        results.extend(group)
    if not results:
        raise SystemExit("Run build.py bench first")
    comparison(results)
    (ROOT / "summary.json").write_text(json.dumps(results, indent=2),encoding="utf8")
    with (ROOT / "summary.csv").open("w",newline="") as out:
        writer = csv.DictWriter(out, fieldnames=results[0].keys())
        writer.writeheader()
        writer.writerows(results)
