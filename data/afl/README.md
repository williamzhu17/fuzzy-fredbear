# AFL++ release-chain tree data

360 stock AFL++ campaigns, collected Nov 30 – Dec 1, 2026. Each is 30 minutes long. They let us evaluate, exactly,
when to stop fuzzing each release of a library, given that each release inherits the previous release's corpus.
How the data was made is in [`docs/PLAN-AFL.md`](../../docs/PLAN-AFL.md) (step 4).

## The question

A project fuzzes every new release, and each release starts from the corpus the previous release ended with. Stopping
a release early saves CPU, but it hands a smaller corpus to the next release. To measure that trade-off without a
simulator, we ran every combination of stopping choices.

## Targets and release chains

Each chain is 4 consecutive releases (v0 to v3) with the same fuzzing harness, so a corpus carries over cleanly.

| Target | v0 | v1 | v2 | v3 | `-t` (ms) | `-m` (MB) |
|---|---|---|---|---|---|---|
| libpng | 1.6.47 | 1.6.48 | 1.6.49 | 1.6.50 | 50 | none |
| libxml2 | 2.15.0 | 2.15.1 | 2.15.2 | 2.15.3 | 200 | none |
| libtiff | 4.4.0 | 4.5.0 | 4.5.1 | 4.6.0 | 100 | 3584 |

The libtiff harness changes only in formatting (clang-format) from 4.4.0 to 4.5.0.

## The tree

Every node is one 30-minute campaign on one release. A node on v_k has 3 children on v_{k+1}. Each child starts from
the parent's corpus as it was after **5, 15 or 30 minutes** (a "cut"):

```
depth 0  v0      r                                  from the seed files
               / | \
depth 1  v1   r-05   r-15   r-30                    from r's corpus at 5 / 15 / 30 minutes
             / | \   / | \   / | \
depth 2  v2  r-05-05 ... r-30-30   (9 nodes)
depth 3  v3  r-05-05-05 ... r-30-30-30   (27 nodes)
```

- **Node names are the path of cuts.**
  - `r-05-30-15` is a v3 campaign: v0 was stopped at 5 minutes, v1 at 30 and v2 at 15.
  - A node's parent is its name minus the last cut.
  - `r-30-30-30` is the "never stop early" chain.
- **Every campaign runs the full 30 minutes, whatever its cut.** The cut only picks which of the parent's corpora a
  child starts from. So every node has a complete curve, and stopping at any time t on that release can be scored
  from it.
- **A cut corpus** is the parent's starting corpus plus every queue entry it found by minute c. AFL++ relabels these
  entries `time:0`, so each campaign's timestamps are its own.
- **Each tree has 1 + 3 + 9 + 27 = 40 nodes.** Each of the 27 leaves ends one of the 3 × 3 × 3 sequences of stopping
  choices over v0–v2.

## Lineages: L1, L2, L3

AFL++ is random, so we ran the whole tree **3 times independently** for each target. These are the lineages L1, L2
and L3.
- They share nothing. L2's `r-05` is cut from L2's own root, not L1's.
- Each campaign's `-s` seed is `crc32("<lib>/L<lineage>/<node>") % 2**31` (`afl/tree.py`). So the same node differs
  across lineages, and any node can be rerun exactly.
- Lineages give the spread of every result. Treat them as repeats, not as separate data sets: don't split train and
  test by lineage.

3 targets × 3 lineages × 40 nodes = **360 campaigns**, all with status `ok`.

## Files

```
data/afl/<lib>/
├── nodes.csv            one row per node (columns below): start here
├── curves.npz           every node's curve on a 1-second grid
└── L<lineage>/<node>/   one directory per campaign
    ├── coverage.csv     exact curve: t_s,edges,entries (t = 0 is the starting corpus)
    ├── meta.json        what was run: version, parent, cut, seed, -t/-m, host, Slurm job, start/end, headline stats
    ├── fuzzer_stats, fuzzer_setup, plot_data, cmdline, target_hash    AFL++'s own outputs
    ├── afl.log.zst      the seed-loading part of the AFL++ log, plus its last 200 lines
    └── queue.tar.zst    the final queue/, crashes/ and hangs/ (tar --zstd -xf queue.tar.zst)
```

You only need `queue.tar.zst` to make a new cut corpus or to extend the tree. The curves are plain text.

**`nodes.csv` columns:**

| Column | Meaning |
|---|---|
| `lib`, `lineage`, `node`, `depth`, `version` | which campaign (depth k = release v_k) |
| `parent`, `cut` | parent node and the cut (minutes) this node started from; empty for the root |
| `start_edges` | edges covered by the starting corpus (t = 0) |
| `edges_5` … `edges_30` | edges covered at 5, 10, 15, 20 and 30 minutes |
| `final_edges` | edges at the end (30 minutes) |
| `corpus_in`, `corpus_out` | corpus size at the start and the end |
| `execs_per_sec`, `stability` | from AFL++'s `fuzzer_stats` |
| `seeds_skipped` | inputs AFL++ skipped at start-up (a timeout or crash during calibration) |
| `host`, `status` | compute node, and `ok` |

**`curves.npz`:** `edges` int32 of shape [120, 1801] (edges at each second 0–1800), plus `lineage`, `node` and
`version` arrays, one entry per row of `edges`.

## Loading it

```python
import csv, numpy as np

rows = list(csv.DictReader(open("data/afl/libpng/nodes.csv")))
d = np.load("data/afl/libpng/curves.npz")
curve = {(int(l), n): e for l, n, e in zip(d["lineage"], d["node"], d["edges"])}

# Path "stop v0 at 5, v1 at 30, v2 at 15", lineage 2: the 4 campaigns along it
path = ["r", "r-05", "r-05-30", "r-05-30-15"]
print([curve[(2, n)][-1] for n in path])        # final edges on v0..v3
```

## How it is meant to be used

A stopping policy picks a stopping time on each release, which is one path through a tree.
- **Reward:** the sum over the 4 releases of the edges gained, minus λ × CPU time. Each release's gain comes from its
  node's curve, up to the chosen stop.
- **Exact evaluation:** all 3^4 = 81 fixed-cut paths were run, so their reward, the best path in hindsight and any
  policy's regret are exact.
- **Stops between cuts:** a stop at, say, 10 minutes is scored exactly on its own release. Its effect on the next
  release is approximated by the nearest cut below it (5 minutes).
- **Train and test:**
  - train on v0 → v1 and v1 → v2, and test on v2 → v3;
  - and separately, hold out one whole target at a time.

## Caveats

- **Slow campaigns.** 9 campaigns ran at under half their release's median execs/s. They are kept, and
  `afl/tree.py status` flags them as `SLOW`.
  - libpng: the L3 root (33k vs ~90k execs/s; it also has the lowest root coverage, 1441 edges) and L2 `r-30-30-30`.
  - libtiff: 7 L3 nodes, all below the 15- and 30-minute cuts of `r`. They ran on 3 different hosts, so the likely
    cause is slow inputs in that lineage's corpus, not the machines.
  - Their edge counts are in the normal range.
- **Skipped inputs.** 31 libtiff campaigns (up to 8 inputs each) and 2 libxml2 campaigns (2 each) skipped inputs at
  start-up, under `AFL_IGNORE_SEED_PROBLEMS=1`. See the `seeds_skipped` column.
- **Edge counts.** `final_edges` and the curves are rebuilt by replaying the queue (`afl/curves.py`). They are 1–4
  edges below `edges_found` in AFL++'s `fuzzer_stats`, which also counts edges from inputs that weren't saved to the
  queue. Use the replayed numbers, so that curves and cuts agree.
- **Not in this directory:**
  - `afl/work/discarded-t1000/`: the first libtiff roots, run with `-t 1000` and discarded;
  - `data/afl-pilot/`: the 2-hour pilot (from seeds, then one inherited release), which set the 30-minute length and
    the cuts.

## Setup

- **AFL++:** v5.03c (commit `dbaf119`), one CPU per campaign.
- **Environment:** `AFL_NO_UI`, `AFL_SKIP_CPUFREQ`, `AFL_NO_AFFINITY`, `AFL_I_DONT_CARE_ABOUT_MISSING_CRASHES` and
  `AFL_IGNORE_SEED_PROBLEMS`.
- **Machines:** FarmShare `interactive` partition, 16 campaigns at a time (Slurm jobs 2046453–2046456).
- **Scripts:** `afl/tree.py` (the tree and the work queue), `afl/campaign.sh` (one node), `afl/worker.sbatch` and
  `afl/collect.py` (`nodes.csv` and `curves.npz`).
