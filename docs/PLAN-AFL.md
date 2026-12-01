# Plan: AFL++ pilot for the cross-version stopping study

Nov 30, 2026. Follows the fredbear stopping study (`docs/RESULTS-STOPPING.md` in git history at `badc096`).

**Status (Nov 30):** steps 0–3 are done. AFL++ v5.03c (commit `dbaf119`) is built, the six pilot releases are built,
and the pilot ran (jobs 2044758–60, results below). Step 3 chose the data collection design: 5/15/30-minute cuts,
4 versions, 3 lineages, 360 campaigns on `interactive`. **Step 4 is done:** it ran from 19:23 on Nov 30 to
07:41 on Dec 1 (worker jobs 2046453–56), and all 360 campaigns finished `ok`. The data and a guide to it are in
[`data/afl/`](../data/afl/README.md).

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

## Pilot results (Nov 30)

Curves rebuilt with `afl/curves.py`, which matches AFL++'s own `edges_found` to within 1 edge. The table is from
`afl/levels.py data/afl-pilot`. Times are in minutes; ranges are over the 3 repeats.

| Run | Gain in 2 h | Share of the 2 h gain by 10 / 30 min | To 95% | Rate after 30 min |
|---|---|---|---|---|
| libpng 1.6.46, seeds | ~945 | 93–94% / 94–98% | 18–37 | 0.2–0.6 edges/min |
| libxml2 2.15.0, seeds | ~3,150 | 77–79% / 95–96% | 20–35 | 1.3–1.8 edges/min |
| libtiff 4.6.0, seeds | ~2,720 | 71–77% / 80–92% | 52–69 | 2.5–6.1 edges/min |
| libpng 1.6.47, inherited | 24–79 | n/a (nearly flat) | n/a | ~0 |
| libxml2 2.15.1, inherited | 58–79 | n/a (nearly flat) | n/a | 0.1–1 |
| libtiff 4.7.0, inherited (1 run) | 50 | n/a (nearly flat) | n/a | ~0.1, one late burst |

- **From seeds,** libpng and libxml2 have levelled out by 30 minutes. libtiff still finds 8–20% of its gain after 30
  minutes.
- **Inherited from a 2-hour corpus,** all three are nearly flat on v+1 from the first minutes. A 2-hour stage 1 is much
  longer than the campaigns we will run, so in the data collection v+1 inherits a 5–30-minute corpus instead. That leaves
  more to find on v+1, and makes the stopping decision non-trivial.
- **Problems found:**
  - 2 of 3 libtiff stage-2 runs aborted at startup: an inherited input took more than 1 s on 4.7.0, and AFL++ refuses
    timing-out seeds. Fix: a fixed `-t` per target, plus `AFL_IGNORE_SEED_PROBLEMS=1`.
  - `-i` files already named `id:NNNNNN,...` keep their names, including stage 1's `time:` stamps. `curves.py` now
    treats the entries listed in `inherited-in/` as time 0. Step 4 avoids the problem by renaming cut corpora (see below).
  - libpng 1.6.47's map has ~300 fewer edges than 1.6.46's for the same corpus. Edge counts are per binary, so this is
    expected to differ, but it is worth a look.

## Step 3: decision (Nov 30)

| Choice | Decision |
|---|---|
| Targets | All three. libtiff is kept despite its slow from-seeds curve: only the root campaign starts from seeds, and the inherited runs are flat. If its trees still climb at 30 minutes, it becomes the "never stop" contrast. |
| Campaign length | 30 minutes |
| Cut points | **5, 15 and 30 minutes** |
| Chain length | **4 versions** (3 transitions) |
| Repeats | 3 independent lineages per target |
| Where | `interactive` (16 CPUs, starts in seconds). `normal` was too congested on Nov 30: `--test-only` estimated a 10–18 h wait for 256 CPUs, with 628 jobs pending. |
| Size | **360 campaigns, ~190 CPU-hours, ~12–13 h** of wall time |
| Data | **Committed to the repo** under `data/`, packed per campaign (see "Data layout") |

No second pilot: the first campaigns act as the pipeline check (stage A below).

Other designs considered, all with 3 lineages × 3 targets and ~32 minutes per campaign:

| Design | Campaigns | CPU-hours | Wall time at 16 CPUs |
|---|---|---|---|
| 4 cuts (5/10/20/30), 3 versions | 189 | ~100 | ~7 h |
| **3 cuts (5/15/30), 4 versions** | **360** | **~190** | **~12–13 h** |
| 4 cuts, 4 versions | 765 | ~410 | ~26 h |
| 4 cuts, 5 versions | 3,069 | ~1,650 | ~4.3 days |

## Step 4: data collection (done, Nov 30 19:23 – Dec 1 07:41)

### Release chains (harness unchanged in each)

| Target | v0, v1, v2, v3 | Notes |
|---|---|---|
| libpng | 1.6.47, 1.6.48, 1.6.49, 1.6.50 | `contrib/oss-fuzz` unchanged; 130–850 lines of C change per step |
| libxml2 | 2.15.0, 2.15.1, 2.15.2, 2.15.3 | `fuzz/xml.c`, `fuzz/fuzz.c` unchanged |
| libtiff | 4.4.0, 4.5.0, 4.5.1, 4.6.0 | 4.4.0 → 4.5.0 only reformats the harness (clang-format). 4.7.1 changes it. |

- Already built: 1.6.47, 2.15.0, 2.15.1 and 4.6.0.
- Still to build (8): 1.6.48, 1.6.49, 1.6.50, 2.15.2, 2.15.3, 4.4.0, 4.5.0 and 4.5.1.
- Each is built with `afl/build-target.sh` and checked with the seed check. libpng 1.6.48+ and libtiff 4.4.0 may need
  build-script tweaks.
- A 5th version (1.6.51, 2.15.4, 4.7.0) is possible later: the tree grows one level from the kept depth-3 queues.

### The tree

Each version is a stop-or-continue decision, made at one of the cut points. So for each lineage we run the **full tree**
of choices:
- the root is a 30-minute campaign on v0 from seeds;
- each campaign on v_k has 3 children on v_{k+1}, started from its corpus cut at 5, 15 and 30 minutes;
- every node is one 30-minute campaign. Its curve gives the reward of every stopping time on that version, and its
  queue gives the three corpora for its children. Cutting costs nothing extra: the corpus at cut c is the starting
  corpus plus every queue entry with `time:` ≤ c.

This makes the evaluation **exact** for any policy that stops at a cut point, across all 4 versions. That includes the
case where an early stop's smaller corpus hurts later versions, which is the effect the study is about (option 3 of the
corpus-carry-over discussion). No assumption is needed about how far a corpus deficit carries.

A stopping time between cuts (e.g. 10 minutes) is still evaluated exactly for that version's reward. Its corpus effect
is approximated by the nearest cut below it (5 minutes).

**Repeats.** "3 reruns" means 3 independent lineages: whole trees with different seeds. Rerunning every node 3 times
and branching from each rerun would grow as 9^k. Rerunning every node 3 times but branching from only one rerun costs
the same as 3 lineages, but it measures noise at a node rather than over whole chains, and the stopping models need the
chain-level variation.

**Seeds.** Each campaign's `-s` is a hash of (target, lineage, node). Two runs of the same node in different lineages
therefore differ, and a rerun of a failed node repeats it exactly.

### Size and cost

| Depth (version) | Campaigns per lineage | All 3 targets × 3 lineages |
|---|---|---|
| 0 (v0, from seeds) | 1 | 9 |
| 1 | 3 | 27 |
| 2 | 9 | 81 |
| 3 | 27 | 243 |
| **Total** | **40** | **360** |

- **CPU-hours.** Fuzzing is 360 × 0.5 h = 180 CPU-hours. With about 2 minutes of overhead per campaign (dry-run
  calibration of the inherited corpus, curve replay, packing), the total is **~190 CPU-hours**. One campaign uses 1 CPU.
- **Wall time on `interactive`** (16 campaigns at once):
  - level by level: 1 + 2 + 6 + 16 = 25 waves of ~32 minutes, **~13.3 h**;
  - with the work queue below, which starts a node as soon as its parent is done: close to 190 / 16 ≈ **12 h**. The
    critical path (4 campaigns in a row) is only ~2.1 h.
- **Plus setup** of ~1–2 h: builds, the runner, and stage A.
- `normal` CPUs that start later can join the same work queue and shorten this.

### Running it

- **Jobs:** 4 jobs on `interactive`, each `-c 4 --mem=16G` (4 GB per campaign), within its 16-CPU, 64-GB, 4-job limit.
  Each job runs 4 workers.
- **Work queue:** a worker claims the next ready node (its parent's queue is packed), with `mkdir` as an atomic claim on
  NFS. It prefers the deepest ready node, so lineages finish early. A worker exits when no node is left.
- **Campaigns** run in node-local `$TMPDIR` and are packed into `data/` when they end. The parent's
  `queue.tar.zst` is unpacked into `$TMPDIR` to make the cut.
- **Fixed AFL++ settings**, as in the pilot, plus:
  - a fixed `-t` per target instead of AFL++'s auto timeout, which changed with the corpus in the pilot (20 ms from
    seeds, 560 ms on inherited libtiff). Used: libpng 50 ms, libxml2 200 ms, libtiff 100 ms (see "First hour" below);
  - `AFL_IGNORE_SEED_PROBLEMS=1`;
  - libtiff `-m 3584`, under the 4 GB per campaign. fredbear needed up to 3.5 GB.
- **Cut corpora:** the parent's start corpus plus its queue entries with `time:` ≤ c, copied under plain names
  (`c<NNNNNN>`). AFL++ then renames them `id:...,time:0,orig:...`, so every campaign's `time:` stamps are its own.
- **Stages:**
  - **Stage A:** lineage 1, depths 0–1, all targets: 12 campaigns, ~1.1 h. This is the pipeline check. Look at the
    curves, the cut sizes and `execs_per_sec` before going on.
  - **Stage B:** everything else. The workers pick it up without a restart.
- **Failure handling:** a node that fails, or runs at under half its target's median `execs_per_sec`, is rerun with the
  same seed before its children start. Every rerun is recorded in `meta.json`.

**New code:**
- `afl/tree.py` (written): the configuration, the node list, claims and readiness, the cut corpora, and
  `status`;
- `afl/campaign.sh` (written): one node: fuzz, then `curves.py`, then `afl/pack.py`;
- `afl/worker.sbatch` (written): one `interactive` job with 4 workers;
- `afl/collect.py` (written): builds `nodes.csv` and `curves.npz`;
- an AFL++ loader in `stopping/data.py` (to do).

**Test (Nov 30):** lineage 1, depths 0–1, 60-second campaigns, into a scratch directory.
- It found one bug: `squeue` hides `interactive` jobs without `-a`, so every claim looked stale and each node ran
  once per worker.
- After the fix, the 12 nodes ran once each in 6 minutes.
- A child's curve starts at its parent's final coverage, and its inherited entries are all `time:0,orig:c…`.

**First hour of the run (Nov 30, 19:23–20:10):**
- **NFS race.** Two libxml2 roots (L2, L3) failed at packing. Two campaigns created `data/afl/libxml2/` at the same
  moment, and the second then got ENOENT for `L<n>/`.
  - Fixes: the 9 lineage directories are created up front, `pack.py` retries `makedirs`, and `campaign.sh` now keeps
    the AFL++ output in `afl/work/failed/` if a step after fuzzing fails.
  - The two roots were rerun with the same seeds.
- **libtiff timeout.** `-t 1000` cost libtiff 3–6× in speed: 730–1,370 execs/s, against 4,500 in the pilot at
  AFL++'s auto 20 ms. Each of its frequent hangs cost a full second.
  - Changed to `-t 100`. The three 1000-ms roots are in `afl/work/discarded-t1000/` (not part of the data), and
    the libtiff tree restarted from the roots, losing ~5 CPU-hours.
  - libxml2's `-t 200` is fine: no hangs, slowest exec 124 ms.
- **Order.** Workers now take the shallowest ready node first. With deepest-first, libtiff's restarted roots would
  have waited until the other targets ran out of deeper work.
- **libpng L3 root:** 33k execs/s against ~90k for L1 and L2, on the same CPU model at low load. It looks like its own
  fuzzing path rather than a starved node. Kept, and flagged `SLOW` by `tree.py status`.
- **Replacing `campaign.sh` killed 9 running campaigns.** The fix above was applied by renaming a new file over the
  script. Bash reads a script as it runs, and on the other hosts NFS then returned "Stale file handle". The 9 nodes
  were left claimed but not running.
  - Fix: each worker job now runs its own copy (`afl/.campaign-<job>.sh`), so edits only affect new jobs.
  - The 9 nodes were released and rerun.
- **Two finished nodes started a second time** (libtiff L3 `r`, libpng L3 `r-30`). After a node finished and removed
  its claim, another host's NFS cache still saw its `meta.json` as missing, for minutes.
  - Both reruns were stopped before they wrote anything, so the original results (and the children cut from them)
    are intact.
  - Fix: claims are now permanent `mkdir` locks in `afl/work/locks/`. The NFS server decides those atomically, and
    they are never removed automatically, so a node runs at most once. A stale view now only delays a child.
  - Dead-job claims are released by hand (`tree.py release`), which refuses finished nodes.

### Data layout (committed to git)

All the data is kept in the repo under `data/`. Each campaign is packed as soon as it ends, so there is no zip step at
the end, and NFS never holds the unpacked queues. Millions of small files make NFS slow: deleting `fuzzer/` took
minutes.

```
data/
├── README.md                     layout, AFL++ commit, settings, chains, how to unpack
├── afl-pilot/<lib>/rep<r>/<campaign>/   the Nov 30 pilot, packed the same way (18 campaigns)
└── afl/<lib>/
    ├── nodes.csv                 one row per node (below); rebuilt by afl/collect.py
    ├── curves.npz                every node's curve on a 1-second grid, plus node ids (for the stopping code)
    └── L<1..3>/<node>/           one directory per campaign
        ├── meta.json             target, lineage, node, depth, version, parent, cut, seed, -t/-m, host,
        │                         Slurm job, start/end, exit status, execs/s, seeds skipped, reruns
        ├── coverage.csv          exact curve: t_s,edges,entries (t = 0 is the starting corpus)
        ├── fuzzer_stats, fuzzer_setup, plot_data   AFL++'s own outputs
        ├── afl.log.zst           the dry-run section and the last 200 lines (see below)
        └── queue.tar.zst         queue/, crashes/ and hangs/ (zstd -19): the children's cuts, and later replays
```

- **Sizes, measured on the pilot's 2-hour campaigns** (30-minute ones are smaller):

  | Target | `queue/`: raw → `queue.tar.zst` | Other files, compressed |
  |---|---|---|
  | libpng | ~1,800 files → 0.13 MB | ~0.1 MB |
  | libxml2 | 117–126 MB → 1.1–1.4 MB | 0.2–0.4 MB |
  | libtiff | 47 MB → 0.9 MB | 0.3 MB |

- **`afl.log`:** with `AFL_NO_UI` it gets a status line every few seconds, 79 MB for one 2-hour libpng run. We keep the
  dry-run section (which seeds were loaded or skipped) and the last 200 lines, compressed.
- **Total:** at most ~2 MB per node, so **under ~0.5 GB** for the 360 campaigns plus the pilot. That is within
  GitHub's limits: 100 MB per file, and repositories are best kept under about 1 GB. Every file here is at most a few
  MB.
- **The catch:** these files stay in the git history for good, and every clone downloads them. That is acceptable at
  this size. If it grows (a 5th version, more targets), the alternative is to keep `nodes.csv` and `curves.npz` in git,
  and attach the `queue.tar.zst` files as per-target archives to a GitHub release.
- **Commits:** `data/` is committed once per target after `afl/collect.py`, not while workers are writing. Unpacked
  working copies (`afl/runs/`) stay git-ignored.

**Node names** are the path of cut choices from the root:
- `r` is v0 from seeds;
- `r-05` is v1 from the root's 5-minute cut;
- `r-05-30` is v2 from `r-05`'s 30-minute cut;
- and so on, to depth 3 (`r-c1-c2-c3`).

A node's version is v at its depth, and its parent is its name minus the last cut. Lineage and node together identify
every campaign. The all-30 path (`r-30-30-30`) is the "never stop early" chain.

**`nodes.csv` columns:**
- `lib`, `lineage`, `node`, `depth`, `version`, `parent`, `cut`;
- `start_edges`, `edges_5`, `edges_10`, `edges_15`, `edges_20`, `edges_30`, `corpus_in`, `corpus_out`;
- `execs_per_sec`, `stability`, `seeds_skipped`, `status`.

### Train / test split

Two held-out tests. All learned parts (the hierarchical release-ratio prior and the cost-to-go of a smaller corpus) are
fitted on training data only.
1. **Later versions:** train on v0 → v1 and v1 → v2, and test on v2 → v3 (depth 3) in every lineage and target. To
   keep the test clean, tune the method on depths 0–2 only, and run it once on depth 3.
2. **Held-out target:** train on two targets, and test on the whole tree of the third (leave-one-target-out, 3 folds).

Lineages are not split. They are repeats of the same process, and give the spread of every test result.

**Evaluation.** A policy picks a stopping time at each version, which gives one path through each tree. Its reward is
the sum, over the 4 versions, of the edges gained minus λ × CPU-time. That uses each node's exact curve up to the chosen
stop. All 3^4 = 81 fixed-cut paths are known exactly, so the best path in hindsight (the oracle) and the regret of any
policy are exact.

## Deliverables

- **Pilot (done):**
  - the pinned AFL++ build (`afl/build-aflpp.sbatch`), `afl/build-target.sh` and `afl/pilot.sbatch`;
  - `afl/curves.py` and `afl/levels.py`;
  - the outputs, packed into `data/afl-pilot/` (15 MB, by `afl/pack.py` via `afl/pack-pilot.sh`). The unpacked working
    copies in `afl/runs/pilot/` were deleted after packing.
- **Data collection:**
  - the 8 remaining release builds;
  - `afl/tree.py`, `afl/campaign.sh`, `afl/worker.sbatch` and `afl/collect.py`;
  - `data/afl/` (layout above), committed;
  - the AFL++ loader in `stopping/data.py`;
  - `docs/RESULTS-AFL.md`: the pilot, the trees, and the stopping results.

## Risks

- **The AFL++ build may fail on FarmShare** (LLVM pass plugins, C++ headers). Fallbacks: build with
  an explicit `LLVM_CONFIG=llvm-config-18`, or try AFL++'s `afl-clang-lto` mode. Last resort:
  build in a container.
- **libtiff memory:** inputs that allocate GBs. We use `-m` and the harness's own size guards, and
  watch for out-of-memory kills.
- **Edge counts are approximate:** AFL++'s bitmap can have hash collisions, and counts are per binary,
  so not comparable across versions in absolute terms. That's fine, since the study uses gains within
  a version. We can replay with llvm-cov later if exact branch coverage is needed.
- **`interactive` limits:** the whole run depends on 16 CPUs for ~12 h. Jobs there can last up to 1 day, and a worker
  that dies leaves its claimed node to be rerun. If `interactive` is unavailable, the same workers run on `normal`.
- **Seed problems:** timing-out or crashing inherited inputs (the pilot's libtiff aborts) are skipped with
  `AFL_IGNORE_SEED_PROBLEMS=1`, and the number skipped is logged in `meta.json`.
- **Busy nodes:** the `rye` nodes were heavily oversubscribed, at a load of 220 on 1 CPU per trial.
  Exclude them, and check executions per second in `fuzzer_stats` against the other runs.
