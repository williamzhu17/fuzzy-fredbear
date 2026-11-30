# Seed Scheduling Results Log

Experiments on **which corpus input to fuzz next** on a new version, using what a campaign on the
old version learned about each input. This follows `RESULTS.md`, whose operator-level experiments
(sections 6–8) found that transferring operator-family statistics does not help: the fuzzer
relearns operator preferences within about a minute, and the choice matters little. Per-input
statistics are the opposite case: there are thousands of inputs, and within one 15-minute
campaign each gets too few executions to learn which are productive.

Raw outputs are in `fuzzer/runs/seeds/` (git-ignored); the numbers below are the record.
- Most runs are on libxml2 with the `xml` harness. P1 adds libpng and P2 adds libtiff.
- Everything runs on FarmShare through Slurm.
- Operator choice is uniform, so only seed scheduling varies.

The file starts with the current direction and the evidence for it. The earlier summary and the
experiments follow, oldest first.

## Current direction (updated Nov 24, 2026): pooled parallel statistics tested; next, exhaustion

**Question now.** Do per-input statistics transfer to the next release when they are pooled from
*several parallel instances* fuzzing the previous release? Such instances are how large projects
already fuzz each release (OSS-Fuzz/ClusterFuzz runs many machines per target). Experiment: C2.

### Why: what the experiments so far show

**1. With rich old statistics, transfer helps (E1–E7).**
- The old counts came from 8 × 30 min of round-robin on the old version (4 CPU-hours, equal time
  per input).
- In E7 (pre-registered, 16 trials per arm), cost-transfer beat cost-ts on branches:

  | Transition | cost-ts | cost-transfer | Ratio | A12 | Holm p |
  |---|---|---|---|---|---|
  | 2.14.5 → 2.14.6 | 88.4 | 134.7 | ×1.52 | 0.91 | 0.0001 |
  | 2.14.6 → 2.15.0 | 76.8 | 98.1 | ×1.28 | 0.92 | 0.0001 |

- The gain is as large under the two literature priors.

**2. With the old statistics of one normal CI run, transfer does not help (C1).**
- Here the counts come from the previous release's own campaign: one 15-minute cost-ts run.
- Under every prior, cost-transfer did not beat a cost-ts rerun in any of the 6 comparisons per
  prior (small, big, chain steps 1–4).
- The three comparisons that survive Holm all favour the rerun:

  | Prior | Set | Branches: cost-ts → transfer | Holm p |
  |---|---|---|---|
  | ours | chain step 4 | 11.2 → 6.6 | 0.047 |
  | k1000 | chain step 2 | 22.5 → 7.6 | 0.037 |
  | flat | chain step 3 | 17.8 → 5.9 | 0.043 |

- Transfer still adds more inputs (+7–36% under ours), but they mostly do not reach new code.
- libtiff (P2, same protocol, all three priors) replicates this: no advantage, Holm p ≥ 0.70.

**3. The difference is the amount of evidence in the old counts, not the scheduler that produced
it.** Each source of old counts was scored against M1's new-version round-robin, the ground truth
for which inputs are productive on the new version. *Catch@10%* is the share of new-version
successes produced by the top 10% of inputs as ranked by the old counts; random picking gives
about 0.10. Script: `scripts/prior-quality.py`.

| Old counts from | Inputs with ≥ 1 old success (small / big) | Catch@10% (small / big) |
|---|---|---|
| Round-robin, 8 × 30 min (the E1–E7 prior) | 519 / 405 | **0.57 / 0.37** |
| One 15-min cost-ts run (C1) | 132 / 99 | **0.29 / 0.18** |
| 8 cost-ts runs pooled | 487 / 383 | **0.52 / 0.32** |

- One CI-length run picks out only about half as many of the productive inputs.
- A cost-aware scheduler concentrates its time: half of its executions go to its top 10% of
  inputs. It therefore gathers evidence on only about 100–140 inputs.
- Pooling 8 such runs, with about the CPU time of the E1–E7 prior, recovers most of the gap,
  because different instances favour different inputs.

**4. Accumulating counts across releases does not fix it (C1 chain).**
- At chain steps 2–4, transfer was summing the counts of 2–4 earlier releases. It still did not
  beat the rerun.
- Counts from older versions are partly out of date, and each run along the chain sees the
  corpus through the same narrow view.
- Parallel instances on the *same* release are fresh and see different inputs. That is the gap C2
  tests.

### C2 result (15-minute runs): positive direction, primary criterion not met

Details and tables are in the C2 section below.
- **Branches:** transfer beat the cost-ts rerun on both transitions:
  - small: 38.8 vs 31.0 (×1.25), A12 0.62;
  - big: 45.8 vs 38.0 (×1.20), A12 0.81;
  - per lineage, 6 wins, 1 tie and 1 loss on each.
  The pre-registered bar was Holm p < 0.05 on both tests for both transitions, and it was not met:
  Holm-adjusted MW p 0.43 / 0.075, Wilcoxon p 0.16 / 0.16.
- **Reversal from C1:** in C1, every Holm-significant comparison favoured the rerun.
- **Inputs:** transfer kept ×1.42 and ×1.40 more inputs (Wilcoxon p 0.0078 on both, 8 of 8 lineages).
- **Caveat: the pooled-rate control does almost as well** (×1.19 and ×1.13 over the rerun on
  branches; transfer vs pooled ×1.05 and ×1.07, n.s.). Most of the gain comes from carrying over
  how much each input was run plus the overall success rate, not from which inputs succeeded.
- **The diagnostic matched its prediction:** the pooled 8-instance counts score catch@10% 0.53
  and 0.32, against the predicted 0.52 and 0.32. One instance alone scores 0.27 and 0.18.

### C2-long result (1-hour runs): null

Details are in the C2-long subsection below.
- **Branches gained at 3600 s, transfer vs rerun:**
  - small: 7.2 vs 6.9;
  - big: 33.5 vs 32.6;
  - Holm p = 1.00 on both tests;
  - per lineage, 4 wins, 3 losses and 1 tie on small, and 4 wins, 3 losses and 1 tie on big.
- **The pooled control is no better:** 8.1 and 35.0 branches (n.s.).
- **Inputs:** only inputs kept still differ (transfer ×1.43 and ×1.24; pooled ×1.44 and ×1.35).
- **The 15-minute C2 signal does not survive longer runs.**
- **Why it is not thin evidence this time:**
  - The pooled 1-hour counts carry far more evidence (710 and 591 inputs with ≥ 1 success, vs
    492 and 395 for 15 min).
  - Yet they predict the new version no better: catch@10% 0.49 and 0.31, vs 0.53 and 0.32.
  - After 8 CPU-hours on the old release, the merged corpus is near saturation on these small
    releases: small gains only about 7 branches in an hour, whatever the policy.
  - The inputs that were productive on the old release have had their productive neighbours
    found and merged already. The remaining frontier is not where the old counts point. This
    matches the exhaustion story, not thin evidence.

### Where this leaves the direction (Nov 24, 2026)

| Old counts from | Next-release result (branches) |
|---|---|
| Round-robin, 8 × 30 min, base corpus only (E7) | transfer ×1.28–1.52, Holm p 0.0001 |
| One 15-min CI run (C1 libxml2, P2 libtiff) | no advantage; Holm-significant results favour the rerun |
| 8 parallel 15-min runs, finds merged (C2) | transfer ahead (×1.20–1.25, 12 of 16 lineages), not significant; pooled control about as good |
| 8 parallel 1-hour runs, finds merged (C2-long) | no advantage |

- **E7's large gains needed two things at once:** rich old counts, and a next-release corpus
  that did not yet contain what those counts point to. E7's corpus was the base corpus, and its
  old counts came from separate round-robin runs.
- **In every realistic setup, one of the two is missing.** Either the counts are thin (C1, P2), or
  the same fuzzing that produced the counts already harvested what they point to (C2-long).
- **What survives everywhere:** transfer and the pooled control keep 20–45% more inputs. This
  rarely turns into coverage.
- **Next idea (proposed, not started): X1, the exhaustion model.** It discounts an input's old
  successes by how thoroughly its neighbourhood was already explored and merged. The patch is
  sketched but not in the repository yet (an earlier draft lived in a temporary directory and
  is gone). The C2-long data are the natural test bed: it would be
  scored offline first, against step-1 outcomes, before any new runs.

### Other threads

- **P2 (libtiff, C1 protocol): null, like C1.** No prior gives transfer an advantage over the
  rerun at step 1 (Holm p ≥ 0.70), and libtiff's gains vary widely between lineages. See "P2
  results". Running libtiff at all needed `--recover`, `--mem-limit-mb` and a C++ exception guard.
- **E8 (long campaigns):** C2-long is effectively a long-campaign test of the most favourable
  realistic setup, and it was null. A separate E8 is not worth running unless X1 changes the
  picture.
- **X1 (exhaustion model):** not yet implemented in the repository. Proposed as the next step
  (see above).
- **libxml2 harness abort:** "pull/push parser roundtrip mismatch" has now occurred twice (C1
  `k1000/big/s1/pooled-7`, C2-long `big/s1/transfer-1`). Not triaged.
- **Power-schedule baseline:** deferred.

## Earlier summary (Nov 21–22, 2026)

As of Nov 21, 2026: M1 and E1–E6, libxml2, two transitions (2.14.5 → 2.14.6, 89 changed library
lines; 2.14.6 → 2.15.0, a major release), 15-minute campaigns on the new version.

1. **Per-input productivity is concentrated and carries across versions (M1).** The top 10% of
   inputs produce 70–80% of successes. Ranking inputs by their old-version rate predicts the new
   version's productive inputs as well as four other new-version trials do. Whether an input
   executes changed code made no difference to how well its statistics transfer.
2. **Learning per-input rates from scratch in 15 minutes does not help** (ts ≈ round-robin, E1).
   Starting from the old counts does, on the small transition (E1, E3), but not on the big one
   once the old campaign's finds are in the corpus (E3). There, per-execution transfer picks
   productive but slow inputs.
3. **Ranking entries by successes per second, not per execution, is the largest effect (E4, E5).**
   Cost-aware Thompson sampling runs 4–8× as many executions as round-robin. It beats LibAFL's
   minimizer scheduler (AFL-style favoured entries) by 1.4–3× on branches.
4. **On top of cost-awareness, the old version's per-input counts help on both transitions,
   replicated in three jobs (E4, E5, E6):** cost-transfer vs cost-ts, branches +48–66% small and
   +18–35% big, inputs +39–69%, A12 0.84–1.00. Against the minimizer: 5× (small) and 2× (big)
   the branches.
5. **The trust model ("is the old knowledge still valid?") detects a wrong prior, and with a
   non-hedging decision rule costs little when the prior is right.**
   - In the per-execution setting a shuffled prior costs plain transfer 40% of its branches. The
     trust model learns ρ ≈ 0.07 within a couple of minutes and recovers fully (E2).
   - In the cost-aware setting a wrong prior does no harm even without the trust model (E5).
   - Sampling validity per entry costs 10–20% of the gain (E5). Deciding by the more likely
     hypothesis keeps 90–100% of it (E6).
6. **What did not work:** decay of an entry's evidence (E3). Pure per-execution transfer on the big
   transition (E3). Grouping by "reaches changed code" (every input does on the big transition,
   and it did not matter on the small one).
7. **Exhaustion, not staleness, is what the new data mostly show.** Heavily fuzzed entries fall to
   0.1–0.3× their old rate (E1). The trust model reads this as staleness, which is why ρ drifts
   down and why the map rule's ρ barely separates good from bad priors (E6).

**Caveats.** One target. 15-minute campaigns. The prior is 8 × 30 min of old-version round-robin
on the same corpus (4 CPU-hours), and a real pipeline's statistics would come from whatever
scheduler the old campaign used. The minimizer baseline has no calibration stage (length-only
score). LibAFL's power schedules (`StdWeightedScheduler`), which also weigh speed, are not yet
compared. Coverage is measured on a single build per version.

**Caveat: the population prior Beta(1, 5000) was set by hand, not fitted** (see "The population
prior" below). It is about 2× too high in mean for inherited inputs, far too confident, and the
wrong shape. It also underrates entries found during a run by 4–6×. This may handicap plain `ts`
(so "learning from scratch does not help" and the transfer-vs-ts gains may be partly an artifact)
and sets the size of the new-entries side effect. All arms in a comparison used the same prior, and
the cost-aware gains come mostly from speed, but the transfer results have not been checked under a
fitted prior.

**Update, Nov 22 (E7, pre-registered):** cost-transfer beats cost-ts on both transitions.
- Branches: ×1.52 on small and ×1.28 on big, A12 0.91–0.92, Holm p 0.0001.
- The gain is as large under the two literature priors, Beta(1, 1000) and Beta(1, 1). Neither
  helps cost-ts; Beta(1, 1) hurts it. So the hand-set prior was not what made transfer win.
- But a cost-aware *pooled* control, which carries only the old executions and the overall old
  rate and no per-input ranking, does as well as per-input transfer. The confirmed claim is
  "carry over old statistics", not yet "carry over per-input statistics".
- C1, P1 and P2 include the pooled arm.

**Possible next steps.**
- An exhaustion-aware model: θ_i decaying with its own executions, with old counts measuring
  θ_i at zero executions. This would separate "used up" from "stale".
- A sensitivity run with the fitted prior (`--seed-a0 0.15 --seed-b0 1500`), and optionally a
  separate prior for entries found during the run (mean about 10⁻³).
- A power-schedule baseline.
- Longer campaigns.
- A multi-release chain, where trust is learned across releases.
- libpng.

## The decision problem

At each step the fuzzer picks one enabled corpus entry and mutates it a random 1–128 times
(LibAFL's mutational stage). A success is a mutant added to the corpus. Policies (`--seeds`,
`fuzzer/src/seeds.rs`):

| Policy | What it does |
|---|---|
| `queue` | Round-robin in corpus order (LibAFL's `QueueScheduler`; fredbear's default so far) |
| `ts` | Thompson sampling over entries. Entry i's success probability θ_i has prior Beta(a0, b0) (default Beta(1, 5000), mean 2 × 10⁻⁴) and is updated with its own executions and successes. The input-level analogue of T-Scheduler (Luo et al., AsiaCCS '24) |
| `ts-transfer` | As `ts`, but an inherited entry starts from its old-version counts: Beta(a0 + w p̂, b0 + w (1 − p̂)), w = min(n_old, cap). Entries are matched across versions by file name, which is a content hash |
| `ts-trust` | As `ts-transfer`, but each entry's old counts are used only with the probability that they still hold, learned online per group of entries (below) |

**Trust model** (`fuzzer/src/trust.rs`). Each inherited entry i, in group g(i), has a hidden
z_i: *valid* (θ_i follows its old counts) or *stale* (θ_i follows the population prior).

- ρ_g ~ Beta(trust_a, trust_b), the fraction of valid entries in group g
- z_i ~ Bernoulli(ρ_g(i))
- θ_i | valid ~ Beta(a0 + w p̂_i, b0 + w (1 − p̂_i)); θ_i | stale ~ Beta(a0, b0)

With new-version data the two hypotheses have Beta-Binomial marginal likelihoods; their ratio r_i
gives P(z_i = valid | ρ, data) = ρ r_i / (ρ r_i + 1 − ρ). The posterior over each ρ_g is kept
exactly on a 101-point grid and recomputed every 64 selections. At each selection ts-trust samples
ρ_g per group, then z_i per entry, then θ_i, and picks the largest θ_i. Groups come from the
code change: an input is in group 1 if, replayed on the new version's coverage build, it executes
a line the diff added or modified (`scripts/changed-reach.py`), else group 0.

### The population prior

Every policy's per-entry prior, Beta(a0, b0) = Beta(1, 5000) (`--seed-a0`, `--seed-b0`), was chosen
by hand when `src/seeds.rs` was written. The mean of about 2 × 10⁻⁴ matched the rough success
rate per execution seen in the operator-level runs. The weight of 5,001 pseudo-executions was
picked so that one lucky success would not dominate. The prior was never fitted or tuned.

Fitted afterwards, by Beta-Binomial method of moments, to the per-input rates of the M1 round-robin
runs:

| | Executions | Mean rate | Fitted Beta |
|---|---|---|---|
| Small, old version | 11.6M | 1.0 × 10⁻⁴ | Beta(0.13, 1287) |
| Small, new version | 11.6M | 1.0 × 10⁻⁴ | Beta(0.13, 1259) |
| Big, old version | 12.4M | 0.9 × 10⁻⁴ | Beta(0.08, 941) |
| Big, new version | 15.5M | 1.0 × 10⁻⁴ | Beta(0.20, 1923) |
| Entries found during a run (E4 queue arms) | | 0.8–1.2 × 10⁻³ | |

The hand-set prior differs in three ways:

1. **Mean.** About 2× too high for inherited inputs.
2. **Confidence and shape.** The fitted prior has a ≈ 0.1–0.2 and a total weight of about
   1,000–2,000: most inputs near zero, a few productive. Beta(1, 5000) treats inputs as far more
   alike than they are.
3. **Entries found during the run.** They succeed at 4–6× the prior mean.

**Possible effects on the results:**

- **Plain `ts` is probably handicapped.** With weight 5,000, one success barely moves an entry,
  while under the fitted prior it would raise its estimate several-fold. "ts ≈ queue" (E1, E3), and
  so the size of the transfer-vs-ts gains, may partly reflect the prior.
- **It sets the size of the new-entries side effect** (E2 finding 3). A new entry starts at 1/5000;
  an inherited entry with 0 successes in about 4,000 old executions sits at 1/9000.
- **It sets how much the old counts weigh.** About 4,000 old executions are weighed against 5,000
  prior pseudo-executions; under a weaker prior the old counts would dominate more.
- **Probably robust:** the cost-aware gains (mostly from speed), and comparisons between arms
  that share the prior. Not yet checked: whether cost-transfer still beats cost-ts under a fitted
  prior.

## Plan

Start simple; add structure only where the simpler step fails.

1. **M1, measurement.** Round-robin on the old and the new version from the same inherited
   corpus (8 trials × 30 min each, both transitions). Is per-input productivity concentrated in
   a few inputs? Is it a stable property (two halves of the new-version trials agree)? Does it
   carry across versions (old vs new)? If productivity is not concentrated or not stable, there
   is nothing to transfer and the line of work stops here.
2. **E1, policies.** queue vs ts vs ts-transfer vs ts-trust on the new version, all arms in one
   job.
3. Depending on E1: tune the prior weight, add decay for the diminishing returns of a heavily
   fuzzed entry, or look-ahead policies that value probing.

## M1: is per-input productivity concentrated, stable, and transferable?

**Design** (job 2000859). Round-robin (`--seeds queue`), uniform operators, 30 min, 8 trials per
version. Small transition: the corpus inherited from the 2.14.5 base runs, fuzzed with the
2.14.5 binary ("old") and with the 2.14.6 binary ("new"). Big transition: the same, with 2.14.6 →
2.15.0. With round-robin every enabled input gets about the same number of executions (about
4,000 per input pooled over 8 trials), so per-input success counts are directly comparable. Rates
are shrunk as (s + 0.5) / (n + 5000) so that inputs with no successes do not all tie.
`scripts/seed-stats.py`.

**Labels** (job 2000863, `scripts/changed-reach.py`). Small transition: 71 changed lines in 7
files; 5,677 of 13,019 inherited inputs (44%) execute at least one. Big transition: 19,420 changed
lines in 46 files, and **every** inherited input executes one, so "touches changed code" does not
split the corpus there; the big transition uses a single trust group.

**Results.** Only inputs enabled in both versions are compared (2,856 small, 2,406 big).

| | Small, all | Small, group 0 (no changed code) | Small, group 1 (changed code) | Big, all |
|---|---|---|---|---|
| Inputs | 2,856 | 1,554 | 1,302 | 2,406 |
| Successes, new / old | 1,181 / 1,200 | 551 / 571 | 630 / 629 | 1,423 / 881 |
| Inputs with ≥ 1 new success | 517 | 221 | 296 | 600 |
| Share of new successes from top 10% of inputs | 0.80 | 0.88 | 0.74 | 0.71 |
| Dispersion vs equal rates (1 = none) | 4.1 | 3.8 | 4.3 | 3.7 |
| Spearman, new half A vs new half B (reliability) | 0.26 | 0.22 | 0.30 | 0.31 |
| Spearman, old vs new (transfer) | 0.36 | 0.32 | 0.38 | 0.31 |
| Half-B successes captured by top 10%, ranked by **old rate** | **0.63** | 0.73 | 0.56 | **0.48** |
| … ranked by new half A | 0.61 | 0.70 | 0.53 | 0.52 |
| … random 10% | 0.08 | 0.08 | 0.11 | 0.10 |

**Findings.**

1. **Productivity is concentrated.** The top 10% of inputs produce 70–80% of the successes, and
   successes are about 4× more dispersed than equal rates would give. Only 517 of 2,856 inputs
   produced anything in 4 hours of pooled round-robin.
2. **The old version predicts as well as the new version does.** Ranking inputs by their
   old-version rate captures as many of the held-out new-version successes as ranking them by
   four other new-version trials: 0.63 vs 0.61 (small), 0.48 vs 0.52 (big), against 0.08–0.10 at
   random. So per-input statistics, unlike operator statistics, are worth carrying over: a
   15-minute campaign gives each input about 260 executions and about 0.03 expected successes,
   far too few to learn this itself.
3. **Changed code does not make old statistics stale here.** On the small transition, inputs that
   execute changed lines transfer at least as well (Spearman 0.38) as those that do not (0.32).
   The per-input correlations are modest (0.2–0.4) because counts are tiny; the capture numbers
   are the better measure.

The trust model is still worth testing: it should learn ρ ≈ 1 here, and the question is
what that costs relative to plain transfer.

## E1: policies on the new version

**Design** (job 2001032). On each transition, four arms × 10 trials × 15 min, all in one job with
seeds as the outer loop: `queue`, `ts`, `ts-transfer`, and `ts-trust`. The prior comes from
the 8 M1 old-version trials (`runs/seeds/e1/prior-{small,big}.csv`, about 4,000 executions per
input). `--seed-cap 1e9` uses all of it, because the default cap of 1,000 would keep only
about 0.1 expected successes per input. ts-trust uses the two reach groups on the small
transition and one group on the big transition.

Outcomes are as in `RESULTS.md`: branches gained on the new version's coverage build (primary),
fredbear edges, and new corpus inputs, all at 900 s. **Planned comparisons** were fixed before any
E1 result (Holm across the four, per outcome): ts vs queue (does adaptive seed choice help at
all?), ts-transfer vs ts (does the old version's knowledge help?), ts-transfer vs queue, and
ts-trust vs ts-transfer (what does the trust model cost or gain?).

**Results** (mean gain at 900 s over 10 trials; Holm p for the planned comparisons).

| | queue | ts | ts-transfer | ts-trust |
|---|---|---|---|---|
| Small, branches | 12.4 | 16.3 | **67.7** | 50.0 |
| Small, edges | 16.6 | 17.8 | **50.5** | 38.0 |
| Small, inputs | 115.4 | 113.8 | **247.8** | 209.8 |
| Big, branches | 48.1 | 43.5 | 58.0 | 49.8 |
| Big, edges | 39.3 | 35.4 | 40.3 | 36.3 |
| Big, inputs | 202.2 | 188.0 | **241.5** | 230.2 |
| Executions per trial, small / big | 763k / 1.13M | 702k / 657k | 722k / 503k | 674k / 615k |

| Planned comparison | Small branches | Small inputs | Big branches | Big inputs |
|---|---|---|---|---|
| ts vs queue | A12 0.63, p 0.48 | 0.44, p 0.68 | 0.39, p 1.0 | 0.28, p 0.21 |
| ts-transfer vs ts | **0.98, p 0.001** | **1.00, p 0.0007** | 0.72, p 0.41 | **0.96, p 0.002** |
| ts-transfer vs queue | **1.00, p 0.0007** | **1.00, p 0.0007** | 0.58, p 1.0 | **0.92, p 0.006** |
| ts-trust vs ts-transfer | 0.34, p 0.48 | **0.06, p 0.002** | 0.40, p 1.0 | 0.37, p 0.34 |

**Findings.**

1. **Learning per-input rates from scratch does not help** (ts ≈ queue): 15 minutes is too
   short. Learning ts concentrates executions (31–34% of the inherited entries' executions go to
   the top 1% of entries), but on noise.
2. **Starting from the old version's per-input counts helps a lot on the small transition:**
   5.5× the branches of round-robin and 2× the inputs, with every ts-transfer trial above every
   queue trial. On the big transition it finds 20% more inputs (significant) and has more branches
   and edges on average (not significant). It does this with fewer executions: on the big
   transition its chosen inputs run at half the speed of round-robin's.
3. **The trust model costs some of the gain without anything to protect against here** (old
   counts are valid). ts-trust sits between ts and ts-transfer.
4. **The learned trust falls during a run, but not because old knowledge is stale.** The mean
   ρ starts at 0.8–0.9 and drifts to 0.5–0.7. Comparing each entry's new successes with what its
   old rate predicts shows why:

   | Executions of the entry in the trial | Small: new / predicted, ts-transfer | Big |
   |---|---|---|
   | < 1,000 | 0.32 | 0.34 |
   | 1,000–10,000 | 0.22 | 0.33 |
   | 10,000–50,000 | 0.12 | 0.18 |
   | (queue, all entries < 1,000) | 1.27 | 1.63 |

   The more an entry is fuzzed, the further it falls below its old rate. Entries **exhaust**:
   once the coverage near an input is found, its rate drops. This is diminishing returns, not a
   code change. The stationary model can only explain it as "stale". The < 1,000 row is also
   below 1, from selecting on noisy old rates (winner's curse) and from productive entries
   finding the same coverage as each other.

**Caveat: the old campaign's finds were not in the starting corpus.** The prior comes from
old-version runs on the same inherited corpus, and their new inputs (about 1,500 per
transition) are not in E1's starting corpus. On a real pipeline they would be. So part of
ts-transfer's gain may come from rediscovering, on the new version, what the old campaign had
already found from the same productive inputs. E3 repeats the comparison with those finds
included.

## E2: a wrong prior (trust test)

**Design** (job 2001116). The same old counts, randomly shuffled among the entries that have
them, so the prior is as confident as the real one but carries no information
(`runs/seeds/e1/prior-{small,big}-shuffled.csv`). Arms: ts, ts-transfer with the real prior,
shuf-transfer, and shuf-trust (ts-trust with the shuffled prior); 8 trials × 15 min per
transition. The question: does ts-trust learn to distrust a wrong prior and recover ts's
performance, where ts-transfer is misled?

**Results** (mean gain at 900 s, 8 trials; Holm across the three planned comparisons, which
were shuf-transfer vs ts, shuf-trust vs shuf-transfer, and shuf-trust vs ts).

| | ts | ts-transfer (real prior) | shuf-transfer | shuf-trust |
|---|---|---|---|---|
| Big, branches | 40.5 | 52.0 | **24.8** | 38.6 |
| Big, edges | 34.8 | 33.2 | **21.9** | 33.8 |
| Big, inputs | 192.2 | 220.1 | **137.2** | 198.4 |
| Small, branches | 14.8 | 50.2 | 34.2 | 32.4 |
| Small, edges | 20.2 | 42.6 | 29.8 | 24.4 |
| Small, inputs | 126.5 | 240.8 | 156.4 | 138.2 |
| Final mean ρ (trial 1–2) | | 0.5–0.7 (E1) | | 0.08–0.16 |

| Planned comparison | Big branches | Big inputs | Small branches | Small inputs |
|---|---|---|---|---|
| shuf-transfer vs ts | **A12 0.12, p 0.027** | **0.02, p 0.004** | 0.62, p 0.92 | **0.88, p 0.041** |
| shuf-trust vs shuf-transfer | **0.95, p 0.010** | **0.97, p 0.004** | 0.61, p 0.92 | 0.28, p 0.31 |
| shuf-trust vs ts | 0.47, p 0.87 | 0.61, p 0.49 | **0.90, p 0.026** | 0.71, p 0.31 |

**Findings.**

1. **On the big transition the trust model does its job.** A confident wrong prior costs
   ts-transfer 40% of ts's branches and 29% of its inputs. ts-trust, given the same wrong prior,
   learns within about 1,200 selections (a minute or two) that it is wrong. Its ρ falls from
   0.25 to about 0.07, against 0.8–0.9 early on for the real prior. It then performs like ts
   (A12 0.47 on branches). This is the sequential decision the project is about: whether to
   keep acting on old knowledge, decided online from the new version's evidence.
2. **On the small transition a wrong prior does not hurt.** shuf-transfer is no worse than ts,
   and better on inputs. The real prior is still clearly better than the shuffled one (inputs
   241 vs 156, A12 1.00).
3. **Why a wrong prior can help: it moves executions onto new entries.** Any prior with about
   4,000 old executions per inherited entry, mostly without successes, ranks those entries below
   an entry found during the run, which starts from the population prior. Share of executions on
   entries found during the run, and of successes coming from them:

   | | queue | ts | ts-transfer | ts-trust | shuf-transfer | shuf-trust |
   |---|---|---|---|---|---|---|
   | Small, executions (E1 / E2) | 0.03 | 0.03 / 0.03 | 0.18 / 0.15 | 0.10 | 0.17 | 0.04 |
   | Small, successes | 0.15 | 0.10 / 0.12 | 0.22 / 0.19 | 0.18 | 0.47 | 0.16 |
   | Big, executions | 0.05 | 0.06 / 0.07 | 0.22 / 0.21 | 0.15 | 0.14 | 0.08 |
   | Big, successes | 0.25 | 0.20 / 0.22 | 0.32 / 0.30 | 0.28 | 0.35 | 0.24 |

   Under queue, entries found during the run get 3–5% of executions but give 15–25% of
   successes, so they are about 5× as productive per execution. Part of ts-transfer's gain is
   this side effect, not per-input knowledge. A control that has the side effect without the
   per-input information is needed: every inherited entry gets the same pooled old rate (E4).

## E3: realistic corpus, and decay for exhaustion

**Design** (job 2001118). Starting corpus = base corpus + the old campaign's finds (the union of
the 8 M1 old-version runs' new inputs: 1,592 on the small transition, 1,529 on the big). The prior
is the same old runs' counts for every entry, including those finds (`runs/seeds/absorbed/`). One
trust group. Arms: queue, ts, ts-transfer, transfer-decay, and trust-decay; 8 trials × 15 min
per transition.

**Decay** (`--seed-decay τ`, `SeedStats` in `src/seeds.rs`) models exhaustion. Each execution of
an entry multiplies its discounted counts and the weight on its old counts by γ = e^(−1/τ). An
entry's posterior therefore tracks its recent rate, and its old reputation fades as it is used.
τ = 5,000 own executions; heavily used entries get 10,000–50,000 in a trial. With decay,
ts-trust's likelihoods use the same faded evidence, so exhaustion should no longer read as
staleness.

Planned comparisons: ts-transfer vs queue and ts-transfer vs ts (does E1 survive a realistic
corpus?), transfer-decay vs ts-transfer, and trust-decay vs transfer-decay.

**Results** (mean gain at 900 s, 8 trials; Holm across the four planned comparisons).

| | queue | ts | ts-transfer | transfer-decay | trust-decay |
|---|---|---|---|---|---|
| Small, branches | 11.8 | 13.1 | **44.0** | 24.0 | 24.5 |
| Small, edges | 7.4 | 7.9 | **20.1** | 12.2 | 14.9 |
| Small, inputs | 81.0 | 96.9 | **140.9** | 131.2 | 120.2 |
| Big, branches | **32.4** | 27.1 | 25.2 | 31.5 | 26.8 |
| Big, edges | **31.4** | 25.9 | 22.0 | 26.4 | 24.0 |
| Big, inputs | 160.4 | 158.8 | 155.8 | 169.2 | 162.8 |
| Executions per trial, small / big | 567k / 871k | 565k / 660k | 447k / 426k | 428k / 452k | 488k / 558k |

| Planned comparison | Small branches | Small inputs | Big branches | Big edges |
|---|---|---|---|---|
| ts-transfer vs queue | **A12 0.95, p 0.011** | **1.00, p 0.004** | **0.12, p 0.045** | **0.05, p 0.012** |
| ts-transfer vs ts | **0.95, p 0.011** | **1.00, p 0.004** | 0.50, p 1.0 | 0.33, p 0.56 |
| transfer-decay vs ts-transfer | 0.18, p 0.071 | 0.34, p 0.54 | 0.62, p 1.0 | 0.70, p 0.56 |
| trust-decay vs transfer-decay | 0.44, p 0.71 | 0.33, p 0.54 | 0.39, p 1.0 | 0.41, p 0.60 |

**Findings.**

1. **On the small transition the gain survives a realistic corpus**, though smaller than in E1:
   3.7× round-robin's branches (E1: 5.5×) and 1.7× its inputs (E1: 2.1×). So most of the effect
   is not rediscovery of the old campaign's finds.
2. **On the big transition it does not survive.** With the old finds in the corpus, ts-transfer
   is *worse* than round-robin on branches and edges. E1's big-transition gain (inputs +20%) was
   rediscovery. A large release changes enough that the old campaign's knowledge of *where* to
   fuzz is mostly used up once its finds are in the corpus.
3. **Speed is a large hidden cost on the big transition.** All ts policies pick slower inputs:
   ts-transfer gets 426k executions to queue's 871k. Per execution it is ahead; per second it is
   behind. This motivates ranking by successes per second (E4).
4. **Decay does not help.** τ = 5,000 halves the small-transition gain (branches 24 vs 44,
   p 0.071) and does nothing significant on the big one. The data say exhaustion is real (E1
   finding 4), but forgetting an entry's history spreads executions back over unproductive entries
   faster than it helps. trust-decay is no better than transfer-decay.

## E4: cost-aware selection, and the pooled-prior control

**Design** (job 2001422). Same realistic corpus as E3, 8 trials × 15 min per transition. Arms:

- queue and ts-transfer, as in E3;
- **pooled**: ts-transfer with every inherited entry's old counts replaced by its old executions
  at the pooled old rate (`prior-*-pooled.csv`). This has the side effect of E2 finding 3
  (inherited entries ranked below new ones) without per-input information. ts-transfer vs pooled
  isolates the per-input knowledge;
- **cost-ts** and **cost-transfer**: ts and ts-transfer with `--seed-cost`. These rank entries by
  sampled θ_i divided by the entry's measured seconds per execution. That is a rate-per-time
  objective: the semi-MDP version of the same bandit. The time between two selections is
  charged to the entry picked first, and an entry's cost is shrunk toward the mean with 200
  executions' weight.

Planned comparisons: ts-transfer vs pooled, cost-transfer vs ts-transfer, cost-transfer vs queue,
and cost-ts vs queue.

**Results** (mean gain at 900 s, 8 trials; Holm across the four planned comparisons).

| | queue | pooled | ts-transfer | cost-ts | cost-transfer |
|---|---|---|---|---|---|
| Small, branches | 14.2 | 11.4 | 30.0 | 93.6 | **138.6** |
| Small, edges | 7.1 | 10.5 | 15.0 | 50.4 | **77.4** |
| Small, inputs | 78.9 | 126.8 | 132.0 | 264.5 | **404.1** |
| Big, branches | 30.2 | 33.0 | 21.5 | 80.6 | **97.8** |
| Big, edges | 27.5 | 28.1 | 18.4 | 71.5 | **87.9** |
| Big, inputs | 149.2 | 176.2 | 159.9 | 329.5 | **456.5** |
| Executions per trial, small / big | 560k / 831k | 443k / 448k | 442k / 410k | 3.48M / 3.96M | 3.55M / 3.70M |
| Share of executions on entries found in the run, small / big | 0.02 / 0.04 | 0.13 / 0.19 | 0.11 / 0.13 | 0.11 / 0.15 | 0.42 / 0.44 |

| Comparison | Small branches | Small inputs | Big branches | Big inputs |
|---|---|---|---|---|
| ts-transfer vs pooled (planned) | **A12 0.89, p 0.010** | 0.65, p 0.34 | 0.21, p 0.058 | **0.19, p 0.040** |
| cost-transfer vs ts-transfer (planned) | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** |
| cost-transfer vs queue (planned) | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** |
| cost-ts vs queue (planned) | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** | **1.00, p 0.004** |
| cost-transfer vs cost-ts (exploratory) | 0.95, p 0.003 | 1.00, p 0.001 | 1.00, p 0.001 | 1.00, p 0.001 |

**Findings.**

1. **Ranking by successes per second is by far the largest effect found in this project.**
   cost-ts runs 6–8× as many executions as round-robin, because it learns which entries are cheap
   to execute, and gains 3–7× the branches. Every cost-aware trial beats every trial of the
   per-execution policies.
2. **With cost-awareness, the old version's per-input knowledge helps on both transitions.**
   cost-transfer beats cost-ts on every outcome: branches +48% small and +21% big, inputs +53%
   and +39%, with A12 0.95–1.00. This pair was not planned, so its p-values are uncorrected,
   but they are all ≤ 0.003. Without cost-awareness the big transition showed no transfer gain
   (E3). Per-execution transfer chose productive but slow inputs, and the speed loss cancelled
   the gain. When the policy also weighs cost, the knowledge pays off.
3. **On the small transition, per-input knowledge beats the pooled control on branches** (30.0 vs
   11.4, p 0.010). On inputs, pooled gets most of ts-transfer's gain (127 vs 132): ranking
   inherited entries below new ones accounts for much of the inputs effect, but not the
   branches. On the big transition, pooled is *better* than per-execution ts-transfer, which
   matches E3: per-execution transfer hurts there.
4. **cost-transfer spends 42–44% of executions on entries found during the run**, against 11–15%
   for cost-ts. Old counts rule out most inherited entries quickly, and the budget goes to
   the frontier.

**Caveat: round-robin is a weak baseline.** Real fuzzers already prefer small, fast inputs
(AFL's favoured set, LibAFL's minimizer and power schedules), so part of cost-ts's gain over
queue is something standard schedulers have too. E5 adds LibAFL's minimizer scheduler as a
baseline. The transfer comparison (cost-transfer vs cost-ts) is unaffected: both sides are
cost-aware.

## E5: stronger baseline, and trust in the cost-aware setting

**Design** (realistic corpus, 8 trials × 15 min per transition). Arms:

- **min**: round-robin wrapped in LibAFL's `IndexesLenTimeMinimizerScheduler` with the usual
  skip probability 0.95 (`--seed-minimizer 0.95`). This is AFL's favoured-entry scheme: the
  shortest entry per covered map index. There is no calibration stage, so execution time does
  not enter its score;
- cost-ts, cost-transfer, and **cost-trust** (ts-trust with `--seed-cost`) with the real prior;
- **cost-shuf-transfer** and **cost-shuf-trust** with a shuffled prior
  (`prior-*-shuffled.csv`, as in E2).

All arms track per-entry covered indexes (needed by the minimizer); the other arms never skip.

Planned comparisons: cost-ts vs min, cost-transfer vs min, cost-trust vs cost-transfer,
cost-shuf-trust vs cost-shuf-transfer, and cost-shuf-trust vs cost-ts.

**Results** (job 2001558; mean gain at 900 s, 8 trials; Holm across the five planned comparisons).

| | min | cost-ts | cost-transfer | cost-trust | cost-shuf-transfer | cost-shuf-trust |
|---|---|---|---|---|---|---|
| Small, branches | 25.5 | 78.4 | **129.9** | 116.4 | 100.1 | 90.1 |
| Small, edges | 13.1 | 39.1 | **68.1** | 60.1 | 48.4 | 47.1 |
| Small, inputs | 114.2 | 218.0 | **369.0** | 289.9 | 253.8 | 233.6 |
| Big, branches | 50.9 | 73.4 | **99.2** | 86.8 | 77.2 | 81.1 |
| Big, edges | 49.5 | 66.0 | **89.5** | 77.6 | 72.0 | 73.0 |
| Big, inputs | 180.9 | 292.9 | **442.2** | 365.4 | 313.6 | 283.8 |
| Final mean ρ (trials 1–3), small / big | | | | 0.81–0.84 / 0.93 | | 0.16–0.18 / 0.28–0.36 |

| Planned comparison | Small branches | Small inputs | Big branches | Big inputs |
|---|---|---|---|---|
| cost-ts vs min | **A12 0.98, p 0.005** | **1.00, p 0.005** | 0.86, p 0.073 | **1.00, p 0.005** |
| cost-transfer vs min | **1.00, p 0.005** | **1.00, p 0.005** | **1.00, p 0.005** | **1.00, p 0.005** |
| cost-trust vs cost-transfer | 0.23, p 0.25 | **0.00, p 0.005** | 0.15, p 0.073 | **0.03, p 0.006** |
| cost-shuf-trust vs cost-shuf-transfer | 0.38, p 0.86 | 0.28, p 0.31 | 0.58, p 0.64 | 0.19, p 0.081 |
| cost-shuf-trust vs cost-ts | 0.59, p 0.86 | 0.71, p 0.31 | 0.67, p 0.54 | 0.41, p 0.60 |

cost-transfer vs cost-ts, which replicates E4, gives A12 0.95–1.00 on every outcome and both
transitions (Holm p ≤ 0.006 for that pair together with cost-shuf-transfer vs cost-ts).

**Findings.**

1. **The cost-aware policies beat LibAFL's minimizer scheduler by a wide margin.** cost-transfer
   gets 5.1× the minimizer's branches on the small transition and 1.9× on the big. So the gain is
   not just "prefer small inputs", which the minimizer already does.
2. **The transfer gain replicates.** cost-transfer beats cost-ts on every outcome in a separate
   job: branches +66% small and +35% big.
3. **With cost-awareness, a wrong prior does no harm.** cost-shuf-transfer ≈ cost-ts on
   every outcome. The cost term and the entry's own data override a wrong prior quickly, so
   there is nothing for the trust model to protect against here. Compare E2, where a wrong prior
   cost per-execution transfer 40% of its branches.
4. **The trust model infers validity correctly but its policy costs 10–20% of the gain.** ρ ends
   at 0.81–0.93 with the real prior and 0.16–0.36 with the shuffled one. But cost-trust < cost-transfer
   (inputs p ≤ 0.006). Mechanism: with ρ ≈ 0.85, each of about 2,000 inherited entries whose old
   counts say "unproductive" is independently treated as stale about 15% of the time. It then
   gets the optimistic population prior, and the maximum over hundreds of such draws often wins.
   Per-entry hedging compounds over many arms. E6 tests a non-hedging decision rule.

## E6: trust without per-entry hedging

`--trust-mode map`: ts-trust uses an entry's old counts iff P(valid | posterior-mean ρ, data) > 0.5,
instead of sampling validity per entry. The trust posterior and the Thompson draw of θ_i are
unchanged. Arms (job 2001973, realistic corpus, 8 trials × 15 min): cost-ts, cost-transfer,
cost-trustmap (real prior), and cost-shuf-trustmap (shuffled prior). Planned comparisons:
cost-trustmap vs cost-transfer, cost-shuf-trustmap vs cost-ts, and cost-trustmap vs cost-ts.

**Results** (mean gain at 900 s, 8 trials; Holm across the three planned comparisons).

| | cost-ts | cost-transfer | cost-trustmap | cost-shuf-trustmap |
|---|---|---|---|---|
| Small, branches | 91.1 | **141.6** | 127.4 | 81.8 |
| Small, edges | 44.9 | **72.8** | 66.6 | 42.5 |
| Small, inputs | 234.0 | **372.1** | 339.5 | 223.0 |
| Big, branches | 81.1 | 96.1 | **100.5** | 73.4 |
| Big, edges | 70.9 | 89.1 | **93.4** | 66.5 |
| Big, inputs | 294.1 | **431.6** | 412.9 | 283.5 |
| Final mean ρ (trials 1–3), small / big | | | 0.51–0.54 / 0.54–0.59 | 0.37–0.43 / 0.47–0.48 |

| Planned comparison | Small branches | Small inputs | Big branches | Big inputs |
|---|---|---|---|---|
| cost-trustmap vs cost-transfer | A12 0.33, p 0.41 | **0.11, p 0.020** | 0.58, p 0.74 | 0.29, p 0.34 |
| cost-shuf-trustmap vs cost-ts | 0.30, p 0.41 | 0.45, p 0.79 | 0.36, p 0.74 | 0.36, p 0.37 |
| cost-trustmap vs cost-ts | 0.84, p 0.071 | **0.98, p 0.004** | **0.87, p 0.047** | **1.00, p 0.003** |

**Findings.**

1. **Dropping per-entry hedging recovers most of the transfer gain.** On the big transition
   cost-trustmap equals cost-transfer: branches 100.5 vs 96.1, A12 0.58. On the small transition
   it keeps 90% of cost-transfer's branches (not significantly different) and 91% of its inputs
   (significantly fewer). Compare E5's sampling version, which kept 80–90%.
2. **With a wrong prior it falls back to learning from scratch** (cost-shuf-trustmap ≈ cost-ts on
   every outcome). So cost-trustmap gets most of the benefit when the old knowledge is right
   and loses nothing measurable when it is wrong. In the cost-aware setting, though, plain
   cost-transfer does not lose anything with a wrong prior either (E5).
3. **In map mode the group-level ρ separates the two priors only weakly** (0.51–0.59 vs
   0.37–0.48, against 0.81–0.93 vs 0.16–0.36 when sampling). With ρ near 0.5, the rule is
   essentially each entry's own likelihood ratio: trust old counts iff the new data fit them
   better than the population prior. The deterministic rule keeps fuzzing entries the old
   counts favour and, by exhaustion, their new rates fall below the old ones. Since exhaustion
   looks like staleness to this model, ρ drifts toward the middle. Separating "exhausted" from
   "stale" is the main open modelling problem.

## Implementation notes

- `FamilyMutator` records, for every execution, the parent entry and whether the result was added
  to the corpus (`SeedStats`); `SeedScheduler` reads these counts. At the end of a run fredbear
  writes `seeds.csv` (name, initial, enabled, n, s, parent) and, for ts-trust, `trust.jsonl`.
- `--seed-prior` takes one or more `seeds.csv` files from old-version runs; counts are summed per
  name. An optional `group` column assigns trust groups.
- Of the 13,751 inherited files on 2.14.5 → 2.14.6, about 2,820 are enabled; the rest add no
  coverage on load and are kept disabled (never scheduled).
- **Smoke test** (job 2000855, 60 s per arm, one trial each): all four policies run.
  ts found 24 new inputs, ts-transfer 14, ts-trust 17, queue 5. Sampling a Beta for every
  enabled entry at each selection costs speed: 1,016 executions per second for ts against
  1,157 for queue.

## Confirmation programme (from Nov 22, 2026)

E1–E6 found that cost-aware Thompson sampling with old per-input counts (cost-transfer) beats
cost-aware Thompson sampling from scratch (cost-ts). The experiments below test whether that
holds up. The power-schedule baseline is deferred.

| Question | Experiment |
|---|---|
| Is the effect real, as a pre-registered comparison? Does it depend on the hand-set prior? Is it per-input knowledge, under cost-awareness? | E7 |
| Does it work when the old statistics come from a normal cost-ts run on the old version (as in CI), under each literature prior, and across a chain of releases? | C1 |
| Does it persist in longer campaigns? | E8: the C1 protocol on small and big with a 2-hour next-version run; the prior is chosen from C1's results |
| Does it generalise to another target? | P1: the C1 protocol on libpng 1.6.46 → 1.6.47, all three priors |
| … and a third? | P2: the C1 protocol on libtiff 4.5.1 → 4.6.0 (105 changed library lines) and 4.6.0 → 4.7.0 (about 2,800), all three priors. The OSS-Fuzz harness `tiff_read_rgba_fuzzer.cc` is unchanged across both. New build (`targets/libtiff/build.sh`): zlib is the only external codec, the test images are the seeds, and the dictionary is our own `tiff.dict`. Three 1-hour base runs per old version, as for libpng and libxml2 |
| Does transfer help when the old counts are pooled from 8 parallel instances on the old release? (added Nov 23, after C1) | C2, then C2-long with 1-hour runs if positive |
| Any effect on crashes? | Crash counts from every run |
| Can the trust model tell exhaustion from staleness? | X1: exhaustion-aware model |

## E7: confirmation, prior sensitivity, and a cost-aware pooled control

**Why.** cost-transfer vs cost-ts replicated in three jobs (E4–E6), but it was never a job's single
pre-registered comparison. Every arm used the hand-set prior Beta(1, 5000), which may handicap
cost-ts more than cost-transfer. And the pooled control (E4) was only run without cost-awareness.

**Design** (realistic corpus as in E3–E6, 15 min per trial, all arms in one job, seeds as the outer
loop). Arms per transition:

| Arm | Seed policy | Population prior | Trials |
|---|---|---|---|
| cost-ts-ours | cost-ts | Beta(1, 5000) (ours) | 16 |
| cost-transfer-ours | cost-transfer | Beta(1, 5000) | 16 |
| cost-ts-k1000 / cost-transfer-k1000 | as above | Beta(1, 1000) (Karamcheti et al., AISec '18) | 8 each |
| cost-ts-flat / cost-transfer-flat | as above | Beta(1, 1) (T-Scheduler, AsiaCCS '24) | 8 each |
| cost-pooled-ours | cost-transfer with the pooled prior (`prior-*-pooled.csv`) | Beta(1, 5000) | 8 |

None of the priors uses old-run information. The two from the literature are the fixed, hand-set
priors those papers use for Thompson-sampling arms.

**Pre-registered analysis** (fixed Nov 22, 2026, before the run):

- **Primary:** cost-transfer-ours vs cost-ts-ours, branches gained at 900 s, two-sided Mann–Whitney,
  A12, on all 16 trials per arm. Holm across the two transitions. The method "works" on a transition
  if Holm p < 0.05 with A12 > 0.5.
- **Secondary** (Holm across these five, per transition and outcome): cost-transfer vs cost-ts under
  k1000 and under flat; cost-transfer-ours vs cost-pooled-ours; and cost-ts-k1000 vs cost-ts-ours and
  cost-ts-flat vs cost-ts-ours (does a weaker prior help cost-ts?). These use seeds 1–8 only for the
  ours arms, so all arms are compared on the same seeds.
- Edges and inputs are reported for the same comparisons as supporting outcomes.

**Results** (job 2010930, 144/144 trials ok; LLVM coverage job 2010931). Mean gains at 900 s:

| Arm | n | small: branches | small: inputs | big: branches | big: inputs |
|---|---|---|---|---|---|
| cost-ts-ours | 16 | 88.4 | 229.8 | 76.8 | 286.7 |
| cost-transfer-ours | 16 | **134.7** | **365.7** | **98.1** | **415.4** |
| cost-ts-k1000 | 8 | 79.0 | 236.5 | 73.5 | 305.1 |
| cost-transfer-k1000 | 8 | 134.1 | 399.5 | 102.4 | 440.9 |
| cost-ts-flat | 8 | 53.6 | 184.9 | 61.9 | 263.5 |
| cost-transfer-flat | 8 | 111.9 | 364.1 | 92.6 | 434.9 |
| cost-pooled-ours | 8 | 122.9 | 365.6 | 104.0 | 443.9 |

Primary (branches, 16 vs 16, Holm across the two transitions):

| Transition | cost-transfer-ours vs cost-ts-ours | |
|---|---|---|
| small | 134.7 vs 88.4 (×1.52) | **A12 0.91, Holm p 0.0001** |
| big | 98.1 vs 76.8 (×1.28) | **A12 0.92, Holm p 0.0001** |

Edges agree (A12 0.93 and 0.96). **The pre-registered criterion is met on both transitions.**

Secondary (seeds 1–8 for every arm; Holm across the five per transition and outcome):

| Comparison | small: branches | small: inputs | big: branches | big: inputs |
|---|---|---|---|---|
| transfer vs ts, k1000 | **0.92, p 0.022** | **1.00, p 0.005** | 0.89, p 0.050 | **1.00, p 0.005** |
| transfer vs ts, flat | **0.97, p 0.010** | **1.00, p 0.005** | 0.89, p 0.054 | **1.00, p 0.005** |
| cost-transfer-ours vs cost-pooled-ours | 0.78, p 0.13 | 0.56, p 1.0 | 0.31, p 0.68 | **0.11, p 0.030** |
| cost-ts-k1000 vs cost-ts-ours | 0.34, p 0.32 | 0.54, p 1.0 | 0.45, p 0.80 | 0.74, p 0.15 |
| cost-ts-flat vs cost-ts-ours | **0.12, p 0.041** | **0.00, p 0.005** | 0.37, p 0.80 | 0.23, p 0.15 |

(A12, Holm-adjusted p.)

Findings:

1. **The hand-set prior was not what made transfer win.** Under the two literature priors,
   cost-transfer beats cost-ts by about as much as under ours: ×1.70 and ×2.09 on small branches,
   ×1.39 and ×1.50 on big branches, and +57–97% inputs. All inputs comparisons give A12 1.00.
   On big branches with only 8 trials per arm, the Holm p is 0.050–0.054.
2. **A weaker prior does not help cost-ts.** k1000 is indistinguishable from ours. The flat prior
   Beta(1, 1) is worse, significantly so on small: a mean of 0.5 makes every entry look excellent
   until it has failed hundreds of times. So ours is, if anything, the favourable prior for cost-ts.
3. **Most of the gain does not need per-input counts.** The cost-aware pooled control, where every
   inherited entry gets the same old rate, matches cost-transfer. On small, branches are 122.9 vs
   137.6 (p 0.13, not significant). On big, pooled is better on inputs (443.9 vs 411.8, p 0.030).
   Pooled carries old-run information too: the inherited entries' number of executions and the
   overall old rate. Its effect is mainly to rank inherited entries below new ones (E2 finding 3)
   with high confidence, so cost-aware TS spends its time on the new finds. With cost-awareness
   and 15-minute steps, **"carry over old statistics" is confirmed. "Carry over *per-input*
   statistics" is not.** The per-input ranking was worth something in M1 (63% / 48% capture) and
   in E4 without cost (small: 30.0 vs 11.4 branches). Here it is at most a small, non-significant
   gain on small. C1 and E8 report the pooled arm as well, so this question stays open.

## C1: old statistics from a normal cost-ts run, under each prior

**Why.** Until now the old counts came from 8 × 30 min of round-robin on the old version
(4 CPU-hours, even exposure per input). A real pipeline would have the previous campaign's own
statistics instead. That campaign ran a normal scheduler for a CI-length slot, giving uneven
counts concentrated on the inputs it favoured.

**Protocol** (`scripts/chain-step.py`). Each lineage is one simulated pipeline, 8 lineages per
setup:

1. **Initial run (step 0):** plain cost-ts on the old version for 15 min, from the base corpus.
2. **Next version (step 1):** two arms, paired by lineage, each 15 min, starting from the base
   corpus plus that lineage's step-0 finds:
   - **ts:** cost-ts rerun, with no statistics carried;
   - **transfer:** cost-transfer, with that lineage's step-0 `seeds.csv` as the per-input counts.
3. **Chain only:** steps 2–4 continue each arm's own lineage on the next release. The transfer
   arm sums the counts from all of its earlier steps.

Every run in a set, initial and next version and both arms, uses the same population prior.
There is one set per prior: flat Beta(1, 1) (T-Scheduler), Beta(1, 1000) (Karamcheti et al.) and
Beta(1, 5000) (ours).

| Setup | Base corpus | Releases (step 0 first) |
|---|---|---|
| small | base-2.14.5 | 2.14.5 → 2.14.6 |
| big | base-2.14.6 | 2.14.6 → 2.15.0 |
| chain | base-2.14.6 | 2.15.0 → 2.15.1 → 2.15.2 → 2.15.3 → 2.15.4 |

The harness files are unchanged across 2.15.0–2.15.4. Library changes per release are 14, 498,
110 and 351 changed lines.

**Pre-registered analysis** (fixed Nov 22, 2026, before the runs):

- **Primary:** transfer vs ts, branches gained at 900 s, under the Beta(1, 5000) prior. One
  comparison each for small step 1, big step 1, and chain steps 1–4 (six comparisons, Holm across
  them). Each uses the two-sided Mann–Whitney test and A12, plus a Wilcoxon signed-rank test on
  per-lineage differences, since the arms are paired.
- **Secondary:** the same comparisons under Beta(1, 1000) and Beta(1, 1), each set Holm-corrected on
  its own. Edges and inputs are reported as supporting outcomes.

**Addendum after E7, before any C1 run** (Nov 22, 2026). In E7, the cost-aware pooled control
matched cost-transfer (E7 finding 3). So from step 1 on, every set gets a third arm, paired by
lineage like the others:

- **pooled** (`chain-step.py --pooled`): cost-transfer, but each entry's old successes are replaced
  by its old executions times the lineage's pooled old rate.

It is analysed as an added secondary comparison, transfer vs pooled, with Holm within each set.
The primary analysis is unchanged.

Status:
- Step 0 for all 9 sets, plus P1's 3 sets, is done: job 2011697, 96/96 trials.
- Step 1 for all 12 sets, with the ts, transfer and pooled arms (288 trials), is running as job
  2012572, packed with P2's six libtiff base runs. LLVM coverage is job 2012573.
- Chain steps 2–4 follow step 1. Chain step 2 runs as job 2014011, together with P2 step 0.

**Step 1 results** (jobs 2012572 and 2012573; 288/288 trials and coverage).
- Mean gains at 900 s, 8 paired lineages per arm.
- *A12 / p* is transfer vs ts: Mann–Whitney p, then the exact Wilcoxon signed-rank p on the
  lineage pairs.
- **Bold** marks p < 0.05 on both tests, before any correction.

Branches (LLVM):

| Set | ts | transfer | pooled | transfer vs ts: A12 / p |
|---|---|---|---|---|
| ours, small | 72.5 | 84.8 | 77.4 | 0.62 / 0.46, 0.22 |
| ours, big | 60.2 | 77.4 | 76.8 | 0.73 / 0.13, 0.023 |
| ours, chain s1 | 37.5 | 41.5 | 35.6 | 0.56 / 0.71, 0.31 |
| ours, libpng | 11.4 | 16.1 | 16.6 | 0.45 / 0.75, 0.63 |
| k1000, small | 69.2 | 57.2 | 39.1 | 0.48 / 0.92, 0.84 |
| k1000, big | 57.2 | 65.1 | 63.0 | 0.60 / 0.53, 0.71 |
| k1000, chain s1 | 37.6 | 35.9 | 36.1 | 0.45 / 0.79, 0.84 |
| k1000, libpng | 13.6 | 14.4 | 18.6 | 0.59 / 0.54, 1.0 |
| flat, small | 30.5 | 22.0 | 6.6 | 0.27 / 0.14, 0.25 |
| flat, big | 58.2 | 56.5 | 46.0 | 0.48 / 0.92, 0.84 |
| flat, chain s1 | 41.5 | 30.5 | 24.8 | 0.23 / 0.083, 0.20 |
| flat, libpng | 13.4 | 11.2 | 12.4 | 0.42 / 0.63, 0.70 |

Inputs gained:

| Set | ts | transfer | pooled | transfer vs ts: A12 / p |
|---|---|---|---|---|
| ours, small | 208.2 | 280.6 | 254.9 | **1.00 / 0.0009, 0.0078** |
| ours, big | 269.6 | 367.8 | 336.0 | **0.98 / 0.0014, 0.0078** |
| ours, chain s1 | 211.6 | 276.5 | 270.0 | **0.99 / 0.0011, 0.0078** |
| ours, libpng | 89.8 | 100.8 | 111.6 | 0.78 / 0.066, 0.063 |
| k1000, small | 207.8 | 223.2 | 191.2 | 0.64 / 0.37, 0.38 |
| k1000, big | 288.2 | 378.4 | 339.4 | **1.00 / 0.0009, 0.0078** |
| k1000, chain s1 | 225.4 | 269.8 | 250.9 | 0.80 / 0.052, 0.039 |
| k1000, libpng | 93.1 | 116.2 | 108.9 | **0.83 / 0.031, 0.031** |
| flat, small | 165.6 | 140.5 | 136.1 | 0.20 / 0.052, 0.063 |
| flat, big | 292.5 | 330.1 | 296.9 | 0.73 / 0.13, 0.15 |
| flat, chain s1 | 206.5 | 208.4 | 197.5 | 0.42 / 0.64, 0.74 |
| flat, libpng | 95.1 | 106.5 | 97.9 | 0.73 / 0.13, 0.078 |

Findings so far (the primary test waits for chain steps 2–4):

1. **With realistic old statistics, the branch gain mostly disappears.**
   - Under ours, transfer leads cost-ts on branches in 3 of 4 sets: ×1.17 small, ×1.28 big, ×1.11
     chain. Only big is close to significant (Wilcoxon p 0.023 before correction, Mann–Whitney
     0.13).
   - In E7 the gains were ×1.52 and ×1.28 with p ≈ 0.0001.
   - Under k1000 and flat, branches are a wash or worse.
2. **The input gain remains under ours and k1000.**
   - Transfer adds +31–36% corpus entries under ours on all three libxml2 sets (8 of 8 lineages),
     and under k1000 on big.
   - These extra entries mostly don't reach new source branches: they are new edge or hit-count
     patterns in code that was already covered.
3. **Under the flat prior, transfer tends to hurt** (small: branches 22.0 vs 30.5, inputs 140.5 vs
   165.6). Pooled is worst there (6.6 branches).
   - The likely reason: with Beta(1, 1), every entry without history starts at a mean rate of 0.5.
     Old counts (a few successes in thousands of executions) pin the inherited entries near zero,
     so all the time goes to the step-0 finds and they get exhausted.
4. **Why C1 is weaker than E1–E7.** In C1 the old counts come from one 15-minute cost-ts run. That
   run concentrates its executions on the few entries it favoured and leaves most inherited
   entries with n ≈ 0, so it holds far less per-input information than E7's 4 CPU-hours of even
   round-robin. In a CI setting, transfer is only as good as the statistics the previous run left
   behind.
5. **libpng:** there is too little coverage to separate the arms. Every set gains 11–19 branches on
   a corpus that is already near saturation, and min/max show most lineages at 9.
6. **Pooled vs transfer:** no significant difference in any set, the same as in E7.

**Chain step 2** (2.15.1 → 2.15.2, 14 changed library lines; job 2014011, 72/72 trials).
Transfer's counts are now summed over two earlier runs.

| Prior | Branches: ts / transfer / pooled | transfer vs ts | Inputs: ts / transfer / pooled | transfer vs ts |
|---|---|---|---|---|
| ours | 19.4 / 12.1 / 25.4 | A12 0.26, p 0.11 / 0.16 | 150.5 / 184.8 / 198.9 | A12 0.89, p 0.010 / 0.055 |
| k1000 | 22.5 / 7.6 / 12.6 | **A12 0.09, p 0.006 / 0.031** | 151.4 / 153.9 / 163.8 | 0.55, p 0.75 / 0.88 |
| flat | 22.8 / 29.6 / 33.8 | 0.65, p 0.34 / 0.82 | 136.4 / 162.6 / 169.4 | 0.75, p 0.10 / 0.039 |

(p values are Mann–Whitney / Wilcoxon, uncorrected.)

- At step 2, per-input transfer gets *fewer* branches than the cost-ts rerun under ours and k1000.
  Under k1000 the difference is significant before correction.
- Under ours, transfer is also behind pooled (12.1 vs 25.4, Mann–Whitney p 0.007).
- Pooled is the best arm on branches under ours and flat.
- A plausible mechanism: the summed counts mark the entries that the earlier runs worked hardest
  as low-rate, and also those runs' finds, now exhausted. Transfer then spends its time on whatever
  is left, which on a 14-line change is mostly code that is already covered. Steps 3–4 will show
  whether this is a trend or noise.

**Chain step 3** (2.15.2 → 2.15.3, 110 changed lines; job 2014105, 72/72 trials).

| Prior | Branches: ts / transfer / pooled | transfer vs ts | Inputs: ts / transfer / pooled | transfer vs ts |
|---|---|---|---|---|
| ours | 14.2 / 15.6 / 14.9 | 0.52, p 0.92 / 0.82 | 124.4 / 147.6 / 139.5 | 0.81, p 0.041 / 0.063 |
| k1000 | 18.0 / 12.2 / 15.9 | 0.35, p 0.34 / 0.34 | 125.8 / 124.2 / 142.4 | 0.47, p 0.87 / 1.0 |
| flat | 17.8 / 5.9 / 15.0 | **0.09, p 0.007 / 0.008** | 122.0 / 114.8 / 118.5 | 0.34, p 0.29 / 0.47 |

- Under ours, branches are a tie and transfer has more inputs.
- Under flat, transfer is significantly worse on branches (before correction).

**Chain step 4** (2.15.3 → 2.15.4, 351 changed lines; job 2014255, 72/72 trials).

| Prior | Branches: ts / transfer / pooled | Inputs: ts / transfer / pooled |
|---|---|---|
| ours | 11.2 / 6.6 / 6.2 | 132.8 / 141.9 / 136.0 |
| k1000 | 10.4 / 15.8 / 8.9 | 113.0 / 101.5 / 109.8 |
| flat | 9.6 / 10.2 / 12.5 | 111.6 / 109.8 / 129.4 |

### C1 verdict (pre-registered primary)

Transfer vs ts, branches at 900 s, Holm across the six comparisons:

| Set | ours | | k1000 | | flat | |
|---|---|---|---|---|---|---|
| | ts → transfer | Holm p (MW / Wilcoxon) | ts → transfer | Holm p | ts → transfer | Holm p |
| small s1 | 72.5 → 84.8 | 1.0 / 0.66 | 69.2 → 57.2 | 1.0 / 1.0 | 30.5 → 22.0 | 0.56 / 1.0 |
| big s1 | 60.2 → 77.4 | 0.57 / 0.12 | 57.2 → 65.1 | 1.0 / 1.0 | 58.2 → 56.5 | 1.0 / 1.0 |
| chain s1 | 37.5 → 41.5 | 1.0 / 0.66 | 37.6 → 35.9 | 1.0 / 1.0 | 41.5 → 30.5 | 0.42 / 0.98 |
| chain s2 | 19.4 → 12.1 | 0.57 / 0.63 | 22.5 → 7.6 | **0.037** / 0.19 | 22.8 → 29.6 | 1.0 / 1.0 |
| chain s3 | 14.2 → 15.6 | 1.0 / 0.82 | 18.0 → 12.2 | 1.0 / 1.0 | 17.8 → 5.9 | **0.043 / 0.047** |
| chain s4 | 11.2 → 6.6 | 0.49 / **0.047** | 10.4 → 15.8 | 0.45 / 0.86 | 9.6 → 10.2 | 1.0 / 1.0 |

**The pre-registered criterion is not met.**
- When the old statistics come from a normal 15-minute cost-ts campaign, cost-transfer does not
  beat a cost-ts rerun on branches in any set, under any prior.
- Every comparison that survives Holm favours ts: ours at chain step 4 (Wilcoxon), k1000 at step 2
  (Mann–Whitney), and flat at step 3 (both tests).
- What does hold under ours is the input count. Transfer adds corpus entries on 5 of the 6 sets
  (+7–36%, significant on small, big and chain s1). Those entries mostly do not reach new source
  branches.

Read with E7, this narrows the claim. Old per-input statistics help when they are rich and evenly
spread: E1–E7 used 4 CPU-hours of round-robin on the old version. They do not help when they come
from one short, concentrated campaign of the same scheduler, which is the realistic CI setting.
In that setting, the scheduler's own counts are dominated by:
- entries it has already exhausted, which are then marked as low-rate;
- entries it never ran, which stay at n = 0.

Neither tells the next run much about the new version. Over the chain, the summed counts may also
grow stale. The decay option (E3) and the exhaustion model (X1) are aimed at exactly this, and
are the natural next things to try in this protocol.

**Why C1's old counts help less than E7's (measured, Nov 23).**
- Each source of old counts is scored against M1's new-version round-robin: 8 × 30 min, equal
  executions per input. The scores cover the inherited inputs that M1-new ran (4,387 small,
  4,981 big).
- Each input is ranked by its smoothed old rate, (s + 0.5)/(n + 5000).
- *capture@10%* is the share of new-version successes produced by the top 10% of that ranking.
- Single-run rows are averaged over the 8 lineages.
- Script: `scripts/prior-quality.py`.

| Transition | Old source | Top 10% inputs' share of old executions | Inputs with ≥ 1 old success | capture@10% | Spearman |
|---|---|---|---|---|---|
| small | M1 old round-robin, 8 × 30 min (≈ E1–E7's prior) | 17% | 519 | **0.57** | 0.61 |
| small | C1 step 0, one 15-min cost-ts run (ours) | 51% | 132 | **0.29** | 0.56 |
| small | the same, k1000 / flat | 33% / 25% | 144 / 132 | 0.30 / 0.30 | 0.57 / 0.56 |
| small | C1 step 0, all 8 cost-ts runs pooled (ours) | 43% | 487 | 0.52 | 0.63 |
| big | M1 old round-robin | 23% | 405 | **0.37** | 0.51 |
| big | C1 step 0, one cost-ts run (ours) | 55% | 99 | **0.18** | 0.50 |
| big | the same, k1000 / flat | 40% / 31% | 108 / 96 | 0.18 / 0.19 | 0.50 / 0.50 |
| big | C1 step 0, 8 runs pooled (ours) | 48% | 383 | 0.32 | 0.55 |

1. **One CI-length run identifies only half as many of the new version's productive inputs.**
   capture@10% is 0.29 vs 0.57 on small and 0.18 vs 0.37 on big. Random selection gives about
   0.10.
2. **The cause is the amount of evidence, not the scheduler.** One run gives successes on only
   99–144 inputs, against 405–519. Pooling 8 cost-ts runs, with as many CPU-hours as the
   round-robin prior, recovers almost all of the gap (0.52 and 0.32).
3. **Cost-ts concentrates its executions.** Under ours, the top 10% of inputs get 51–55% of them,
   against 17–23% under round-robin. A flatter prior concentrates less, but predicts no better.
4. **Spearman barely differs** (0.50–0.57 vs 0.51–0.61). The coarse ordering survives. What one
   short run loses is the identity of the top inputs, which is what an exploiting scheduler acts
   on.
5. **Correction to an earlier statement.** One run does *not* leave more inputs at n = 0 than
   round-robin did: 35% (small) and 52% (big) in both. That set is almost the same in both sources
   and is mostly inputs that were not in the old run's corpus.
   - Those inputs have the *highest* new-version rate (6.7e-4 small and 4.3e-4 big, against about
     1e-4 for inputs the old run executed).
   - Every transfer arm leaves them at the population prior. This is a small, separate point in
     favour of the trust or decay machinery.
6. **There is only weak evidence of exhaustion.** Inputs run 10k–100k times in step 0 show 4e-4
   in that run, but 1.4–1.6e-3 when fuzzed fresh on the new version: 3–4× lower. Inputs run 1k–10k
   times show about 1.5× lower. But only 2–5 inputs per run fall in the top bin, so exhaustion is
   not the main story. Thin evidence is.

**libtiff timeouts.** LibAFL's default executor timeout is 5 s, and fredbear exits on the first
timeout. With that default, 33 of P2's 48 step-0 trials ended early (median end 785 of 900 s,
earliest 147 s).
- fredbear now has `--timeout-ms` (default 5000, so existing behaviour is unchanged).
- A test with 25 s, the timeout OSS-Fuzz gives libFuzzer (`runs/seeds/p2-t25`, 8 trials), still
  lost 4 of 8 trials at 455–808 s. These are genuine hangs, not slow inputs.
- P2 therefore needs fredbear to survive timeouts and crashes.

**Fix: `--recover` and `--mem-limit-mb`** (decided Nov 23, 2026).
- `targets/harness_shim.c` gives each input a CPU-time budget (`ITIMER_PROF`, user plus system
  time) and catches crash signals on an alternate stack.
- On either event it `siglongjmp`s out of the harness and returns Timeout or Crash to LibAFL.
  - Hangs are kept out of the corpus: the coverage map is cleared.
  - Crashes go to `crashes/`.
  - Counts are written to `recovered.txt`.
- `--mem-limit-mb` sets `RLIMIT_AS`, as libFuzzer's malloc limit does.
- A first version timed user CPU only. It still lost 4 of 8 trials (`runs/seeds/p2-rec-v1`). Those
  trials were allocating 5–10 GB, and page faults are system time, so LibAFL's wall-clock backstop
  fired first.
- With user plus system time, `--timeout-ms 1000` and `--mem-limit-mb 2560` (OSS-Fuzz's limit),
  all 8 test trials ran their full 900 s (`runs/seeds/p2-rec`). Each recovered from 0–2 hangs, with
  peak RSS of 1.8–2.4 GB.
- P2 uses these three flags in every run and arm (`chain-step.py --extra`).
- The libxml2 and libpng experiments ran without them. Results with and without the flags differ
  only in trials that hit a hang or crash.
- The first P2 step 0 is kept in `runs/seeds/p2-v1`, unused. P2 step 0 was rerun as job 2015015.

**P2 step 1, first attempt (job 2015059): two more failures.**
- 9 of 144 trials died. Their logs (`slurm-logs/2015059/<task>.log`) show two causes:
  - 7 trials: "Rust cannot catch foreign exceptions". libtiff's harness is C++. Under the memory
    limit, `new` throws `std::bad_alloc`, and the exception cannot unwind through the Rust frames
    above the harness, so the process aborts. Five of these were lineage 1 (`ours`, both
    transitions), and died within 25–40 s, while loading lineage 1's step-0 finds.
  - 1 trial (`ours/a` ts-1, at 39 s): the Rust side itself failed an allocation (`OutOfMemory`)
    under the 2560 MB cap.
  - 1 trial (`k1000/a` ts-1, at 884 s): SIGSEGV with no message, at the cap (peak RSS 2.5 GB).
    Cause not identified.
  - The list is in `runs/seeds/p2/s1-failed.txt`.
- Fix: `targets/cxx_guard.cc` calls the harness inside `try`/`catch`. The libtiff build links it
  and compiles the shim with `-DFREDBEAR_CXX_GUARD`. A caught exception counts as an
  out-of-memory input: its coverage map is cleared (like a hang), and it is counted as `ooms` in
  `recovered.txt`. C targets are unchanged.
- The coverage job (2015060) was OOM-killed: replays have no memory cap, and some libtiff inputs
  allocate several GB. `coverage.py --mem-limit-mb` now caps each replay's address space.
  Coverage for the 135 surviving trials was redone with 2560 MB, the same cap as fuzzing (job
  2017357, all OK).
- Smoke test of the guarded binary on the worst case (`ours/b` lineage 1, job 2017355):
  - At 2560 MB it still aborted while loading the corpus. The Rust side's own 1 MB allocation
    failed, because that lineage's corpus plus the harness's allocations do not fit.
  - At 3584 MB it ran the full 120 s, recovering 2 hangs.
- **Rerun:** every arm of each affected lineage was moved to `runs/seeds/p2/s1-v1` and rerun at
  3584 MB with the guarded binary, coverage included (15 trials, jobs 2017579/2017580). The
  lineages are k1000/a 1 and ours/a 1, and ours/b 1, 4 and 8. Rerunning all arms keeps every
  lineage's arms paired under the same cap. All other P2 trials ran at 2560 MB.

**Truncated trials.** fredbear exits on the first crash or timeout (LibAFL's default executor
timeout; there is no restarting manager).
- In step 1, `c1/k1000/big/pooled-7` crashed at 684 s. The libxml2 harness aborted with "pull/push
  parser roundtrip mismatch", and the input is in its `crashes/`. That trial's 900-s values are
  its values at 684 s.
- The libtiff base run `base-4.6.0-3` hit a timeout at 1,207 s (LibAFL exit 55). It is kept as part
  of P2's base corpus.

### P2 results: libtiff, C1 protocol (step 1)

- Setups: a is 4.5.1 → 4.6.0, b is 4.6.0 → 4.7.0. Branches gained at 900 s, mean over 8
  lineages.
- All 144 trials ran to 900 s, with 232 hangs recovered and no crashes or out-of-memory inputs.
- Primary: transfer vs ts, Holm across a and b for each prior.

| Prior | Set | ts | transfer | pooled | transfer vs ts | Holm p (MW / Wilcoxon) |
|---|---|---|---|---|---|---|
| ours | a | 129.0 | 122.4 | 148.6 | ×0.95, A12 0.61 | 0.80 / 0.70 |
| ours | b | 102.1 | 87.8 | 104.9 | ×0.86, A12 0.37 | 0.80 / 0.70 |
| k1000 | a | 160.4 | 199.0 | 188.9 | ×1.24, A12 0.50 | 1.00 / 1.00 |
| k1000 | b | 84.1 | 88.6 | 78.4 | ×1.05, A12 0.48 | 1.00 / 1.00 |
| flat | a | 68.9 | 92.8 | 72.5 | ×1.35, A12 0.55 | 1.00 / 0.77 |
| flat | b | 13.4 | 28.4 | 48.8 | ×2.12, A12 0.57 | 1.00 / 0.77 |

- **No prior meets the primary.** libtiff gains vary widely between lineages (within one arm,
  e.g. 39–405 branches), so the mean ratios are noise. A12 stays near 0.5 everywhere.
- **Inputs kept:** transfer keeps a few more inputs than ts (×1.12–1.47), but none of these
  differences is significant after Holm.
- **The one nominal result** is pooled vs ts under flat on b: 48.8 vs 13.4 branches, MW p 0.040,
  unadjusted.
- **Reading:** libtiff replicates C1's libxml2 result. With one 15-minute CI run's counts,
  transfer does not beat a cost-ts rerun.

## C2: old statistics pooled from parallel fuzzing instances

**Why.** In C1 a single 15-minute cost-ts run left counts too thin to help (see "Why C1's old
counts help less than E7's"). Summing 8 such runs recovers most of the predictive value
(capture@10%: 0.52 vs 0.29 on small, 0.32 vs 0.18 on big). Large projects already fuzz each
release on many machines at once (OSS-Fuzz/ClusterFuzz), so pooling per-input counts across
parallel instances is a realistic source of old statistics. C1's chain showed that summing counts
across *releases* does not help.

**Protocol** (`scripts/chain-step.py --workers 8`). 8 lineages per setup, prior Beta(1, 5000)
everywhere.
1. **Initial release (step 0):** each lineage runs 8 parallel instances of normal cost-ts on the
   old version, 15 min each, from the base corpus. The seeds are 10000 + 100·l + w.
2. **Next release (step 1):** the instances' finds are merged into the corpus, as a corpus sync at
   the end of a parallel campaign does. Then three single 15-minute runs, paired by lineage:
   - **ts:** a cost-ts rerun, no counts;
   - **transfer:** cost-transfer with the per-input counts summed over all 8 instances;
   - **pooled:** the pooled-rate control.

| Setup | Base corpus | Releases |
|---|---|---|
| small | base-2.14.5 | 2.14.5 → 2.14.6 |
| big | base-2.14.6 | 2.14.6 → 2.15.0 |

**Pre-registered analysis** (fixed Nov 23, 2026, before the runs):
- **Primary:** transfer vs ts, branches gained at 900 s, on small and big. Holm across the two.
  Reported with both the two-sided Mann–Whitney test and the exact Wilcoxon signed-rank test on
  lineage pairs. The method works in this setting if both tests give Holm p < 0.05 with
  transfer ahead.
- **Secondary:** transfer vs pooled, and inputs gained, with Holm within each family.
- **Diagnostic:** `scripts/prior-quality.py` scores of the pooled 8-instance counts. These should
  match the 0.52 and 0.32 measured from C1's 8 independent step-0 runs.

**Results** (step 0: job 2015413; step 1: 2017334; coverage: 2017335; all 128 + 48 + 48 tasks
finished without failures). Gains over the merged corpus at 900 s, 8 lineages; mean values:

| Set | Outcome | ts | transfer | pooled | transfer vs ts | Wilcoxon p | transfer vs pooled |
|---|---|---|---|---|---|---|---|
| small | branches | 31.0 | 38.8 | 37.0 | ×1.25, A12 0.62 | 0.078 | ×1.05, p 0.79 |
| small | lines | 16.9 | 22.8 | 21.5 | ×1.35, A12 0.68 | 0.047 | ×1.06, p 0.66 |
| small | inputs | 161 | 229 | 223 | ×1.42, A12 0.97 | 0.0078 | ×1.03, p 0.88 |
| big | branches | 38.0 | 45.8 | 42.9 | ×1.20, A12 0.81 | 0.078 | ×1.07, p 0.47 |
| big | lines | 57.6 | 60.0 | 57.5 | ×1.04, A12 0.45 | 0.95 | ×1.04, p 0.61 |
| big | inputs | 236 | 329 | 346 | ×1.40, A12 1.00 | 0.0078 | ×0.95, p 0.10 |

- **Primary** (transfer vs ts, branches at 900 s, Holm over small and big): MW p 0.43 and 0.075;
  Wilcoxon p 0.16 and 0.16. **Not met.**
- **Per-lineage branch differences** (transfer − ts):
  - small: +15 −10 +27 +9 0 +1 +6 +12;
  - big: +5 +21 0 +9 +1 +17 +14 −1.
- **Over time:** transfer is ahead at every coverage time.

  | Set | 300 s | 600 s |
  |---|---|---|
  | small | 18.6 vs 10.5 | 32.2 vs 18.9 (Wilcoxon p 0.031) |
  | big | 22.9 vs 17.6 | 36.5 vs 29.9 (Wilcoxon p 0.047) |

  The Wilcoxon p values are unadjusted, and these times are not part of the primary.
- **Pooled vs ts:** branches ×1.19 and ×1.13 (n.s.); inputs ×1.39 and ×1.47 (Wilcoxon p 0.0078
  on both). The pooled control reproduces most of transfer's gain.
- **Diagnostic** (`scripts/prior-quality.py`): the pooled 8-instance counts score capture@10%
  0.53 (small) and 0.32 (big), as predicted (0.52 and 0.32 from C1's 8 independent runs). One
  instance alone scores 0.27 and 0.18.
- **Absolute gains are smaller than C1's** because the step-1 corpus already contains 8
  instances' finds.

**Reading.**
- With pooled parallel counts, the sign flips from C1. Transfer is ahead of the rerun on both
  transitions, in 12 of 16 lineages, and it keeps 40% more inputs.
- The branch effect is too small to clear the pre-registered bar with 8 lineages.
- The pooled-rate control is about as good. So the evidence supports "carry over the old
  executions and the overall rate" more than "carry over which inputs succeeded".
- This meets the "positive signs" condition for the 1-hour follow-up.

**C2-long** (started Nov 23, 2026, `runs/seeds/c2long`). The same design with 1-hour runs for both
releases (`--secs 3600 --times 0,900,1800,2700,3600`): 128 CPU-hours for step 0 plus 48 for step 1.
- Step 0 is job 2017574 (12 CPUs, leaving room for the libtiff reruns).
- Step 1 and coverage are submitted automatically when it finishes.
- The pre-registered analysis is unchanged, at 3600 s.

### C2-long results (1-hour runs)

- **Jobs:** step 0 is 2017574 (128 × 1 h, all OK); step 1 is 2019187 (48 × 1 h); coverage is
  2019188.
- **One truncated trial:** `big/s1/transfer-1` hit the known libxml2 harness abort ("pull/push
  parser roundtrip mismatch") at 715 s. Its later values are its 715-s values. Leaving out big
  lineage 1 changes nothing: 35.1 vs 33.1.
- Gains over the merged corpus, mean over 8 lineages:

| Set | Outcome | ts | transfer | pooled | transfer vs ts | Wilcoxon p | transfer vs pooled |
|---|---|---|---|---|---|---|---|
| small | branches @3600 | 6.9 | 7.2 | 8.1 | ×1.05, A12 0.49 | 0.84 | ×0.89, p 0.81 |
| small | inputs @3600 | 141 | 202 | 203 | ×1.43, A12 0.98 | 0.0078 | ×0.99 |
| big | branches @3600 | 32.6 | 33.5 | 35.0 | ×1.03, A12 0.54 | 0.66 | ×0.96, p 0.84 |
| big | inputs @3600 | 328 | 408 | 445 | ×1.24, A12 0.86 | 0.11 | ×0.92 |

- **Primary** (Holm over small and big): p = 1.00 on both tests. **Not met.**
- **Per-lineage branch differences** (transfer − ts):
  - small: −4 +5 +13 −12 0 +1 −10 +10;
  - big: −7 +12 +8 −11 +13 +3 −11 0.
- **Branches over time** (transfer vs ts):

  | Set | 900 s | 1800 s | 2700 s |
  |---|---|---|---|
  | small | 1.2 vs 2.8 | 2.4 vs 3.8 | 3.9 vs 6.1 |
  | big | 24.4 vs 21.2 | 27.9 vs 26.8 | 30.2 vs 29.6 |

  No time shows a significant difference.
- **Diagnostic** (`scripts/prior-quality.py`):

  | Counts | Inputs with ≥ 1 success (small / big) | Catch@10% (small / big) |
  |---|---|---|
  | 1-hour, 8 instances pooled | 710 / 591 | 0.49 / 0.31 |
  | 1-hour, one instance | — | 0.34 / 0.21 |

  More evidence than the 15-minute pool, but no better prediction. (The ground truth is M1's
  round-robin from the base corpus, not the merged step-1 corpus.)
- **Reading:**
  - 8 CPU-hours of old-release fuzzing leave little for the next release to find on these
    transitions (small: about 7 branches per hour).
  - The finds that the old counts would steer towards are already in the merged corpus.
  - The 15-minute C2 signal was the early part of that same harvest, and it disappears once the
    old campaign is long enough.

## Crashes

No trial in M1 or E1–E6 produced a crash: zero files in `crashes/` across about 540 trials on both
transitions. The fuzzing builds use SanitizerCoverage only, with no AddressSanitizer or
UndefinedBehaviorSanitizer, so only hard crashes such as segfaults would register. Fifteen-minute
campaigns on mature libxml2 releases find none. Bug finding therefore cannot be compared with
these builds. That would need sanitizer builds, or a benchmark with known bugs such as Magma, which
includes libxml2 and libpng. Coverage remains the only outcome.

**Update (C1).** E7 and C1 step 1 add about 530 more libxml2/libpng trials, with one crash:
`c1/k1000/big/s1/pooled-7` at 684 s on 2.15.0. The harness's own consistency check aborted with
"pull/push parser roundtrip mismatch", meaning the push parser and the pull parser disagreed on
the same input. That is a correctness discrepancy, not a memory error. It has not been triaged.
One crash cannot separate the arms.

Since fredbear exits at the first crash or timeout, these events also cut trials short. Before
long campaigns (E8), it should keep fuzzing after a crash, by restarting or forking.

## Reproducing

All commands run from `fuzzer/` on FarmShare; outputs go to `runs/seeds/` (git-ignored). The task
files there list every trial's exact command:

- **Builds.** `runs/seeds/build-next.sbatch` builds the current code as
  `targets/libxml2/build/<v>/fredbear-next`; E3–E6 used that binary (`BIN=fredbear-next`). M1, E1 and
  E2 used `build/<v>/fredbear` built from the same code before `--seed-decay`, `--seed-cost`,
  `--seed-minimizer` and `--trust-mode` existed. With default flags the current code picks entries the
  same way, but it also tracks covered indexes per entry for the minimizer.
- **M1:** `runs/seeds/m1/tasks.txt` (old-version arm on the old binary, new-version arm on the new
  binary, `--seeds queue`, 1,800 s). Analyse with `scripts/seed-stats.py runs/seeds/m1/<t>
  [--groups runs/seeds/reach-small.csv]`.
- **Labels:** `runs/seeds/reach.sbatch` (`scripts/changed-reach.py`; needs LLVM, so not iron-04).
- **Priors and corpus lists:** `scripts/seed-priors.py` rebuilds every file in `runs/seeds/e1/` and
  `runs/seeds/absorbed/` from M1 and the labels; it reproduces the files used byte for byte.
- **E1–E6:** `runs/seeds/e<k>/tasks.txt`, generated by `scripts/seed-tasks.sh` (E3–E6 with
  `BIN=fredbear-next NAMES=runs/seeds/absorbed/inherited-<t>.names
  EXTRA_CORPUS="runs/seeds/m1/<t>/old-{1..8}/new"`), and `runs/seeds/e<k>/coverage.sbatch`. Submit
  with `slurm/fresh sbatch -c 14 --mem=56G -t <time> slurm/pack.sbatch <tasks file>`. Analyse with
  `scripts/analyze.py runs/seeds/e<k>/<t> --planned <pairs>`, using each section's planned
  comparisons, for example E4:
  `--planned ts-transfer:pooled,cost-transfer:ts-transfer,cost-transfer:queue,cost-ts:queue`.
- **C1, P1, P2, C2, C2-long (CI-style lineages):** `scripts/chain-step.py <step> --root <dir>
  --base <v> --versions <v0>,<v1>,... --prior <a0>:<b0>` writes each step's `tasks.txt` and
  `coverage-tasks.txt`. Run step k only after step k − 1.
  - Extra flags: `--pooled` adds the pooled-rate arm, and `--workers 8` gives step 0 eight
    parallel instances (C2).
  - C2-long adds `--secs 3600 --times 0,900,1800,2700,3600`.
  - For libpng and libtiff: `--target png|tiff`.
  - libtiff also needs `--extra '--recover --timeout-ms 1000 --mem-limit-mb 2560'`. Its coverage
    tasks need `--mem-limit-mb` too.
  - The combined task files are `runs/seeds/{c1,p1,p2,c2,c2long}/s<k>-tasks.txt`.
  - Submit with `slurm/pack.sbatch` as above.
  - Analyse with `scripts/chain-analyze.py <root> <step> [--time <s>] [--holm <root>:<step> ...]`.
  - Prior quality: `scripts/prior-quality.py`.
- **libtiff builds:** `targets/libtiff/build.sh <v>`, and `COV=1 targets/libtiff/build.sh <v>` for
  the coverage replay. The build links `targets/cxx_guard.cc`.
