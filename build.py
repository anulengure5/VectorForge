"""Compile the engine, publish verified snapshots, and run benchmark sweeps."""
import argparse
import json
import os
from pathlib import Path
import platform
import subprocess
from contextlib import contextmanager
from uuid import uuid4

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
RESULTS = ROOT / "results"
SUFFIX = ".exe" if os.name == "nt" else ""
FLAGS = ["-std=c++17", "-O3", "-fopenmp-simd", "-pthread", "-Wall", "-Wextra", "-Isrc"]
if SUFFIX:
    FLAGS.append("-static")


def binary(name):
    return DATA / (name + SUFFIX)


def compile_program(name):
    src = Path("tests" if name == "test" else "src") / f"{name}.cpp"
    subprocess.run(["g++", *FLAGS, str(src), "-o", binary(name)], check=True)


@contextmanager
def staging(path):
    # Create siblings to inherit the project's file permissions on Windows.
    temp = path.with_name(f".{path.name}.{uuid4().hex}")
    try:
        yield temp
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def build(n, degree, ef, blocks):
    cells = {1000: 32, 10000: 64, 100000: 256, 1000000: 512}[n]
    with staging(DATA / f"{n}.vf") as snapshot:
        output = subprocess.check_output([binary("build"), DATA / "base.f32", snapshot,
                                          *map(str, (n, degree, ef, cells, blocks))], text=True)
        timings = list(map(float, output.split()))
        metadata = dict(rows=n, dimension=128, m=degree, efConstruction=ef, cells=cells,
                        blocks=blocks, timings=timings, cpu=platform.processor(),
                        platform=platform.platform(), compiler=subprocess.check_output(
                            ["g++", "-dumpversion"], text=True).strip(), flags=FLAGS)
    with staging(RESULTS / f"build-{n}.json") as manifest:
        manifest.write_text(json.dumps(metadata, indent=2), encoding="utf8")


def benchmark(n):
    with staging(RESULTS / f"queries-{n}.csv") as records:
        subprocess.run([binary("engine"), DATA / f"{n}.vf", DATA / "query.f32", records], check=True)


if __name__ == "__main__":
    os.chdir(ROOT)
    DATA.mkdir(exist_ok=True)
    RESULTS.mkdir(exist_ok=True)
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["compile", "index", "bench", "test", "all"])
    parser.add_argument("--sizes", type=int, nargs="+", default=[1000, 10000, 100000])
    parser.add_argument("--degree", type=int, default=12)
    parser.add_argument("--ef", type=int, default=80)
    parser.add_argument("--blocks", type=int, default=16)
    args = parser.parse_args()
    if args.action in ("compile", "all"):
        for program in ["build", "engine", "shows", "test"]:
            compile_program(program)
    if args.action in ("test", "all"):
        subprocess.run([binary("test")], check=True)
    for size in args.sizes:
        if args.action in ("index", "all"):
            build(size, args.degree, args.ef, args.blocks)
        if args.action in ("bench", "all"):
            benchmark(size)
    if args.action in ("bench", "all"):
        import sys
        subprocess.run([sys.executable, "benchmarks/report.py"], check=True)
