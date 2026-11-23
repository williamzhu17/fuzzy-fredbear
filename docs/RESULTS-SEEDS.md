# Seed Scheduling Results Log

Experiments on **which corpus input to fuzz next** on a new version, using what a campaign on the
old version learned about each input. This follows `RESULTS.md`, whose operator-level experiments
(sections 6–8) found that transferring operator-family statistics does not help: the fuzzer
relearns operator preferences within about a minute, and the choice matters little. Per-input
statistics are the opposite case: there are thousands of inputs, and within one 15-minute
campaign each gets too few executions to learn which are productive.

Raw outputs are in `fuzzer/runs/seeds/` (git-ignored); the numbers below are the record. All runs
are on libxml2 with the `xml` harness, on FarmShare through Slurm, with uniform operator choice so
that only seed scheduling varies.

## Summary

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
