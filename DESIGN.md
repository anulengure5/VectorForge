# VectorForge design

## Boundaries

The C++17 library in `src/` owns IDs, numerical kernels, ranking, graph construction, clustering, quantization, persistence and retrieval. It uses standard containers, threads and compiler SIMD reductions. Python drives data preparation, experiments and the HTTP service. React renders the returned records. SIFT already provides descriptors, so this workload requires no embedding model or accelerator runtime. The Discover tab uses the same engine with a cosine index.

### Browser deployment

GitHub Pages serves the same React application with a browser transport selected by Vite's `pages` build mode. The search worker loads gzip-compressed, checksummed snapshots on demand. Emscripten compiles the native answer functions into a WebAssembly module. One worker serializes requests against a single active index. Show lookups and filters run in JavaScript, and the C++ code computes the rankings, MMR scores, exact reference and traversal trace. Free text uses the [Xenova ONNX conversion of BGE-small](https://huggingface.co/Xenova/bge-small-en-v1.5) with quantized weights and CLS pooling. Quantization and tokenization can change recommendations compared with the desktop encoder.

The [index workflow](.github/workflows/indexes.yml) regenerates the three smaller SIFT snapshots and a TV catalogue from public data on a Linux runner. Public files in the site include the selected TV records and compressed search indexes. The repository keeps the preparation code and recorded results. The [Pages workflow](.github/workflows/pages.yml) builds the browser bundle, tests the assembled site in headless Chrome and deploys only after those tests pass. To refresh data, run **Prepare browser indexes** followed by **Publish browser demo** on main. Repeat both if the 30-day intermediate build artifacts have expired. An existing deployment remains available when the intermediate artifacts expire.

### TV series discovery

The downloader stores a gzip file per TVmaze page and its uncompressed SHA-256 in a release manifest. It stops at the first 404, checks for subsequent pages and cross-checks the public update feed. Direct lookups settle differing IDs. The auditor checks checksums, ID uniqueness and page boundaries before cleaning synopsis HTML, applying the filters in the README and retaining one entry per normalized synopsis. Duplicate ties favor the higher TVmaze weight.

The demo targets 10,000 shows. Give each original language one slot when possible, then allocate additional slots by the largest ratio of group size raised to 0.76 divided by assigned slots plus one. Cap each group at its available count. Within a language repeat the allocation with exponent 0.86 over first-listed genre and premiere decade pairs. Rank each group by TVmaze weight with deterministic hashed-ID ties. These exponents are project choices to limit dominance by large groups. Editorial coverage, popularity and the English text filter still influence the results.

Python embeds genre names followed by synopsis text using the fixed BGE-small-en-v1.5 revision in `discover/encode.py`. The 96-token limit can truncate long descriptions. Each row concatenates a normalized 384-dimensional text block scaled by √0.88 and a normalized 28-dimensional genre indicator scaled by √0.12. The resulting cosine for two titles equals the weighted sum of their block similarities. The weights were selected after inspecting sample queries. Description queries have zero genre coordinates, keeping text-only ordering. For multiple shows the native worker normalizes the sum of their vectors and excludes every seed.

The C++ worker retrieves 32 cosine candidates with HNSW (M 12, construction breadth 100). Genre, language and decade restrictions use a full scan of the eligible subset to avoid losing rare matches. The UI reports candidate overlap with exact search before reranking. Timings exclude HTTP, embedding, exact comparison and replay. The graph replays HNSW expansion, with final MMR picks marked.

For diversity fraction d, fix the closest result first. At each following step maximize (1 − d) × query cosine − d × maximum cosine to any selected show. Cache each candidate's highest redundancy, updating it against only the newest selection. Ties preserve original rank. For P candidates, K picks and D coordinates this costs O(PKD) time and O(P) extra space. At 100% the first pick still anchors the query and all other choices remain within the original pool. Pairwise spread is mean cosine distance over unordered pairs. It measures variety in this representation, without guaranteeing fairness or human preference.

The local `data/tvmaze/CURRENT` pointer names a generation containing `shows.json`, `shows.f32`, `manifest.json` and the native `shows.vf` graph. Publication verifies inputs, builds and reloads the graph, checks its row count and switches the pointer atomically. Only the server needs access to the files. The server starts its encoder lazily on the first free-text request, keeps it warm and caches the last 32 distinct query embeddings. Serving by title uses saved vectors.

### Storage and metrics

A Store owns a contiguous row-major float32 matrix with one unique signed 64-bit ID per row. A batch validates dimensions, values and uniqueness before publication. A cosine store normalizes nonzero input once, and each query undergoes the same preparation. An independent store preserves raw dot products. Squared Euclidean distance ranks in ascending order, negated dot and negated normalized dot do the same for maximum similarity. Scores convert back to the requested units only after ranking. Equal costs favor the smaller external ID.

The generic library accepts configurable dimensions. SIFT indexing uses the zero-based base row as ID, 128 coordinates and Euclidean distance. Query IDs refer to a separate 10,000-row file. The uncompressed data remains available to the UI and exact baseline even when the selected search scores only PQ codes.

### Exact search

For each row, compute its cost and maintain a bounded max-heap with the worst retained result at the top. A better candidate replaces it. Reversing the extraction order yields the ranked list. For N vectors of dimension D, this takes O(ND + N log K) time and O(K) auxiliary ranking space. SIMD reductions run within each distance kernel. Streaming the matrix can be faster than following graph edges on small datasets.

### HNSW

Insert rows in base order. A seeded geometric level sampler promotes a point with probability approximately 1/M. Start at the highest entry, greedily descend above the insertion level, then run bounded best-first search at each shared level. A min-heap holds frontier candidates. A max-heap retains the best ef candidates. Stop when the closest pending candidate ranks worse than the worst retained candidate. Each level uses a fresh visited epoch.

Select diverse links first by comparing candidate-to-neighbor and candidate-to-new-point costs. Fill open slots with nearest rejected candidates. Insert reciprocal edges and prune adjacency to M above the base and 2M at the base. Pruning may remove reciprocal edges. A final directed ring through base rows spends up to one degree slot per row to preserve reachability after pruning. That ring is a local design choice. Its effect on speed and recall has not been isolated.

Queries use ef = 1 on upper levels and efSearch ≥ K at the base. Each active worker owns a reusable visitation array. For V distance evaluations and frontier peak F, a conservative search bound is O(V(D + log F + log efSearch)) plus edge iteration. Search can visit the entire graph. Each construction step additionally pays for neighbor diversification and reverse-link pruning. Expected graph payload scales as O(NM) and each worker uses O(N) visit marks. Inner-product search uses the same ordering heuristic even though raw dot product is non-metric.

### IVF-Flat and residual product quantization

Draw a seeded shuffled training sample of up to 10,000 base rows. Train C coarse centroids using our own Lloyd iterations. Initialize with evenly spaced sample rows, stop on stable assignments or ten iterations, and reseed empty cells deterministically. Assign the whole base to coarse centroids. A prefix sum packs row references into contiguous inverted lists.

IVF-Flat sorts coarse centroids by query distance and scans selected lists with the exact kernel. If the selected lists contain fewer than K vectors, continue until K candidates are available. Probing every list recovers the exact ranking.

For IVF-PQ, subtract each assigned centroid and split the residual into B blocks. Train a separate codebook with W ≤ 256 entries per block using the same k-means implementation. Record one byte per block. For every probed centroid, subtract it from the query, tabulate squared distances to each block's codewords and sum the B selected values per candidate. This asymmetric distance is the distance to the reconstructed descriptor. A full probe can still miss exact neighbors through quantization.

With S training rows and I iterations the coarse training cost is O(ISCD), assignment O(NCD), PQ training O(ISWD) and encoding O(NWD). A query probing P lists with R rows pays O(CD + C log C) for routing and O(R log K) for selection. Flat scoring adds O(RD). PQ scoring adds O(PWD + RB). IVF storage adds O(CD + C + N) to the raw data and PQ adds O(WD + NB). A 128-D descriptor takes 512 bytes and its 16-block code takes 16 bytes. The combined comparison snapshot retains both.

### Snapshot and runtime

The build writes a versioned numeric snapshot beside its destination and atomically replaces the completed file. It includes the metric, dimension, ID map, matrix, graph layers, entry point, coarse centroids, list offsets and rows, codebooks and codes. Array sizes, graph bounds, list membership, code ranges and an end checksum are checked on reload. The binary format targets trusted local little-endian builds with 32-bit ints and IEEE float32.

The Python server keeps one native worker alive per active dataset. A dataset switch closes that worker and loads the selected snapshot in a fresh process. Requests to the UI worker are serialized to bound memory and pair responses correctly. Restart the service after rebuilding an in-use size. The native benchmark submits independent requests to 1, 2 or 4 threads with private scratch buffers. This measures batch throughput. Browser requests include separate exact comparison, trace collection and response formatting outside the reported query timer.

The graph canvas samples the expanded neighborhood for legibility. Its positions are schematic. The trace records real expanded nodes, layer, outgoing edges, score count and distance. Replay is capped at 512 expansions. IVF steps represent lists probed. Descriptor tiles are intensity grids of 128 numerical coordinates. The benchmark corpus contains no original photographs.

## Experimental design

Use the first N SIFT base rows for nested, reproducible subsets. Because ordering can affect difficulty, results describe these prefixes. The exact reference is recomputed for every subset. Warm up on query IDs 0–19. Use 20–219 for three passes, reversing the method order between passes. One graph configuration and one code length are held fixed while efSearch and probe counts vary. These are descriptive sweeps on a fixed query set. No independent tuning split was used.

- Recall@10 is the mean overlap of the two sets of ten IDs divided by ten.
- Query latency uses the steady clock inside a worker. Mean and nearest-rank p95 include ranking. Throughput uses aggregate batch wall time including worker creation.
- Speedup divides mean single-worker exact latency by mean method latency. For parallel rows use QPS to evaluate throughput.
- Build time adds validation and storage to the selected index construction. IVF-PQ includes coarse training, assignment, residual training and encoding. File I/O and snapshot serialization are outside the timer. Construction timings are single runs.
- Memory is the vector and ID payload plus algorithm-specific arrays and graph container capacities after reload. It excludes allocator metadata, scratch buffers, other resident algorithms and transient build memory. Each row represents the selected method's storage footprint.

See [measurements](results/summary.csv) and [trade-offs](results/comparison.svg). Timings vary with load, compiler and CPU. Record the exact environment when comparing runs.

## Further reading

- [Malkov and Yashunin, hierarchical navigable small world graphs](https://arxiv.org/abs/1603.09320)
- [Jégou, Douze and Schmid, product quantization](https://pubmed.ncbi.nlm.nih.gov/21088323/)
- [ANN Benchmarks dataset repository](https://github.com/erikbern/ann-benchmarks)
