# fuzzy-fredbear: when to stop fuzzing a release

CS 238 (Stanford) project. A project fuzzes each new release of a library in a CI-style pipeline,
and each release inherits the previous release's corpus. **How long should each release be fuzzed?**
We treat this as a sequential decision problem: every few seconds, decide whether to continue or
stop, using a Bayesian model of the coverage curve. The model's prior is learned from earlier
releases. Stopping early saves CPU, and the next phase also accounts for a cost: a release that
stops early hands a smaller corpus to the next release.

**Current phase: AFL++.** The data comes from stock AFL++ campaigns on libpng, libxml2 and libtiff.
The first step is a pilot that measures when AFL++ coverage levels out, from seeds and from an
inherited corpus. Plan: [`docs/PLAN-AFL.md`](docs/PLAN-AFL.md).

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
├── afl/                      AFL++ data collection
│   ├── build-aflpp.sbatch    build AFL++ (pinned tag v5.03c) and smoke-test it
│   ├── build-target.sh       build one release of libpng / libxml2 / libtiff for AFL++
│   ├── build-targets.sbatch  build the pilot's releases on a compute node
│   ├── pilot.sbatch          pilot: v from seeds, then v+1 from that corpus, 3 repeats × 2 h
│   ├── curves.py             exact coverage curves from a campaign's timestamped queue
│   ├── slurm/fresh           submit Slurm jobs with SLURM_* cleared (see docs/SLURM.md)
│   ├── targets/<lib>/        source checkouts and builds (git-ignored); libtiff/tiff.dict
│   └── runs/                 campaign outputs (git-ignored)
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

Each repeat writes `afl/runs/pilot/<lib>/rep<r>/`:
- `seeds-<v>/`: AFL++'s output for the run on v from seeds;
- `inherited-in/`: that run's final queue;
- `inh-<v+1>/`: the run on v+1 from `inherited-in/`.

Each campaign has `plot_data`, `fuzzer_stats`, the timestamped `queue/`, and, after `curves.py`,
`coverage.csv` (`t_s,edges,entries`). Environment variables `REPS` and `SECS` change the number of
repeats and the campaign length.
