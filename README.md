# fuzzy-fredbear: when to stop fuzzing a release

CS 238 (Stanford) project. A project fuzzes each new release of a library in a CI-style pipeline,
and each release inherits the previous release's corpus. **How long should each release be fuzzed?**
We treat this as a sequential decision problem: every few seconds, decide whether to continue or
stop, using a Bayesian model of the coverage curve. The model's prior is learned from earlier
releases. Stopping early saves CPU, and the next phase also accounts for a cost: a release that
stops early hands a smaller corpus to the next release.

**Current phase: AFL++.** The data comes from stock AFL++ campaigns on libpng, libxml2 and libtiff.
Plan and status: [`docs/PLAN-AFL.md`](docs/PLAN-AFL.md).
- **Pilot (done, Nov 30):**
  - From seeds, libpng and libxml2 level out within 30 minutes. libtiff does not.
  - From an inherited 2-hour corpus, all three are nearly flat on the next release.
  - Data: `data/afl-pilot/`.
- **Data collection (done, Dec 1):** [`data/afl/README.md`](data/afl/README.md) explains the tree and how to load it.
  - For each target, a full tree of 30-minute campaigns over 4 releases, 3 lineages each, 360 campaigns in all.
  - Each campaign has 3 children on the next release, started from its corpus cut at 5, 15 and 30 minutes.
  - This lets any stop-at-a-cut policy be evaluated exactly, including how a smaller corpus affects later releases.

> Work in progress. The `stopping/` models were developed on the earlier fredbear data. They get an
> AFL++ loader after the pilot.

## Background: earlier phases (code and results in git history at `badc096`)

- **Stage 1 (simulation)** and **Stage 2 (fredbear, our own LibAFL fuzzer)** tested whether a fuzzer
  should carry learned preferences across releases.
  - Carrying over mutation-operator priors did not help.
  - Carrying over seed-scheduling priors helped only for the first minutes of a campaign.
- **Optimal stopping on the fredbear logs** (`docs/RESULTS-STOPPING.md` at `badc096`) was the first
  result where carrying over information paid off.
  - With a hierarchical prior on the release-to-release change, a Bayesian stopping rule was the most
    robust policy across 60 group × cost cells.
  - When compute is expensive, it used about 37% of the CPU and kept 77% of the edges.
  - On average, it was not significantly better than reusing the previous release's best fixed budget.
  - The release-ratio spread σ was the one setting the results were sensitive to.
- That study used fredbear, which is slower than a tuned fuzzer. Its curves may not show when a real
  fuzzer levels out, hence the switch to AFL++.

## Layout

```
.
├── README.md
├── requirements.txt          pinned Python dependencies (numpy, scipy, matplotlib)
├── docs/
│   ├── PLAN-AFL.md           plan for the AFL++ phase (pilot, decision point, data collection)
│   └── SLURM.md              running jobs on Stanford FarmShare
├── data/                     the collected data, committed (guide: data/afl/README.md)
│   ├── afl-pilot/<lib>/rep<r>/{seeds-<v>,inh-<v+1>}/   the pilot's 18 campaigns, packed (15 MB)
│   └── afl/<lib>/L<lineage>/<node>/                  the data-collection tree (360 campaigns, 257 MB)
├── afl/                      AFL++ data collection
│   ├── build-aflpp.sbatch    build AFL++ (pinned tag v5.03c) and smoke-test it
│   ├── build-target.sh       build one release of libpng / libxml2 / libtiff for AFL++
│   ├── build-targets.sbatch  build the pilot's releases on a compute node
│   ├── pilot.sbatch          pilot: v from seeds, then v+1 from that corpus, 3 repeats × 2 h
│   ├── curves.py             exact coverage curves from a campaign's timestamped queue
│   ├── levels.py             when each campaign levels out (time to 90/95/99%, rate per 10 min)
│   ├── pack.py               pack one campaign into data/ (queue.tar.zst, trimmed log, stats, meta.json)
│   ├── pack-pilot.sh         how data/afl-pilot/ was made
│   ├── tree.py               data-collection tree: config, nodes, work queue (claims), cut corpora, status
│   ├── campaign.sh           one tree node: cut, fuzz 30 min, curve, pack into data/afl/
│   ├── worker.sbatch         one interactive job running 4 workers
│   ├── collect.py            data/afl/<lib>/nodes.csv and curves.npz
│   ├── slurm/fresh           submit Slurm jobs with SLURM_* cleared (see docs/SLURM.md)
│   ├── targets/<lib>/        source checkouts and builds (git-ignored); libtiff/tiff.dict
│   └── runs/                 unpacked campaign outputs, working copies (git-ignored)
└── stopping/                 the stopping models and their offline evaluation
    ├── model.py              Poisson–gamma discovery-curve model, priors, VOI lookahead
    ├── evaluate.py           replay evaluation of stopping policies (exact truncation of logged runs)
    ├── predict.py            how well each information source predicts the rest of a run
    ├── summarize.py          regret tables, paired bootstrap CIs, robustness
    ├── sens.py               sensitivity table across evaluation configs
    ├── budget.py             shared budget across campaigns (preliminary)
    └── data.py               loader (fredbear format for now; AFL++ loader next)
```

## Setup

On FarmShare, everything runs from the repo root, and every job is submitted through
`afl/slurm/fresh` (see [`docs/SLURM.md`](docs/SLURM.md)).

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt   # Python 3.12
afl/slurm/fresh sbatch afl/build-aflpp.sbatch       # AFL++ into ~/cs238/tools/AFLplusplus (or AFL=<dir>)
afl/slurm/fresh sbatch afl/build-targets.sbatch     # the six pilot releases
```

`afl/build-target.sh <lib> <version>` builds one release: libpng (`1.6.x`), libxml2 (`2.x.y`) or
libtiff (`4.x.y`). It uses the release's own OSS-Fuzz harness, seeds and dictionary, compiled with
`afl-clang-fast` and linked with AFL++'s libFuzzer driver. It writes
`afl/targets/<lib>/build/<version>/{fuzz,seeds/,dict}`.

## Running the pilot

```bash
afl/slurm/fresh sbatch -J pilot-libpng  afl/pilot.sbatch libpng  1.6.46 1.6.47
afl/slurm/fresh sbatch -J pilot-libxml2 afl/pilot.sbatch libxml2 2.15.0 2.15.1
afl/slurm/fresh sbatch -J pilot-libtiff afl/pilot.sbatch libtiff 4.6.0  4.7.0
# then, on a compute node, rebuild the exact curves:
.venv/bin/python afl/curves.py afl/runs/pilot/*/rep*/*-*/
```

Each repeat writes its working copy to `afl/runs/pilot/<lib>/rep<r>/`:
- `seeds-<v>/`: AFL++'s output for the run on v from seeds;
- `inherited-in/`: that run's final queue;
- `inh-<v+1>/`: the run on v+1 from `inherited-in/`.

Each campaign has `plot_data`, `fuzzer_stats`, the timestamped `queue/`, and, after `curves.py`,
`coverage.csv` (`t_s,edges,entries`). Environment variables `REPS` and `SECS` change the number of
repeats and the campaign length.

```bash
.venv/bin/python afl/levels.py data/afl-pilot     # the levelling-out tables (works on the packed data)
afl/slurm/fresh srun -n 1 -p interactive -q interactive -c 8 --mem=16G afl/pack-pilot.sh   # -> data/afl-pilot/
```

## Running the data collection

```bash
afl/slurm/fresh sbatch afl/build-targets.sbatch      # with TARGETS="libpng/1.6.48 ..." for the chain releases
for i in 1 2 3 4; do afl/slurm/fresh sbatch afl/worker.sbatch; done   # 16 campaigns at a time on interactive
.venv/bin/python afl/tree.py status                  # progress, failures, slow campaigns
.venv/bin/python afl/collect.py                      # then: data/afl/<lib>/nodes.csv, curves.npz
```

The workers can be stopped and restarted at any time. A node whose job died is claimed again, and finished nodes
are never rerun. Node names are the path of cuts from the root: `r-05-30` is v2 from `r-05`'s 30-minute corpus.

## Using the data

Start with [`data/afl/README.md`](data/afl/README.md): the tree, lineages, file formats, a loading example and
caveats.

`data/` holds one directory per campaign:
- `coverage.csv`: the exact curve;
- `meta.json`: what was run and its headline stats;
- AFL++'s `fuzzer_stats`, `fuzzer_setup` and `plot_data`;
- `afl.log.zst`: the seed-loading part of the log, plus its end;
- `queue.tar.zst`: the final queue, crashes and hangs.

Unpack a queue with `tar --zstd -xf queue.tar.zst`. You only need it to make a cut corpus or to replay a campaign: the
curves are plain CSV.
