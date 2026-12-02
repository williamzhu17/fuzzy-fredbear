# Report Plan: Targets, Transitions and Policy Comparisons

Decided Dec 1, 2026. This file fixes what the report's real-fuzzing results come from: which
targets and version transitions, which policies, and which comparisons. The report covers real
fuzzing campaigns only. The stopping study on the `stopping-study` branch is out of scope here.

## Targets and transitions

Three targets, each with one small and one large transition. In every pair the fuzzing harness and
dictionary are byte-identical between the two versions, so only the library code changes.

| Target | Transition | Size | Changed code |
|---|---|---|---|
| libpng | 1.6.39 → 1.6.40 | small | 48 reachable lines (eXIf multiplicity, pCAL fixes) |
| libpng | 1.6.46 → 1.6.47 | large | 2,633 reachable lines (most `png_handle_*` chunk handlers rewritten) |
| libxml2 | 2.14.5 → 2.14.6 | small | 89 library `.c` lines in 7 files |
| libxml2 | 2.14.6 → 2.15.0 | large | about 46,600 library `.c` lines in 44 files |
| sqlite3 | 3.54.0 → 3.54.1 | small | `src/`: 12 files, +192 / −84 lines |
| sqlite3 | 3.53.0 → 3.54.0 | large | `src/`: 81 files, +7,357 / −4,401 lines |

How sizes were measured:
- **libpng:** changed code the harness can reach (read-path library files only, ignoring
  whitespace, comments and version strings). From `fuzzer/README.md`.
- **libxml2:** all changed library `.c` lines, unfiltered. From `fuzzer/README.md`.
- **sqlite3:** `git diff --shortstat` over `src/` between release tags, unfiltered. This counts
  more than the harness can reach, so sizes are not comparable across targets, only within one.

### Why these transitions

**libpng**
- 1.6.39 → 1.6.40 is the smallest transition with an identical harness.
- 1.6.46 → 1.6.47 is the largest. It replaces 1.6.45 → 1.6.46: with the stock dictionary that pair
  found no new edges at all, and with mDCV/cLLI added every policy found the same 14 edges within a
  minute (`archive/RESULTS_stage2.md` sections 2–3).
- libpng is expected to show little headroom on both. It stays in as the case where the inherited
  corpus already covers almost everything.

**libxml2:** the same two transitions as `archive/RESULTS_stage2.md` sections 6–7. Both have
headroom.

**sqlite3**
- It is much larger than the other two: about 213k lines in `src/*.c`, and coverage keeps rising
  for hours under OSS-Fuzz.
- The OSS-Fuzz harness is `test/ossfuzz.c`, in the sqlite repo. It changed at 3.51.0 (Oct 2025:
  a lower limit on LIKE/GLOB pattern length) and not since, so every transition from 3.51.0 on
  has an identical harness. Both chosen pairs are after it.
- 3.54.0 → 3.54.1 is the most recent patch release.
- 3.53.0 → 3.54.0 goes from one trunk release to the next. It skips 3.53.1–3.53.4, which sit on
  a patch branch and are not ancestors of 3.54.0.
- Rejected alternatives:
  - 3.53.0 → 3.53.1 is even smaller (`src/` +93 / −57), but its `ext/` changes are smaller still,
    so it adds little over 3.54.0 → 3.54.1.
  - 3.52.0 → 3.53.0 is a medium step (`src/` +2,425 / −1,639), kept as a spare.

### Base runs: `fresh`, not `uniform`

Each old version gets **three 1 h `fresh` runs from seeds**. Their merged queues are the inherited
corpus for the trials, and their pooled `batches.jsonl` logs build the transfer and calibrated
priors. This replaces the `uniform` base runs used in the pilots.

**Why fresh**
- **It matches the claim.** The question is whether a release pipeline should reuse what its
  fuzzer learned on the old version. A real pipeline would fuzz the old version with a learning
  scheduler, not a uniform one, so a fresh base run gives the prior a deployed system would have.
- **Uniform would favour transfer.** It measures every family equally precisely, a cleaner prior
  than any real pipeline would have.

**What changes as a result**
- **Weak families are measured less precisely,** because fresh tries them less. The prior already
  handles this: each family's weight is min(n, N) × p̂, where n is that family's own execution
  count, so a family tried less often gets a weaker prior.
  - On libxml2, a family fresh uses for 1% of mutations still gets about 50k executions in an
    hour, more than N = 10⁴, so it keeps full weight.
  - On libpng, the starved families can fall below N = 10⁶ and get weaker priors.
- **The prior can inherit fresh's early lock-in.** If fresh settles on a family early, the prior
  carries that bias into the new version. That is realistic, and it is the case adaptive is
  meant to catch.
- **Every base run is new,** including libxml2's, so the pilot priors do not carry over.
- **Unchanged:** base runs still start from seeds while trials start from the inherited corpus.
  That timing mismatch caused the ranking shift on the small libxml2 transition (pilot section 7).

The six old versions are libpng 1.6.39 and 1.6.46, libxml2 2.14.5 and 2.14.6, and sqlite3 3.53.0
and 3.54.0. Three runs on each makes 18 base runs, 18 core-hours in all.

### Prior weight N

N is how many executions of new-version evidence one family's old data is worth, at most. It is
set once per transition, from that transition's own base runs on the old version, before its main
trials start, and never tuned on main-run results.

**How the prior uses it** (`PriorSet::build`, `fuzzer/src/policy.rs`). For each family i, the
pooled base runs give s_i successes in n_i executions:
- **Measured rate:** p̂_i = (s_i + 1) / (n_i + 2).
- **Transfer prior:** Beta(1 + w_i·p̂_i, 1 + w_i·(1 − p̂_i)), where w_i = min(n_i, N). Its mean is
  about p̂_i, and it holds about w_i·p̂_i pseudo-successes.
- **Calibrated prior:** the same, with every family's p̂_i replaced by the mean of all nine.
- `transfer`, `adaptive` and `mix50` all use these priors, so they share one N per transition.
  `fresh` uses no prior.

**Why N is needed.** If w_i were n_i itself, three 1-hour base runs would give the top family a
prior worth millions of executions: as much as a whole trial spends on it. No trial could correct
a wrong ranking. If N is too small, every family holds well under one pseudo-success, the "+1"
dominates, and the transfer and calibrated priors become nearly identical. Adaptive then cannot
tell them apart: on libpng at N = 5,000, P(H_T | D) stayed at 0.50 (pilot section 4).

**The rule** (`fuzzer/scripts/choose-n.py` applies it and prints the table below).
1. Pool the three base runs' `batches.jsonl` (all batches in the first 3600 s, the default
   `--base-cutoff`) and compute p̂_i for the nine families.
2. Take the median of the nine p̂_i.
3. **N is the smallest power of ten for which N × median p̂ ≥ 1.** The median family then holds
   1–10 pseudo-successes: enough for the old ranking to show, few enough for a 15-minute trial to
   override.

This rule reproduces the values from the pilots:
- **libpng:** median p̂ = 5.7 × 10⁻⁶ (1.6.45 base runs), so N = 10⁶, giving the median family
  5.7 pseudo-successes. N = 10⁵ would give 0.57.
- **libxml2:** rates of 10⁻⁴ to 10⁻³, so N = 10⁴, giving a few pseudo-successes per family.

**What to report for each transition.**
- N, and every family's p̂_i and pseudo-successes w_i·p̂_i.
- Which families were capped by n_i < N. This can happen with fresh base runs.
- **The prior's total weight**, Σ w_i·p̂_i, against the median number of successes in a fresh
  trial on that transition. This says how much of a trial the prior is worth. On libpng the pilot
  prior held about 57 pseudo-successes, while a 15-minute trial found 20–60 successes, so the
  prior was worth about one whole trial. On libxml2 it was worth much less (trials found about
  200 successes).

The fresh base runs give new rates, so N is recomputed with this rule for all six transitions.
The two transitions of one target may end up with different N.

### Setup

Done and tested on Dec 1 (60-second smoke test of every step on the three small transitions).
How to build and run everything: "Report runs" in [`fuzzer/README.md`](../fuzzer/README.md).

- **Dictionaries:** libpng uses `png-plus.dict` (`png.dict` plus `mDCV` and `cLLI`), libxml2 its
  own `xml.dict`, sqlite3 OSS-Fuzz's `sql.dict`. Each is the same for base runs and trials.
- **sqlite3:** the OSS-Fuzz harness and build limits, without `-DSQLITE_DEBUG`. Seeds are 300 SQL
  cases from SQLite's own `test/fuzzdata1.db`, identical for every version.

## Policies

| Policy | Role |
|---|---|
| `adaptive` | The method: Bayesian model comparison of calibrated fresh vs transfer. The scale is fitted, and the chosen model acts at that scale |
| `transfer` | Trusts the previous version's family rates as the prior |
| `fresh` | Ignores the previous version: Thompson sampling from Beta(1,1) |
| `mix50` | Matched control for adaptive: a 50/50 coin flip between calibrated fresh and transfer each batch, with the same rescaling |

Adaptive's alternative hypothesis is calibrated fresh (`calib`), not the `fresh` arm: every
family starts at the old version's average rate, so it carries the old scale but no ranking.
`calib` is not run as its own arm, so adaptive vs fresh mixes the effect of the transferred
ranking with that of the transferred scale. Adaptive vs mix50 does not, since both use the same
two priors and rescaling. The report's method section says this.

Left out: `uniform` (dropped Dec 1 to save compute, so the report cannot say whether learning
within a campaign helps at all), `calib`, `shuffled`, `adaptive-unscaled`, `dts` and the
late-phase priors from section 8. MOpt was planned but never implemented.

## Comparisons

**Planned comparisons**, fixed before any main run. Each is tested on every transition, and the
four are Holm-corrected within each transition and outcome:
1. **transfer vs fresh: does the previous version's experience help at all?** The report shows
   this first, because it bounds what adaptive can gain.
2. **adaptive vs transfer: does adaptive avoid transfer's downside when the old ranking misleads?**
3. **adaptive vs fresh: does hedging cost anything compared with ignoring the past?**
4. **adaptive vs mix50: does weighing the evidence add anything beyond a coin flip between the
   two priors?** This is expected to be the smallest effect, and 5 trials per policy are
   unlikely to detect it.

**Exploratory:** the other two pairs (transfer vs mix50, fresh vs mix50). These are labelled
exploratory and uncorrected.

## Run design

The same policy varied between jobs as much as the effects being measured (`archive/RESULTS_stage2.md` section
8). So:
- **All four policies for a transition run in one job, on 4 CPUs.** Seeds are the outer loop, so
  each wave of 4 trials is one seed of every policy.
- **Trials:** 5 per policy (seeds 1–5), 15 min each, starting from the merged corpus of the old
  version's three base runs and the pooled prior. That is 20 trials per transition, in 5 waves.
- **One job per old version's base runs (3 CPUs) and one per transition's main trials,** chained
  in Slurm so each main job starts when its own base runs finish. A failure only affects its own
  job, and a resubmitted job keeps the runs that already finished.
- **Why 5 × 15 min:** the time limit. 15 minutes because the effect being tested is transfer's head
  start, which the pilots showed early in a campaign, and N is set for 15-minute trials. 5 trials
  because that is the fewest that can still give a significant result within one transition (see
  Outcomes and statistics).
- **Cost:** 5 core-hours per transition, plus startup (executing the inherited corpus once per
  trial, under a minute in the pilots). Six transitions come to 30 core-hours, plus 18 core-hours
  of base runs: 48 core-hours in all.
- **Wall-clock time:** the `interactive` queue allows 16 CPUs and 4 running jobs per user. Four
  base jobs run first (1 h), then the last two base jobs alongside the first main jobs. Each main
  job takes about 1.5 h (5 waves of 15 min plus corpus loading, then scoring). About 4 h in all.
- **Existing results.** Sections 6–7 ran without mix50, in separate jobs per batch of arms, and
  with priors from `uniform` base runs. The report presents them as pilots that motivated this
  design, not in the main tables.

## Outcomes and statistics

**Outcomes:** gains at 15 min over the trial's own coverage at t = 0. The same outcomes at 1, 5
and 10 min are also reported, as coverage-over-time curves.
1. **Branches (primary).** Independent branch coverage, from replaying the inherited corpus plus the
   trial's new inputs on a source-coverage build (`fuzzer/scripts/coverage.py`).
2. **Edges.** The fuzzer's own edge count.
3. **New inputs.** The policies' reward.

Also reported: each outcome at a fixed execution count, because speed varies 2–3× between trials
and learned policies run slower when they favour mutations that make inputs longer.

**Within each transition (the main results).** Two-sided exact Mann–Whitney U and Vargha–Delaney
A12 for each planned comparison, 5 trials per policy, Holm-corrected across the four within each
outcome (`fuzzer/scripts/analyze.py`). Each transition's table also gives every policy's mean, sd
and range.

**What 5 vs 5 can detect.**
- The smallest possible two-sided p-value is 2/252 ≈ 0.008, reached only when all five trials of
  one policy beat all five of the other (A12 = 1.0). The next smallest is 0.016 (A12 = 0.96).
- Holm's first step needs p ≤ 0.05/4 = 0.0125. So within a transition, a planned comparison can be
  significant only if the two policies' trials do not overlap at all, or overlap by one pair once
  another comparison has already passed.
- The tables therefore lead with A12 and the ranges, and the p-values say only whether the
  separation was complete.

**Across transitions (summary).** For each planned comparison, count on how many of the six
transitions it goes the same way (for example, adaptive's mean above transfer's on 5 of 6), and
on how many it is significant. No pooled test: the six transitions differ too much in coverage
counts and headroom to be treated as one sample.

## What the pilots lead us to expect

- **On libxml2 the policies were close.**
  - On the large transition, fresh relearned transfer's family mix within minutes, and no planned
    comparison was significant.
  - On the small transition, transfer did worse than fresh (A12 = 0.28) and adaptive recovered to
    fresh's level, but a rerun in another job moved fresh by as much.
- **The realistic best case for adaptive is to match fresh and beat transfer** on transitions where
  the old ranking misleads.
- **libpng will likely show no differences.**
- **sqlite3 is the open question:** with more headroom, transfer's head start may last longer.

## Limitations to state

- Only two transitions per target, and libpng has little headroom.
- 5 trials per policy on each transition, against the usual 20 or more in fuzzing evaluations.
  Only near-complete separation between two policies can be significant, and an apparent
  difference can come from one or two unusual trials. Adaptive vs mix50 is unlikely to be
  detected.
- 15-minute campaigns, limited by wall-clock time. Effects that appear only later in a campaign
  are not measured.
- N is set by a rule, not tuned, and no other value of N is run. The pilots compared N = 10⁵ and
  10⁶ on libpng only (pilot section 4).
- One harness per target, and the sqlite3 dictionary and seeds are our choice, not upstream's.
- Base runs start from seeds, while trials start from the much larger inherited corpus, so the
  prior is measured in a different regime than it is used in.
- Fresh base runs measure the families fresh rarely used less precisely, and the prior inherits
  whatever ranking fresh settled on.
- Every run uses a 25-s per-input timeout (OSS-Fuzz's value; `--timeout`). LibAFL's in-process
  executor ends the whole run when one input exceeds it, so an input that slow kills a run rather
  than being skipped. The first runs used LibAFL's default of 5 s, which killed two sqlite3 base
  runs (3.54.0 seed 3 after 69 s, 3.53.0 seed 1 after 52 min), below sqlite's own 10-s cutoff per input. Raising the limit
  does not change any run that survived, because none of them had an input over 5 s. The killed
  runs were rerun with the same seeds. Inputs can grow to LibAFL's 1 MB default and are not capped
  lower, so a run whose corpus fills with large, slow inputs runs slowly (libpng 1.6.46 seed 3:
  under 1k execs/s against about 50k for the others).
