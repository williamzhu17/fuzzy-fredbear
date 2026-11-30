"""Shared-budget allocation across campaigns, scored by exact replay.

A portfolio is K campaigns (one test run from each of K different experiment groups, all at a
release step >= 1 with a 900 s log) that share a budget of B CPU-seconds. Each STEP seconds the
allocator gives one block to one campaign. Campaigns are independent, so the result of any
allocation is the sum of the logged runs truncated at their allocated times. This is a
multi-armed bandit with a budget (each campaign is an arm whose state is its posterior).

Policies
  equal        B / K each
  prev-plan    DP allocation on the previous release's mean curves (the naive cross-version plan)
  prior-plan   DP allocation on the cross-version prior's expected curves (open loop)
  greedy-flat  each block to the campaign with the largest posterior expected gain in the next
               block, flat prior (closed loop)
  greedy-hier  the same with the hierarchical cross-version prior
  oracle       DP on the true curves (hindsight upper bound)

The posterior expected gain is a mixture of concave curves, so the per-campaign myopic index is
also its best ratio index (gain per second over any lookahead), which makes greedy the
Gittins-style allocation for this belief.

Usage: python budget.py [--K 4] [--frac 0.25,0.5] [--reps 400] [--out results/budget]
"""
import argparse, json, os, sys
from collections import defaultdict
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data import load
import model as M
import evaluate as E

H = 900
STEP = E.STEP


def dp_alloc(curves, B):
    """Exact max of sum_i c_i[t_i] subject to sum t_i <= B, t_i multiples of STEP (c_i on that grid)."""
    nb = B // STEP
    best = np.zeros(nb + 1)
    choice = []
    for c in curves:
        n = len(c) - 1
        new = np.full(nb + 1, -np.inf)
        arg = np.zeros(nb + 1, dtype=int)
        for x in range(min(n, nb) + 1):
            cand = np.full(nb + 1, -np.inf)
            cand[x:] = best[: nb + 1 - x] + c[x]
            m = cand > new
            new[m], arg[m] = cand[m], x
        best = new
        choice.append(arg)
    # backtrack
    out, rem = [], int(np.argmax(best))
    for arg in reversed(choice):
        x = arg[rem]
        out.append(x)
        rem -= x
    return [x * STEP for x in reversed(out)]


def greedy(nexts, B):
    """nexts[i][j] = expected gain of campaign i's (j+1)-th block. Returns allocated times."""
    K = len(nexts)
    pos = [0] * K
    for _ in range(B // STEP):
        vals = [nexts[i][pos[i]] if pos[i] < len(nexts[i]) else -np.inf for i in range(K)]
        i = int(np.argmax(vals))
        if vals[i] == -np.inf:
            break
        pos[i] += 1
    return [p * STEP for p in pos]


def expected_next(prior, path):
    """Expected gain of the next block at t = 0, STEP, ..., H - STEP under the evolving posterior."""
    t = np.arange(0, H, STEP)
    coef0 = np.exp(prior.logw) * (prior.k * prior.theta / M.F[:, H])
    out = [float(coef0 @ (M.F[:, STEP] - M.F[:, 0]))]
    for j in range(len(t) - 1):
        tt = int(path.d[j])
        coef = path.w[:, j] * path.ER[:, j]
        out.append(float(coef @ (M.F[:, tt + STEP] - M.F[:, tt])))
    return np.array(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--K", type=int, default=4)
    ap.add_argument("--frac", default="0.1,0.25,0.5")
    ap.add_argument("--reps", type=int, default=400)
    ap.add_argument("--out", default="results/budget")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    meta, curves = load()
    keep = [i for i, m in enumerate(meta) if m["H"] in (900, 3600) and len(curves[i]) == m["H"] + 1]
    fams = defaultdict(lambda: defaultdict(list))
    for i in keep:
        fams[meta[i]["family"]][meta[i]["step"]].append(i)
    trans = E.transitions(meta, curves, keep)

    # One entry per test run (900 s logs only): its group, and per-policy inputs.
    grid = np.arange(0, H + 1, STEP)
    camp = []
    for fam in sorted(fams):
        steps = sorted(fams[fam])
        for k in steps[1:]:
            tests = [i for i in fams[fam][k] if meta[i]["H"] == H]
            if not tests:
                continue
            prev = [curves[i] for i in fams[fam][max(s for s in steps if s < k)]]
            prev_H = [g for g in prev if len(g) - 1 >= H] or prev
            phi = M.overdispersion(prev)
            lr = [r for gname, r in trans if gname != E.group_of(fam)]
            hier = (float(np.mean(lr)), float(np.std(lr, ddof=1)))
            xv = M.cross_version_prior(prev_H, H, phi, hier=hier)
            flat = M.Prior.flat(H)
            prev_mean = np.mean([g[np.minimum(grid, len(g) - 1)] for g in prev_H], axis=0)
            coef = np.exp(xv.logw) * (xv.k * xv.theta / M.F[:, H])
            prior_curve = coef @ M.F[:, grid]
            for i in tests:
                g = curves[i]
                camp.append(dict(
                    group=E.group_of(fam), fam=fam, run=meta[i]["path"], true=g[grid].astype(float),
                    prev=prev_mean, prior=prior_curve,
                    nf=expected_next(flat, E.Path(flat, phi, g, H)),
                    nh=expected_next(xv, E.Path(xv, phi, g, H))))
            print(f"{fam} step {k}: {len(tests)} runs", flush=True)

    groups = sorted({c["group"] for c in camp})
    by_group = defaultdict(list)
    for j, c in enumerate(camp):
        by_group[c["group"]].append(j)
    rng = np.random.default_rng(args.seed)
    rows = []
    for frac in [float(x) for x in args.frac.split(",")]:
        B = int(round(frac * args.K * H / STEP)) * STEP
        for r in range(args.reps):
            gs = rng.choice(groups, size=args.K, replace=False)
            idx = [int(rng.choice(by_group[gname])) for gname in gs]
            cs = [camp[j] for j in idx]
            alloc = {
                "equal": [min(B // args.K // STEP * STEP, H)] * args.K,
                "prev-plan": dp_alloc([c["prev"] for c in cs], B),
                "prior-plan": dp_alloc([c["prior"] for c in cs], B),
                "greedy-flat": greedy([c["nf"] for c in cs], B),
                "greedy-hier": greedy([c["nh"] for c in cs], B),
                "oracle": dp_alloc([c["true"] for c in cs], B),
            }
            for pol, ts in alloc.items():
                gain = sum(c["true"][t // STEP] for c, t in zip(cs, ts))
                rows.append(dict(frac=frac, rep=r, policy=pol, gain=float(gain),
                                 groups=list(gs), alloc=[int(t) for t in ts]))
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "rows.jsonl"), "w") as f:
        for row in rows:
            f.write(json.dumps(row) + "\n")
    summarize(rows, args.out)


def summarize(rows, out):
    pols = ["equal", "prev-plan", "prior-plan", "greedy-flat", "greedy-hier", "oracle"]
    by = defaultdict(dict)
    for r in rows:
        by[(r["frac"], r["rep"])][r["policy"]] = r["gain"]
    lines = ["| Budget (share of K x 900 s) | " + " | ".join(pols) + " |", "|---" * (len(pols) + 1) + "|"]
    lines2 = ["| Budget | comparison | mean diff (edges/portfolio) | 95% CI | win rate |", "|---|---|---|---|---|"]
    rng = np.random.default_rng(1)
    for frac in sorted({k[0] for k in by}):
        reps = [v for k, v in by.items() if k[0] == frac]
        regret = {p: np.array([v["oracle"] - v[p] for v in reps]) for p in pols}
        lines.append(f"| {frac:g} | " + " | ".join(f"{regret[p].mean():.1f}" for p in pols) + " |")
        for a, b in [("greedy-hier", "equal"), ("greedy-hier", "prev-plan"), ("greedy-hier", "greedy-flat"),
                     ("greedy-hier", "prior-plan")]:
            d = np.array([v[a] - v[b] for v in reps])
            bs = [rng.choice(d, d.size).mean() for _ in range(2000)]
            lines2.append(f"| {frac:g} | {a} − {b} | {d.mean():+.1f} | [{np.percentile(bs, 2.5):+.1f}, "
                          f"{np.percentile(bs, 97.5):+.1f}] | {np.mean(d > 0):.0%} (ties {np.mean(d == 0):.0%}) |")
    text = ("Regret vs the hindsight DP oracle (edges per portfolio, lower is better)\n\n" + "\n".join(lines)
            + "\n\nPaired differences in gain (positive: first policy better)\n\n" + "\n".join(lines2) + "\n")
    open(os.path.join(out, "summary.md"), "w").write(text)
    print(text)


if __name__ == "__main__":
    main()
