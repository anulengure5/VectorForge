"""Compare identical exact scans using the compiler's scalar and SIMD builds."""
from pathlib import Path
import csv
import json
from statistics import median
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from build import DATA, ROOT, RESULTS, FLAGS, binary


def sample(exe):
    request = "".join(f"{q} 0 10 0\n" for q in range(120))
    text = subprocess.check_output([exe, DATA / "100000.vf", DATA / "query.f32"],
                                   text=True, input=request, cwd=ROOT)
    return [json.loads(line) for line in text.splitlines()][20:]


def main():
    scalar = binary("scalar")
    options = [flag for flag in FLAGS if flag != "-fopenmp-simd"]
    subprocess.run(["g++", *options, "-fno-tree-vectorize", "-Wno-unknown-pragmas",
                    "src/engine.cpp", "-o", scalar], check=True, cwd=ROOT)
    passes = []
    for repeat in range(3):
        order = [("scalar", scalar), ("simd", binary("engine"))]
        if repeat % 2:
            order.reverse()
        data = {key: sample(exe) for key, exe in order}
        if not all(len(batch)==100 for batch in data.values()):
            raise ValueError("Missing measurements")
        for i, (a,b) in enumerate(zip(data["scalar"],data["simd"])):
            if a["hits"] != b["hits"]:
                raise ValueError("Scalar and SIMD results differ")
            passes.append((repeat,i+20,a["us"],b["us"]))
    with (RESULTS / "simd.csv").open("w",newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["pass","query","scalar_us","simd_us"])
        writer.writerows(passes)
    scalar_time = median(row[2] for row in passes)
    simd_time = median(row[3] for row in passes)
    print(f"100K median exact search: scalar {scalar_time:.2f} us, SIMD {simd_time:.2f} us, {scalar_time/simd_time:.2f}x")


if __name__ == "__main__":
    main()
