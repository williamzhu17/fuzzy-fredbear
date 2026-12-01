# Plan: AFL++ pilot for the cross-version stopping study

Nov 30, 2026. Follows the fredbear stopping study (`docs/RESULTS-STOPPING.md` in git history at `badc096`).

**Status (Nov 30):** steps 0 and 1 are done. AFL++ v5.03c (commit `dbaf119`) is built, and all six pilot releases
built and passed the seed check. The step 2 pilot runs started at 13:31 (jobs 2044758–60).

## Why

All coverage curves so far come from fredbear, our own LibAFL fuzzer. Its curves may not match what a
real pipeline sees: it is probably less efficient than a tuned fuzzer, and it may level out at
different times. The stopping study only needs coverage-over-time logs, so we can switch fuzzers.
Stock AFL++ also makes the result more credible and separates it from our scheduler experiments.

Before deciding the campaign length, the cut-point granularity and the full data collection
(see "Later" below), we need to know **when AFL++ levels out on these targets**:
1. from seeds, and
2. from an inherited corpus on the next release, which is the case the study is about.

## Questions this pilot answers

1. Does AFL++ out of the box build and run on libpng, libxml2 and libtiff on FarmShare?
2. From seeds on version v: how long until coverage levels out?
3. On v+1 from v's corpus: how long until it levels out? We expect this to be much faster than from
   seeds; fredbear's inherited-corpus runs found most of their gain within 5–30 minutes.
4. For each target: is a 30- or 60-minute campaign long enough to see the plateau? If not (fredbear's
   libtiff was still speeding up at 15 minutes), we drop that target or switch to smaller targets.

## Step 0: build AFL++

- Clone AFL++ and pin the latest stable release tag. Record the tag and commit here.
- Build it with LLVM mode (`afl-clang-fast`, PCGUARD instrumentation) against the system clang 18.
  `/usr/lib/llvm-18` has `llvm-config` and the development headers. Build into a tools directory,
  e.g. `~/cs238/tools/AFLplusplus`, outside the repo.
- Build on a compute node through `afl/slurm/fresh sbatch afl/build-aflpp.sbatch` (see `docs/SLURM.md`), with the
  `CPLUS_INCLUDE_PATH` / `LIBRARY_PATH` fixes.
- Check that `afl-fuzz` runs on AFL++'s own test target for about 1 minute on a compute node.

## Step 1: build the three targets with AFL++

One script, `afl/build-target.sh <lib> <version>`, writing `afl/targets/<lib>/build/<version>/` (`fuzz`, `seeds/`,
`dict`). Each
reuses its target's existing OSS-Fuzz configuration, harness, seeds and dictionary, so only the fuzzer
changes:

| Target | Harness | Seeds | Dictionary |
|---|---|---|---|
| libpng | `contrib/oss-fuzz/libpng_read_fuzzer.cc` | PngSuite (as now) | `png.dict` |
| libxml2 | `fuzz/xml.c` + `fuzz/fuzz.c` | `genSeed` output (as now) | `xml.dict` |
| libtiff | `contrib/oss-fuzz/tiff_read_rgba_fuzzer.cc` | `test/images` (as now) | `tiff.dict` |

- Compile the library and the harness with `afl-clang-fast` / `afl-clang-fast++`, and link against
  AFL++'s `libAFLDriver.a`, its libFuzzer-compatible driver.
- libxml2's harness defines `LLVMFuzzerCustomMutator`. AFL++ out of the box does not call it, so we
  leave it unused, as fredbear did. Note this in the results.
- Each binary is checked by running the seeds through it once (`afl-showmap` on the seed directory)
  before any campaign.

**"Out of the box" means:** a single `afl-fuzz` instance with default settings plus the dictionary
(`-x`). There is no CmpLog, no parallel instances and no custom mutators.
- Fixed settings: `AFL_NO_UI=1`, `AFL_SKIP_CPUFREQ=1`, a fixed `-s <seed>` per run, `-V <seconds>`
  for the time limit, `-t` for the timeout, and `-m` for the memory limit on libtiff (it needed
  2.5–3.5 GB under fredbear).
- CmpLog is AFL++'s recommended extra and could change when curves level out. We add it only as a
  variant if the plain runs look unrepresentative.

## Step 2: pilot runs

One transition per target, with the harness unchanged across it:

| Target | v | v+1 | Why this pair |
|---|---|---|---|
| libpng | 1.6.46 | 1.6.47 | Already built; P1 used it |
| libxml2 | 2.15.0 | 2.15.1 | First step of the C1 chain |
| libtiff | 4.6.0 | 4.7.0 | P2 setup b |

For each target:
1. **From seeds on v:** 3 runs, 2 h each, different `-s` seeds.
2. **From an inherited corpus on v+1:** 3 runs, 2 h each. Run i starts from the final `queue/` of
   run i on v. AFL++ re-calibrates and drops duplicates when it loads `-i`, so no `afl-cmin` step.

The 2-hour horizon is deliberately longer than the 30–60-minute campaigns we are considering, so we
can see whether the curve levels out before them. Three repeats show how much runs differ. One run
can mislead, because AFL++ curves are bursty.

**What we log** (AFL++ writes these):
- `plot_data`: time, `edges_found`, executions and corpus size every few seconds. This is the coverage
  curve.
- `queue/` file names carry `time:` (milliseconds since the start), so later we can rebuild the corpus
  at any cut time. Step 2 checks that this works.
- `fuzzer_stats`: final summary (executions per second, stability, and so on).

**Curves:** AFL++'s `plot_data` skips the first 60 s, then writes a row every 5 s. So `afl/curves.py` rebuilds each
campaign's exact curve instead, replaying the queue in `time:` order with `afl-showmap` (writes `coverage.csv`).

**Loader:** add an AFL++ reader of those `coverage.csv` files to `stopping/data.py`, so the existing tables, plots and
stopping code run on AFL++ data unchanged.

**What counts as "levels out":** two measures per run, reported as mean and range over the 3 repeats:
- time to reach 90%, 95% and 99% of the 2-hour gain;
- the discovery rate (edges per minute) in each 10-minute window. The curve has levelled out for a
  stopping decision once the rate falls below what compute costs. At 30 CPU-seconds per edge, that is
  2 edges per minute.

We also put the AFL++ curves next to fredbear's for the same versions. The comparison shows how much
the fuzzer changes the curve shape, and whether the fredbear results so far transfer.

**Cost:** 3 targets × 2 stages × 3 repeats × 2 h = **36 CPU-hours**. Stage 2 waits for stage 1 on the
same target, so wall time is about 4–5 h. Run it on the `normal` partition, excluding the overloaded
`rye` nodes, or on `interactive`.

## Step 3: decision point (talk before running more)

From the pilot, decide for each target:

| What we see on v+1 (inherited) | Decision |
|---|---|
| Levels out well within 30 min | Keep it; 30-min campaigns |
| Levels out between 30 and 60 min | Keep it; 60-min campaigns, or 30 min if the late rate is already below threshold |
| Still climbing at 60 min | Drop it, or keep it only as the "never stop" contrast |

- If libxml2 and libtiff both keep climbing, focus on libpng and add other **small** OSS-Fuzz targets
  that level out quickly. Candidates: zlib, giflib, libjpeg-turbo, lcms, libyaml. Each needs a release
  range where its harness doesn't change.
- Then choose the **cut points** for stopping. They should be denser early, e.g. {5, 10, 20, 30} min
  for 30-min campaigns, placed where the inherited curves actually change.

## Later (after the decision point, not part of this pilot)

Full data collection with the chosen targets, horizon and cut points, as discussed:
- main chains (each version inherits the full previous corpus), with about 5 lineages;
- one-level branch runs from corpora cut at each cut point;
- a few two-level branches, to test whether a corpus deficit carries over more than one version;
- from-seeds runs as an ablation;
- train on the earlier versions, and test on the last versions of each chain and on one held-out
  target.

The size and cost of that run will be worked out at the decision point.

## Deliverables of this pilot

- The pinned AFL++ build (`afl/build-aflpp.sbatch`) and `afl/build-target.sh` for the three targets.
- The pilot launcher (`afl/pilot.sbatch`), and the raw outputs in `afl/runs/pilot/` (`plot_data`,
  `fuzzer_stats`, `queue/`).
- An AFL++ loader in `stopping/data.py`.
- `docs/RESULTS-AFL.md`: curves per target (seeds and inherited), the levelling-out table, the
  comparison with fredbear, and the recommendation for step 3.

## Risks

- **The AFL++ build may fail on FarmShare** (LLVM pass plugins, C++ headers). Fallbacks: build with
  an explicit `LLVM_CONFIG=llvm-config-18`, or try AFL++'s `afl-clang-lto` mode. Last resort:
  build in a container.
- **libtiff memory:** inputs that allocate GBs. We use `-m` and the harness's own size guards, and
  watch for out-of-memory kills.
- **Edge counts are approximate:** AFL++'s bitmap can have hash collisions, and counts are per binary,
  so not comparable across versions in absolute terms. That's fine, since the study uses gains within
  a version. We can replay with llvm-cov later if exact branch coverage is needed.
- **Busy nodes:** the `rye` nodes were heavily oversubscribed, at a load of 220 on 1 CPU per trial.
  Exclude them, and check executions per second in `fuzzer_stats` against the other runs.
