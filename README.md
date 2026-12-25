# VectorForge

[![Tests](https://github.com/anulengure5/VectorForge/actions/workflows/test.yml/badge.svg)](https://github.com/anulengure5/VectorForge/actions/workflows/test.yml)

**[Open the live search lab](https://anulengure5.github.io/VectorForge/)** · **[Try TV Discovery](https://anulengure5.github.io/VectorForge/#discover)** · [Architecture](DESIGN.md) · [SIFT benchmarks](results/summary.csv)

A C++17 vector search engine with exact retrieval, HNSW, IVF-Flat and residual IVF-PQ. The React app includes the SIFT search lab, benchmark plots and TV series discovery. The hosted version runs C++ in your browser through WebAssembly. The local version communicates with native workers through a Python server.

![TV Discovery showing recommendations and the diversity slider](assets/discovery.png)

## Try it online

1. Select **Search**, switch between HNSW and IVF-PQ and replay the graph or inverted lists. The browser starts with 10K vectors. It downloads each index on demand.
2. Open **Benchmarks** for the recorded native results through 1M vectors. Live browser search supports 1K, 10K and 100K to limit memory use. The local build also supports live 1M queries.
3. Open **Discover**, pick a series and adjust MMR diversity. **Describe** loads a quantized encoder on first use. Searches run on your device. Posters load from TVmaze.

Browser latency depends on your hardware. Recorded native benchmarks use the machine and configurations in the results files. The hosted catalogue is built from a fresh TVmaze export, so titles and recommendations can differ from the [recorded diversity experiment](results/tvmaze-mmr.json).

**Running locally?** Follow [the SIFT setup](#reproduce-the-sift-lab-from-source) or [the TV catalogue setup](#rebuild-discover). The two tabs can be prepared independently. Dataset downloads, generated indexes, model files and native binaries stay outside the source repository.

## Run the prepared workspace

From the project root run `python server.py`, then open [VectorForge](http://127.0.0.1:8787). Use query **42**, **100K** rows and **K = 10**. Set HNSW efSearch to 16 and then 64. The saved graph finds seven exact neighbors at 16 and all ten at 64. Run IVF-Flat and IVF-PQ with 16 probes on the same query to see how quantization changes ranking. Select **Benchmarks** for aggregate measurements.

## Discover data and setup

Open [Discover](http://127.0.0.1:8787/#discover) in the same app. Start with **Dark**, move MMR diversity from 0% to 30% and compare the cosine ranks on the posters' detail panels. The first result stays fixed. **Show graph** replays the candidate search. Add up to two more titles or click **Describe** and try “A comforting workplace comedy”. The first free-text query loads the local encoder. Filtering by genre, original language or premiere decade switches to an exact scan of eligible shows.

### Catalogue coverage

The [full audit](results/tvmaze-audit.json) on 22 December 2026 IST compared 387 pages against the TVmaze update feed and checked all ten differing IDs directly. Eight new shows were included and two deleted entries removed. Counts reflect that snapshot. Poster checks verify a URL is present. Availability depends on the image CDN.

| Stage | Shows | Languages | Genres | English productions | Premiered since 2024 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Reconciled catalogue | 92,140 | 84 | 28 | 45,388 | 14,686 |
| Qualified | 45,776 | 72 | 28 | 23,012 | 7,580 |
| Local index | 10,000 | 72 | 28 | 3,349 | 1,761 |

Each qualified show has a name, TVmaze link, original language, genre, poster URL, known premiere no later than the audit day, and a distinct synopsis with at least 120 cleaned characters. The heuristic for substantive English text requires 12 distinct words and three common English terms. It can miss good synopses and accept weak ones. Dateless series and sparsely documented regions are underrepresented. Genre counts overlap. The broadcaster country field describes a network or streaming service, not production origin.

Data adapted from [TVmaze](https://www.tvmaze.com/api) under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Adaptations include cleaning, sampling, vectorization and aggregate analysis. The adapted data retains that license. Posters load from TVmaze and fall back to text when unavailable.

### Diversity experiment

Run `python discover/evaluate.py` to reproduce the [MMR experiment](results/tvmaze-mmr.json) on 200 seed shows sampled with random seed 42. HNSW at efSearch 64 recovered 98.8% of the exact 32-candidate pool on average. The experiment uses the same five-result limit and candidate pool at each setting.

| Diversity | Mean pair distance | Mean seed cosine | Languages per five | Genres per five |
| ---: | ---: | ---: | ---: | ---: |
| 0% | 0.283 | 0.738 | 2.98 | 3.04 |
| 30% | 0.327 | 0.731 | 3.02 | 3.44 |
| 70% | 0.362 | 0.712 | 3.14 | 3.94 |
| 100% | 0.363 | 0.709 | 3.19 | 4.02 |

The default 30% setting changed about 1.8 of the five picks on average. MMR improved genre coverage more than language coverage. The slider cannot introduce shows outside the retrieved pool. See [DESIGN.md](DESIGN.md) for the sampling and ranking formulas.

### Rebuild Discover

Stop the server before recompiling. These commands use Windows Python 3.10 for the optional encoder. Elsewhere use a Python environment with the listed dependencies and set `VECTORFORGE_PYTHON` to its executable if the server uses another interpreter.

```sh
python build.py compile
npm --prefix web ci
npm --prefix web run build
py -3.10 -m pip install -r discover/requirements.txt
python discover/download.py
python discover/reconcile.py
python discover/audit.py
python discover/test_audit.py
py -3.10 discover/encode.py
python discover/publish.py
python discover/verify.py
python server.py
```

The download resumes the current release by default. Use `--refresh` to start a fresh catalogue. The encoder uses [BGE-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5). Add `--offline` to the encoding command when cached. Restart the server after publishing. Run `node web/discover-smoke.mjs` with Chrome installed to test both query modes, blending, filters, the diversity slider, poster details, replay and mobile layout.

## Reproduce the SIFT lab from source

Tested on Windows 11, Ryzen 5 5500U, GCC 14.2 (64-bit MinGW with POSIX threads), Python 3.14, Node 20.20 and npm 10. Use Python 3.10 or newer, a C++17 g++ toolchain with SIMD pragma support, curl with HTTP range support, and Node 20 with npm. The SIFT pipeline uses only the Python standard library. Run commands from the repository root.

```sh
python benchmarks/download.py --rows 100000
python build.py all
python benchmarks/verify.py
npm --prefix web ci
npm --prefix web run build
python server.py
```

On Windows PowerShell use `npm.cmd` if npm script execution is restricted. The first command uses HTTPS ranges from the [ANN Benchmarks SIFT file](https://ann-benchmarks.com/sift-128-euclidean.hdf5). It extracts contiguous little-endian float32 arrays for the 128-D base and 10,000 held-out queries. It verifies the expected HDF5 header and layout. Completed parts are reusable after interruptions. Use `--workers 2` on a slow connection. The million-row download needs about 1 GB for the file and range cache before indexing.

```sh
python benchmarks/download.py --rows 1000000
python build.py index --sizes 1000000
python build.py bench --sizes 1000000
python benchmarks/verify.py
```

The full build is CPU and memory intensive. Set `--degree 0` on the index command to select only exact and the two inverted indexes at a particular size. This removes the HNSW option for that snapshot. Build settings default to M = 12, efConstruction = 80 and 16 PQ blocks. Rebuild one size with, for example, `python build.py index --sizes 10000 --degree 16 --ef 100 --blocks 8`, then rerun its benchmark. Each run replaces that size's artifacts, so save the previous results before comparing variants. Restart the server after replacing a loaded snapshot.

## Use and test

- `python build.py compile` compiles the four native programs. `python build.py test` runs the native tests. `python build.py all` compiles, tests, builds and measures the 1K, 10K and 100K prefixes.
- `python benchmarks/report.py` regenerates summary CSV, JSON and SVGs from the raw runs without rebuilding indexes.
- `python benchmarks/simd.py` recompiles a scalar control and compares the resulting 100K exact rankings and median search latency with the SIMD engine.
- `python benchmarks/verify.py` checks three independently sorted exact scans at each required size. For the million-row run it checks all 200 measured queries against the published nearest-neighbor distances, downloading 88 KB of labels on first use.
- With the server running on port 8787 and Chrome installed, `node web/smoke.mjs` exercises replay, all methods, query and dataset selection, plots and mobile layout. Use the `BROWSER_CHANNEL` environment variable to select a different installed Chromium channel.
- Stop the server with Ctrl+C. `python server.py --port 9000` selects another local port.

The [search endpoint](http://127.0.0.1:8787/api/search?size=100000&query=42&method=1&k=10&budget=64) accepts query IDs 0–9999 and K from 1 to 50. Method IDs 0, 1, 2 and 3 select exact, HNSW, IVF-Flat and IVF-PQ. Budget selects efSearch for HNSW or probes for IVF. The response includes ranked IDs, scores, raw descriptors, exact IDs, latency in microseconds, score count and trace events. The library supports K up to the collection size.

### Search your own vectors

```cpp
#include "src/snapshot.hpp"
#include <iostream>

int main() {
    vf::Store store(2, vf::Metric::Cosine);
    store.insert({101, 102, 103}, {1, 0, 3, 1, 0, 1});
    vf::Index index(std::move(store));
    index.graph.build(index.data, 2, 8);
    auto result = index.query({1, 0}, vf::Method::HNSW, 2, 8);
    for (auto h : result.hits)
        std::cout << h.id << " " << index.data.score(h.cost) << std::endl;
}
```

With GCC compile using `g++ -std=c++17 -O3 -fopenmp-simd -pthread example.cpp -o example`. The top IDs are 101 and 102. For raw dot products choose `Metric::Dot`. Use `Metric::L2` for Euclidean search and IVF. Bulk insert before constructing the indexes. Save using `vf::Archive("local.vf", false).transfer(index)` and restore with `vf::load("local.vf")`.

## Results and design

See the [algorithm notes and limitations](DESIGN.md), [benchmark summary](results/summary.csv), [storage and latency comparison](results/comparison.svg) and [million-row recall curve](results/recall-1000000.svg). Per-query CSVs include ordered IDs, overlap, timings, worker counts and candidate work. Build manifests record compiler, machine information, parameters and measured build times.

### Measured results on this machine

| SIFT prefix | Exact mean | HNSW mean at efSearch 64 | Recall@10 | Speedup |
| ---: | ---: | ---: | ---: | ---: |
| 1,000 | 58.4 µs | 80.4 µs | 100% | 0.73× |
| 10,000 | 599.5 µs | 169.0 µs | 98.6% | 3.55× |
| 100,000 | 6,175.4 µs | 305.8 µs | 98.8% | 20.20× |
| 1,000,000 | 58,612.1 µs | 410.3 µs | 94.3% | 142.86× |

**Full SIFT1M.** Raising efSearch to 128 reached 97.9% Recall@10 at 0.764 ms per query, a 76.7× speedup. The graph took 589.1 seconds to construct and occupied 133.5 MB of extra array and container storage. Four workers at efSearch 64 reached 8,043 queries/s. IVF-Flat at 16 probes reached 95.9% recall in 10.62 ms. IVF-PQ at the same budget averaged 4.33 ms and 53.55% recall. The gap is a limitation of the current 16-byte residual representation.

All 2,000 exact top-ten distances for the million-row benchmark matched the published SIFT labels. Of 2,000 IDs, 1,999 agreed. On query 170 both row 196049 and row 274865 had squared L2 distance 40,644 at rank ten. VectorForge selected 196049 by its ascending ID rule. Each reported ANN recall uses the engine's deterministic exact baseline.

At 1K rows the exact scan wins against this HNSW setting. At 100K the graph evaluates about 915 distances per query on average. Increasing the search budget from 16 to 128 raised mean recall from 87.45% to 99.5% and increased latency from 122 to 534 µs. Four workers at efSearch 64 processed 9,246 queries/s versus 3,269 with one, with identical ranks and a higher mean per-query latency.

At 100K and 16 probes, IVF-Flat reached 97% recall in 1.50 ms. IVF-PQ reached 62.3% in 0.85 ms. For query 42 these settings recovered ten and four exact IDs respectively. Both methods visited the same lists. The six lost results show quantization error even when the correct rows were in the candidate set.

The [SIMD control experiment](results/simd.csv) used identical 100K exact scans, 20 warm-up queries and 100 measured queries per pass over three passes. Disabling SIMD pragmas and compiler tree vectorization increased median latency from 5.85 ms to 19.70 ms. All 300 rankings and scores matched. This separate experiment compares medians, while the main sweep reports means.

The practical demo runs in the Discover tab of the same application. The submission recording remains a separate task.
