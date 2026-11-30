# Stopping Results Log: when to stop fuzzing a release

Nov 30, 2026. Code in [`stopping/`](../stopping/). Everything here is **offline**: no new fuzzing
campaigns were run. All numbers come from replaying the 757 logged test campaigns in
`fuzzer/runs/` (their `coverage.csv` files).

## Bottom line

1. **Information from earlier releases has value at this decision level.** At a stopping decision,
   a Bayesian discovery-curve model with a prior built from the previous release beats the same model with a flat prior.
   - Pooled over 757 test runs, it has 0.7–3.7 fewer edges of regret per run at costs of 30–300 CPU-seconds per edge
     (paired bootstrap CIs exclude 0).
   - It predicts a run's remaining gain with about a third less log-error than in-run data alone
     (median 0.54–0.58 vs 0.80–0.84).
   - So "carry over the previous release" pays off here, unlike operator priors (RESULTS.md) and seed priors
     (RESULTS-SEEDS.md).
2. **Adaptive stopping saves a lot of CPU when compute is expensive relative to an edge.**
   - With one edge worth 30 CPU-seconds, the best policy uses 37% of the CPU and keeps 77% of the
     edges. Its regret against the hindsight oracle is 6.8 edges per run, against 16.1 for running the full horizon.
   - When an edge is worth 1 CPU-minute or more, running the full 15-minute horizon is already close to optimal on most
     groups. The decision then only matters on 1-hour campaigns of saturated releases (C2-long).
3. **No policy is best everywhere. The cross-version Bayesian policy is the most robust**, which is the same
   pattern as the Stage 1 simulation.
   - Hierarchical release prior, one-block VOI lookahead (`bayes-xv-voi`).
   - Across 60 group × cost cells (10 groups × 6 costs, base groups excluded), its worst cell is 9.9 edges
     per run worse than the best policy for that cell. Every alternative has a worst cell of 11 edges or more
     (plateau rule 11.2, tuned fixed budget 55.9, full horizon 347).
   - Its mean excess regret is also the lowest: 1.6. Next come its own myopic version (2.2) and flat Bayes with VOI (2.7),
     then the simple rules (3.0–3.8).
   - But on average it does **not** beat the simplest cross-version baseline: reuse the fixed budget that
     was best on the previous release (`fixed-tuned`). Pooled, the difference is not
     significant at any cost except the cheapest.
   - Its advantage is that it does not fail catastrophically when a release behaves differently from the last
     one. `fixed-tuned` loses 30–56 edges per run on C2-long.
4. **A prior built naively from the previous release is overconfident and fails badly when the regime shifts.**
   - Mean gain per campaign changes by a factor of 0.07–22 from one release to the next. Runs within a
     release vary much less (CV 0.01–1.3, usually below 0.5).
   - A hierarchical prior on the release-to-release ratio fixes the failure. It is learned leave-one-group-out from other
     experiments: log ratio ~ N(−0.2, 0.9²), about ×0.8 per release.
   - On C2-long small at 30 s/edge, it cuts regret from 52.6 to 3.2 edges per run.
5. **CS 238 observations.**
   - Under this model, one-step (myopic) and open-loop lookahead stopping are *provably identical*: the expected
     gain curve is a nonnegative mixture of concave functions, so it is concave (monotone stopping
     problem). They chose the same stopping time in all 2 × 4,542 run × cost cells.
   - Only closed-loop lookahead, which values the information gained by continuing, can differ. VOI helps a lot when the prior is weak
     (flat: −3.8 to −4.8 edges per run at 30–120 s/edge) and little when it is strong (naive prior: ≈ 0).
     With the hierarchical prior it is in between, and it is what makes that policy robust.

## Question

At release *k*, a CI job fuzzes the new version from the merged corpus. After every 10 seconds it
decides whether to **continue** or **stop**. Stopping banks the CPU. The reward of stopping at τ is

  G(τ) − λτ

- G(τ) is the number of edges gained over the inherited corpus (`edges(t) − edges(0)` in `coverage.csv`).
- 1/λ is the number of CPU-seconds one new edge is worth. We sweep 1/λ ∈ {10, 30, 60, 120, 300, 900} s.

Can what earlier releases' campaigns looked like make this decision better than in-run data alone?

**Why this decision.** The earlier transfer ideas failed for two reasons:
- within-campaign learning catches up within a minute (operators);
- the old campaign had already used up what the old data pointed to (seeds).

The shape and size of a release's discovery curve is different on both counts. A run can't learn its own asymptote early, and
learning it doesn't use it up.

## Data

`stopping/data.py` groups runs into **families**: same target, same pipeline, and the same scheduler prior
for the C1/P1/P2 sets. Each run has a **step**, its position in the release sequence. A test episode is a
run at step k ≥ 1. Everything a policy may know comes from that family's runs at step k − 1.

| Group | Families | Releases | Horizon | Test runs |
|---|---|---|---|---|
| libxml2/c1-chain | 3 (scheduler priors) | 2.15.0 → 2.15.1 → 2.15.2 → 2.15.3 → 2.15.4 | 15 min | 288 |
| libxml2/c1-small, c1-big | 3 + 3 | 2.14.5 → 2.14.6; 2.14.6 → 2.15.0 | 15 min | 72 + 71 |
| libxml2/c2-small, c2-big | 1 + 1 | as above; step 0 is 64 parallel instances | 15 min | 24 + 24 |
| libxml2/c2long-small, -big | 1 + 1 | as above | 1 h | 24 + 23 |
| libtiff/p2-a, p2-b | 3 + 3 | two libtiff transitions | 15 min | 72 + 72 |
| libpng/p1 | 3 | 1.6.45 → 1.6.46 | 15 min | 72 |
| base runs (libpng, libxml2, libtiff) | 3 | from the seed corpus | 1 h | 15 |

- Runs with truncated logs are left out (two runs, at 684 s and 715 s).
- The base groups have only 3 test runs each, so they are left out of the robustness table.
- Step 0 of C1/C2/P1/P2 runs from the base corpus. Later steps run from the merged corpus. So
  "previous release" data come from a campaign in a different state, which is exactly what a real pipeline would have.

**Release-to-release change** (mean gain at a common horizon, current release over previous release):

- libxml2 c1-chain: 0.45–0.95 per step, mostly declining (about 92 → 40 → 24 → 15 → 10 edges per 15 min under `ours`).
- c1-small 0.44–0.69, c1-big 0.92–1.46, c2-small 0.32, c2-big 0.70.
- **c2long-small 0.07, c2long-big 0.23.** After 8 CPU-hours on the old release, the new one has
  almost nothing left.
- libtiff p2: 0.42–2.19. **libpng p1: 3.3–22**: 1.6.46 adds the mDCV/cLLI code, where the step-0 runs on 1.6.45
  found almost nothing.
- Within-release CV of the previous step's gain: 0.01–1.3, usually below 0.5.

## Model (`stopping/model.py`)

**Discovery curve (Poisson–gamma species model).**
- A release has R undiscovered reachable edges, each with a per-second discovery rate drawn from Gamma(α, 1/β).
- So E[G(t)] = R·F(t), with F(t) = 1 − (1 + t/β)^(−α). This is heavy-tailed: each further edge costs more time.
- The edges found in second j are Poisson(R·ΔF_j).
- Discoveries come in clumps (one input adds several edges), so the likelihood is tempered by an
  overdispersion φ = E[y²]/E[y] over 1-second bins, measured on the previous release. φ ranges from 2.1
  (libxml2) to 12.9 (libtiff).

**Belief.**
- A 25 × 34 grid over (α, β): α ∈ [0.01, 10] and β ∈ [0.3 s, 10⁵ s], both log-spaced.
- Given the shape, R has a conjugate Gamma posterior, so it is integrated out exactly. The posterior is
  exact on the grid and costs about 1 ms per update.

**Priors.**
- `flat`: uniform over the shape grid. G_H ~ Gamma(0.3, mean 50).
- `xv-naive`:
  - Shape: the average of the previous release's per-run shape posteriors, mixed with 10% uniform.
  - G_H: Gamma moment-matched to the previous release's gains, with the variance doubled.
- `xv` (hierarchical):
  - Shape: as in `xv-naive`.
  - G_H: the previous mean × r, with log r ~ N(μ, σ²), converted to a Gamma with the same mean and CV.
  - μ and σ are estimated from every release transition in the *other* groups (leave-one-group-out).
    This gives μ ≈ −0.2 (×0.8 per release) and σ ≈ 0.9, almost the same whichever group is held out. The
    resulting Gamma shape is about 0.8, so the prior on *how much* the release will yield is weak, while the prior on
    the *curve shape* is kept.

## Policies (`stopping/evaluate.py`)

All policies decide every 10 s. The knobs of the simple rules are tuned per cost on the previous release's runs.

| Policy | Rule | Uses history? |
|---|---|---|
| `oracle` | Best stopping time in hindsight (upper bound) | n/a |
| `full` | Run the whole horizon (status quo CI) | no |
| `fixed-tuned` | The fixed budget that was best on the previous release | yes (tuned knob) |
| `plateau-tuned` | Stop after m s without a new edge; m tuned | yes (tuned knob) |
| `rate-tuned` | Stop when the rate over the last w s falls below λ (a Good-Turing-style rule); w tuned | yes (tuned knob) |
| `prior-plan` | Fixed budget planned from the cross-version prior alone | yes (prior) |
| `bayes-flat-myopic` | Stop when E[gain in the next block] ≤ λ·Δ, flat prior | no (φ only) |
| `bayes-flat-voi` | One-block closed-loop lookahead: continue if E_y[y + V_open(t+Δ, belief after y)] > λΔ | no (φ only) |
| `bayes-xv-myopic`, `bayes-xv-voi` | As above, hierarchical cross-version prior | yes (prior) |
| `bayes-xvnaive-*` | As above, naive cross-version prior | yes (prior) |

- Open-loop lookahead (`*-lookahead` in `results/*/summary.md`) is also implemented. It is identical to
  myopic, as explained in Bottom line point 5.
- **Evaluation is exact.** Stopping doesn't change what the campaign found before the stop, so a policy's result on
  a logged run is the run truncated at its stopping time. There is no off-policy correction, and every policy is scored on the
  same runs, so the between-job noise that troubled RESULTS.md §8 does not enter the comparisons.

## Results

### 1. Predicting the rest of a run (`stopping/predict.py`)

Predicting G(H) − G(t) at time t, over all 757 test runs. Each cell is the mean absolute error in edges / the median
|log((pred+1)/(true+1))|.

| t | linear extrapolation | Bayes, flat prior | prior only (naive) | Bayes, naive xv prior | prior only (hier) | Bayes, hier xv prior |
|---|---|---|---|---|---|---|
| 30 s | 2022 / 2.20 | 36.3 / 0.80 | 32.5 / 0.59 | 31.9 / 0.53 | 50.1 / 0.88 | 29.7 / 0.57 |
| 60 s | 1154 / 1.29 | 32.8 / 0.83 | 31.3 / 0.57 | 29.7 / 0.53 | 47.6 / 0.86 | 26.2 / 0.54 |
| 120 s | 644 / 1.01 | 28.7 / 0.84 | 29.5 / 0.55 | 27.6 / 0.49 | 43.6 / 0.84 | 24.0 / 0.56 |
| 300 s | 54.7 / 1.01 | 21.3 / 0.82 | 24.2 / 0.54 | 23.2 / 0.53 | 33.8 / 0.73 | 19.1 / 0.58 |
| 600 s | 24.7 / 0.77 | 13.1 / 0.66 | 16.8 / 0.59 | 17.4 / 0.59 | 21.6 / 0.79 | 12.5 / 0.56 |

- **The previous release alone (naive prior) predicts the rest of a new run better than the run's own first 10 minutes**,
  on median log-error (0.54–0.59 vs 0.66–0.84). Combining the two is best on mean error. The hierarchical prior on its own
  predicts worse (0.73–0.88), because it deliberately trusts the last release less; its value shows up once combined with in-run data.
- The exceptions are C2 and C2-long. There the naive prior is off by ×3–×14: median log-error 1.2–2.7 for the prior alone.
  Per-group tables are in `stopping/results/predict*/table.md`.

### 2. Stopping: pooled over all 757 test runs (`stopping/results/hier/summary.md`)

Each cell is the mean regret against the hindsight oracle, in edges per run, with CPU used % / edges kept % in brackets.

| Policy | 1 edge = 10 s | 30 s | 60 s | 120 s | 300 s | 900 s |
|---|---|---|---|---|---|---|
| oracle | 0.0 (9/60) | 0.0 (41/88) | 0.0 (61/96) | 0.0 (75/98) | 0.0 (85/100) | 0.0 (89/100) |
| full | 76.0 (100/100) | 16.1 (100/100) | 5.8 (100/100) | 2.1 (100/100) | 0.5 (100/100) | 0.1 (100/100) |
| fixed-tuned | 5.8 (14/58) | 8.0 (61/89) | 4.8 (84/97) | 2.3 (90/98) | 0.9 (91/99) | 0.5 (94/99) |
| plateau-tuned | 7.1 (17/61) | 6.1 (53/85) | 4.8 (73/92) | 4.5 (82/94) | 3.6 (85/95) | 3.5 (87/95) |
| rate-tuned | 5.2 (9/52) | 9.3 (48/78) | 6.8 (66/87) | 4.6 (77/92) | 2.5 (85/96) | 2.3 (88/96) |
| prior-plan (hier) | 13.8 (28/68) | 10.0 (72/93) | 5.2 (88/98) | 2.0 (91/99) | 0.8 (91/99) | 0.3 (97/100) |
| bayes-flat-myopic | 4.3 (2/43) | 14.3 (10/52) | 12.9 (29/68) | 9.1 (54/82) | 3.1 (83/95) | 0.6 (97/99) |
| bayes-flat-voi | 4.8 (3/44) | 10.5 (25/65) | 8.3 (49/80) | 4.3 (73/92) | 1.6 (92/98) | 0.4 (98/100) |
| bayes-xvnaive-myopic | 4.1 (9/53) | 7.6 (46/83) | 6.0 (68/91) | 2.7 (85/97) | 0.7 (95/100) | 0.2 (99/100) |
| bayes-xvnaive-voi | 4.4 (9/54) | 7.3 (50/85) | 5.8 (73/93) | 2.5 (88/98) | 0.6 (96/100) | 0.2 (99/100) |
| bayes-xv-myopic | 4.5 (3/44) | 8.6 (25/68) | 6.7 (46/82) | 4.0 (70/92) | 1.1 (89/98) | 0.2 (98/100) |
| bayes-xv-voi | 5.4 (7/48) | 6.8 (37/77) | 4.8 (60/89) | 2.7 (79/95) | 0.9 (91/99) | 0.2 (98/100) |

Paired differences, pooled over runs (mean regret difference in edges per run [95% bootstrap CI]; negative means the first
policy is better):

| Comparison | 10 s | 30 s | 60 s | 120 s | 300 s | 900 s |
|---|---|---|---|---|---|---|
| xv-voi − flat-voi | +0.6 [−0.4, +1.3] | **−3.7 [−4.9, −2.6]** | **−3.5 [−4.6, −2.4]** | **−1.6 [−2.2, −1.0]** | **−0.7 [−1.3, −0.2]** | **−0.2 [−0.4, −0.0]** |
| xv-voi − fixed-tuned | −0.4 [−1.6, +0.8] | −1.2 [−2.6, +0.1] | −0.1 [−1.0, +1.0] | +0.4 [−0.2, +1.1] | −0.1 [−0.3, +0.2] | **−0.3 [−0.4, −0.2]** |
| xv-voi − xvnaive-voi | **+1.0 [+0.2, +1.9]** | −0.6 [−1.6, +0.5] | **−1.0 [−1.7, −0.3]** | +0.2 [−0.3, +0.9] | **+0.2 [+0.1, +0.5]** | +0.0 |
| flat-voi − flat-myopic | **+0.5** | **−3.8 [−5.6, −2.4]** | **−4.7 [−5.9, −3.5]** | **−4.8 [−6.1, −3.7]** | **−1.5 [−2.1, −1.0]** | **−0.2** |

The pooled numbers weight the c1-chain group (288 runs) heavily. The per-group view follows.

### 3. Per group and robustness (`stopping/results/robustness.md`; base groups excluded)

Excess regret of each policy over the best non-oracle policy, per group × cost cell (10 groups × 6
costs = 60 cells):

| Policy | Mean excess (edges/run) | Worst excess | Worst cell | Cells within 1 edge of best |
|---|---|---|---|---|
| **bayes-xv-voi** | **1.6** | **9.9** | libtiff/p2-a @ 10 s | 30/60 |
| bayes-xv-myopic | 2.2 | 17.0 | libtiff/p2-a @ 30 s | 37/60 |
| bayes-flat-voi | 2.7 | 27.0 | libtiff/p2-a @ 30 s | 36/60 |
| plateau-tuned | 3.0 | 11.2 | c2long-small @ 120 s | 19/60 |
| rate-tuned | 3.1 | 30.5 | libtiff/p2-a @ 30 s | 22/60 |
| bayes-xvnaive-voi | 3.6 | 52.2 | c2long-small @ 30 s | 39/60 |
| fixed-tuned | 3.8 | 55.9 | c2long-small @ 30 s | 43/60 |
| bayes-flat-myopic | 5.2 | 53.0 | libtiff/p2-a @ 30 s | 31/60 |
| prior-plan | 6.5 | 71.9 | c2long-small @ 30 s | 38/60 |
| full | 24.0 | 347.0 | c2long-small @ 10 s | 36/60 |

Mean regret per run with one edge worth 30 CPU-seconds (best in bold):

| Group | n | full | fixed-tuned | rate-tuned | bayes-flat-voi | bayes-xvnaive-voi | bayes-xv-voi |
|---|---|---|---|---|---|---|---|
| libpng/p1 | 72 | 23.9 | 1.6 | **1.5** | 3.4 | 1.9 | 1.9 |
| libtiff/p2-a | 72 | **3.3** | 8.4 | 33.8 | 30.3 | 8.4 | 12.5 |
| libtiff/p2-b | 72 | 6.1 | **2.5** | 6.7 | 20.6 | 4.7 | 11.1 |
| libxml2/c1-big | 71 | **2.3** | **2.3** | 3.6 | 7.6 | 3.5 | 3.4 |
| libxml2/c1-chain | 288 | 12.5 | 4.8 | 6.2 | 6.0 | **4.7** | 5.9 |
| libxml2/c1-small | 72 | 7.0 | 7.0 | 7.6 | 13.0 | **5.8** | 10.0 |
| libxml2/c2-big | 24 | 4.7 | 4.7 | 5.2 | 6.8 | **4.6** | 5.3 |
| libxml2/c2-small | 24 | 11.7 | 11.7 | 8.7 | **4.2** | 8.5 | 5.8 |
| libxml2/c2long-big | 23 | 92.8 | 37.4 | 8.7 | **3.8** | 31.2 | 5.6 |
| libxml2/c2long-small | 24 | 108.0 | 56.3 | 17.0 | **0.8** | 52.6 | 3.2 |

The 60 s and 120 s versions are in `stopping/results/robustness.md`.

**Per-group findings:**
- **Where consecutive releases look alike, history-driven rules win.** This covers c1-chain, c1-small/big and p1.
  `fixed-tuned` and the naive prior are at or near the best. The hierarchical prior gives back 1–4 edges per run,
  because it deliberately trusts the last release less.
- **Where the release regime shifts, history-driven rules fail badly.** On C2-long (a fresh release after 8
  CPU-hours on the previous one), the previous release says "keep going", but the new release is nearly
  exhausted. At 30–60 s/edge, `fixed-tuned` and `xvnaive` lose 24–56 edges per run. The hierarchical prior and the
  flat prior notice from in-run data and stop.
- **Where discoveries are bursty, in-run-only rules fail badly.** On libtiff (φ ≈ 13, long silent spells followed by
  bursts), flat Bayes and the rate rule stop during a silence and lose up to 20–34 edges per run (30 s/edge). History tells the
  cross-version policies that the silence is normal.
- `bayes-xv-voi` is never the worst policy and is within about 10 edges of the best everywhere. That is the robustness result
  in Bottom line point 3.

### 4. Value of information

- **Myopic vs open-loop lookahead:** the same stopping time in every run × cost cell, as the concavity argument predicts.
- **One-block closed-loop lookahead (VOI)** changes decisions only near the stopping boundary, as expected: away from
  it, the closed-loop value equals the open-loop value.
  - Flat prior: VOI removes 3.8–4.8 edges per run of regret at 30–120 s/edge, by not stopping during a silence the posterior
    is still unsure about.
  - Naive cross-version prior: no effect (posterior already confident).
  - Hierarchical prior: in between. 30 s/edge: 8.6 → 6.8; 60 s: 6.7 → 4.8; 120 s: 4.0 → 2.7.
  - At 10 s/edge, VOI is slightly worse (+0.3 to +0.9): when compute is that expensive, almost every run should stop at
    once, and keeping the option open costs a block.
- **Reading for the report:** VOI matters exactly when the belief is uncertain, and a weak
  release-level prior (forced on us by σ ≈ 0.9) is what makes it uncertain. Prior strength and lookahead depth
  substitute for each other.

### 5. Sensitivity (`stopping/results/sens/table.md`, `stopping/sens.py`)

Each row reruns the hierarchical evaluation (with VOI) with one knob changed. "Robustness" is over the 60
group × cost cells, base groups excluded, as in section 3.

| Config | Regret @30 s/edge: xv-voi / fixed-tuned / flat-voi | xv-voi − flat-voi @30 s [95% CI] | xv-voi robustness: mean / worst | xv-voi rank (of 9) |
|---|---|---|---|---|
| default | 6.7 / 7.5 / 10.1 | −3.4 [−4.6, −2.4] | 1.6 / 9.9 | 1 |
| uniform mix ε = 0 / 0.3 (default 0.1) | 6.7 / 7.5 / 10.1 | −3.4 | 1.6 / 10.2 and 9.8 | 1 |
| decision block 5 s / 30 s (default 10 s) | 6.8 and 6.3 / 7.6 and 7.1 / 10.4 and 9.6 | −3.6 and −3.3 | 1.6 / 10.0 | 1 |
| shape grid ×0.5 / ×2 points | 6.7 / 7.5 / 10.1 | −3.4 and −3.5 | 1.6 / 9.9 | 1 |
| overdispersion φ ×0.5 | 8.1 / 7.5 / 11.4 | −3.3 | 2.1 / 17.5 | 1 |
| overdispersion φ ×2 | 6.3 / 7.5 / 9.7 | −3.3 | 1.6 / 7.6 | 2 |
| release spread σ ×0.5 | 5.7 / 7.5 / 10.1 | −4.4 | 1.4 / 8.5 | 1 |
| release spread σ ×2 | 9.4 / 7.5 / 10.1 | −0.7 [−1.4, +0.1] | 4.0 / 30.1 | 5 |

- **The grid, the decision block and the uniform mix don't matter.** The grid change does move 1,047 Bayes stopping times,
  but the pooled numbers do not change.
- **Underestimating φ hurts:** the worst cell goes from 9.9 to 17.5. The likelihood then trusts bursts too much.
- **σ is the knob that matters.** Doubling it makes the prior almost flat: the gain over flat Bayes disappears and the
  worst cell triples. Halving it helps, but choosing σ by looking at these numbers would be tuning on the test data, so
  the default stays. This is the case for learning σ (and μ) along each chain (next steps, item 2).

## What went wrong along the way

- **The first VOI run was invalid.** Where a block's exposure underflows to 0 for some shapes, the
  negative-binomial log-pmf computed 0·log 0 = NaN. Every "stop?" comparison was then false, so the VOI
  policies always ran the full horizon. Fixed with `xlog1py`, plus an assertion in `evaluate.py`. All
  numbers above are from the corrected runs.
- **An early fitted-curve check divided by φ twice.** This affected only a sanity script, not the evaluation code.

## Limitations

- **Edges, not bugs.** These mature targets produce no crashes (RESULTS-SEEDS.md, Crashes section).
- **Short horizons.** Most horizons are 15 min, so "continue" past 900 s can only be scored on the 1-hour groups
  (C2-long, base). A real CI pipeline with a longer cap would have more to gain from stopping.
- **The cost is linear and the same for every run.** No shared budget across releases or targets has been tried (next steps).
- **The oracle uses hindsight on stair-step curves.** Part of the 5–7 edges of regret left at mid
  costs is not achievable by any causal rule.
- **The release-ratio hyperparameters (μ, σ) are learned across groups that share a target.** For example, the libxml2 C1 and C2
  groups share releases. Holding out the whole target would be stricter; σ barely moved when any single group was held out
  (0.81–1.07).
- **Sensitive to the release-ratio spread σ** (section 5). The other knobs barely matter.

## Possible next steps

1. **Budget across releases or targets (the "harder variant").**
   - Several releases or harnesses share B CPU-hours, and the policy repeatedly extends the campaign with the highest
     posterior marginal gain per second.
   - It can also be replayed exactly on these logs.
   - The robustness finding suggests the gain would come mostly from the C2-long-like (saturated) releases.
2. **Learn the release ratio within a pipeline.**
   - The chain shows a consistent decline (×0.45–0.95 per release).
   - A hierarchical model updated release by release (rather than from other groups only) might recover the
     losses on similar releases while keeping the robustness.
3. **Condition the release prior on the diff** (changed reachable lines). The libpng P1 jump (×3–22 for mDCV/cLLI) is the kind of
   case that needs it.
4. **One live demonstration:** the stopping rule is a few lines in the fuzzer's main loop (`fuzzer/src/main.rs`), and
   needs one real run per target to show the saved CPU.
5. ~~A sensitivity sweep~~: done, section 5.

## Started, not yet evaluated (Nov 30, 2026)

None of this is in the numbers above.

- **More release chains** (fredbear, 15 min, 6 lineages, cost-TS arm only, every step inheriting the previous corpus).
  Runs are in `fuzzer/runs/seeds/stop/`, and the job scripts are in `fuzzer/slurm/stop/`.
  - `png-a`: libpng 1.6.40 → 1.6.44, from the 1.6.39 base corpus. The harness changes at 1.6.44.
  - `png-b`: libpng 1.6.46 → 1.6.51, from the 1.6.45 base corpus. Almost saturated: 0–35 edges per step.
  - `tiff`: libtiff 4.6.0 → 4.7.2, from the 4.5.1 base corpus. The harness changes at 4.7.1. Steps 1–3 ran at a 3584 MB
    memory cap, because at 2560 MB a trial aborted while loading its corpus (as in P2).
  - Every step of a chain uses one fuzzer build, `build/<v>/fredbear-stop`. Releases whose `libharness.a` predated the
    current shim were rebuilt; their existing `fredbear`/`fredbear-next` binaries were restored afterwards.
  - libpng-b ran about 35% slower per execution than P1 (24k vs 37k execs/s), probably from sharing a node.
  - `data.py` knows these chains (`STOP_CHAINS`), but `load()` leaves them out unless `STOP_CHAINS=1`.
- **`evaluate.py --hier-online`:** the release-ratio prior is also updated along the family's own chain (Normal–Normal on
  the family's mean log ratio). The population level is estimated from other groups, and the within-family spread
  has a floor of 0.3. Implemented, not evaluated.
- **`budget.py`:** K = 4 campaigns from different groups share one budget, allocated in 10 s blocks.
  - Policies: equal split, a DP plan on the previous release's curves, a DP plan on the prior, and greedy on the
    posterior's next-block gain (flat and hierarchical priors). Scored against a hindsight DP oracle.
  - A 50-portfolio smoke test showed that an equal split is far worse than any other policy (+44 to +72 edges per
    portfolio). Planning on the previous release's curves is a strong baseline: greedy with the hierarchical prior
    beats it only at the tightest budget. Not yet run at full size.
- **Direction change:** the next phase moves from fredbear to stock AFL++. See [`PLAN-AFL.md`](PLAN-AFL.md).

## Reproducing

```bash
cd stopping
../.venv/bin/python data.py                          # builds curves.npz from fuzzer/runs/ and prints the families
../.venv/bin/python predict.py                       # results/predict/table.md        (naive prior)
../.venv/bin/python predict.py --hier --out results/predict-hier
../.venv/bin/python evaluate.py --out results/main --voi          # naive xv prior, ~11 min on one core
../.venv/bin/python evaluate.py --out results/hier --voi --hier   # hierarchical xv prior, ~11 min
../.venv/bin/python summarize.py results/hier all     # pooled table; "group" or "family" for per-group tables
```

- `curves.npz` (190 KB) holds every curve on a 1-second grid, so the evaluation can be rerun without
  `fuzzer/runs/`. It also holds the new chains' runs as of Nov 30, which are left out by default (see above).
  `python data.py` rebuilds it from `fuzzer/runs/`.
- Sensitivity sweep: `sbatch stopping/results/sens/sweep.sbatch` from `stopping/` (10 evaluations in parallel), then
  `python sens.py default=results/hier eps0=results/sens/eps0 ...`.
- `results/*/rows.jsonl` (about 10 MB each, one row per run × cost × policy) are git-ignored.
- The tables above are the record.
