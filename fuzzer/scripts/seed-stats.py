#!/usr/bin/env python3
"""Is per-input productivity a stable property, and does it carry across versions?

    scripts/seed-stats.py runs/seeds/m1/small [--groups runs/seeds/reach-small.csv]

Reads <root>/old-*/seeds.csv and <root>/new-*/seeds.csv (round-robin trials from the same
inherited corpus on the old and the new version). For each inherited, enabled input it pools
executions as a parent (n) and successes (s) per version, then reports:
  concentration  share of successes from the top 1% / 10% of inputs, and overdispersion against
                 equal rates (variance / mean of per-input successes, scaled by exposure)
  reliability    Spearman correlation of per-input rates between two halves of the trials of the
                 same version (the ceiling for any transfer)
  transfer       Spearman correlation of per-input rates, old version vs new version
  predictive     successes on the new version captured by the top-k inputs ranked by old rate,
                 against the top-k ranked by the new version's other half, and against random
With --groups (name,group): the same correlations within each group.
"""
import argparse
import csv
import glob
import os
import random
from collections import defaultdict


def load(paths):
    n, s = defaultdict(float), defaultdict(float)
    for p in paths:
        for r in csv.DictReader(open(p)):
            if r["initial"] == "1" and r["enabled"] == "1":
                n[r["name"]] += float(r["n"])
                s[r["name"]] += float(r["s"])
    return n, s


def rank(v):
    order = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(v):
        j = i
        while j + 1 < len(v) and v[order[j + 1]] == v[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a, b):
    if len(a) < 3:
        return float("nan")
    ra, rb = rank(a), rank(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else float("nan")


def rate(s, n, prior_s=0.5, prior_n=5000.0):
    """Shrunk per-execution rate, so inputs with few executions do not tie at 0 or jump to 1."""
    return (s + prior_s) / (n + prior_n)


def capture(score, s_target, names, k):
    top = sorted(names, key=lambda x: -score[x])[:k]
    tot = sum(s_target[x] for x in names)
    return sum(s_target[x] for x in top) / tot if tot else float("nan")


def report(label, names, old, new, half_a, half_b):
    (no, so), (nn, sn), (na, sa), (nb, sb) = old, new, half_a, half_b
    names = [x for x in names if no.get(x, 0) > 0 and nn.get(x, 0) > 0]
    if not names:
        print(f"{label}: no inputs")
        return
    tot_s = sum(sn[x] for x in names)
    srt = sorted((sn[x] for x in names), reverse=True)
    k1, k10 = max(1, len(names) // 100), max(1, len(names) // 10)
    exp_rate = tot_s / sum(nn[x] for x in names)
    # Pearson chi-square dispersion against equal per-execution rates.
    disp = sum((sn[x] - exp_rate * nn[x]) ** 2 / (exp_rate * nn[x]) for x in names if nn[x] > 0) / max(len(names) - 1, 1)
    r_old = [rate(so[x], no[x]) for x in names]
    r_new = [rate(sn[x], nn[x]) for x in names]
    rel = spearman([rate(sa.get(x, 0), na.get(x, 0)) for x in names], [rate(sb.get(x, 0), nb.get(x, 0)) for x in names])
    tr = spearman(r_old, r_new)
    old_score = {x: rate(so[x], no[x]) for x in names}
    half_score = {x: rate(sa.get(x, 0), na.get(x, 0)) for x in names}
    rnd = {x: random.random() for x in names}
    print(f"\n{label}: {len(names)} inputs, {tot_s:.0f} new-version successes, "
          f"{sum(so[x] for x in names):.0f} old-version successes")
    print(f"  concentration (new): top 1% of inputs -> {srt and sum(srt[:k1]) / tot_s:.2f} of successes, "
          f"top 10% -> {sum(srt[:k10]) / tot_s:.2f}; inputs with >= 1 success: "
          f"{sum(1 for x in names if sn[x] > 0)}; dispersion vs equal rates: {disp:.1f} (1 = none)")
    print(f"  reliability (new, half vs half) Spearman = {rel:.3f}")
    print(f"  transfer (old vs new)           Spearman = {tr:.3f}")
    for k in (k1, k10):
        print(f"  top {k:4d} inputs capture of new-version successes in half B: "
              f"by old rate {capture(old_score, sb, names, k):.2f}, by new half A {capture(half_score, sb, names, k):.2f}, "
              f"random {capture(rnd, sb, names, k):.2f}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("--groups")
    a = ap.parse_args()
    random.seed(0)
    olds = sorted(glob.glob(os.path.join(a.root, "old-*/seeds.csv")))
    news = sorted(glob.glob(os.path.join(a.root, "new-*/seeds.csv")))
    old, new = load(olds), load(news)
    half = len(news) // 2
    ha, hb = load(news[:half]), load(news[half:])
    names = sorted(set(old[0]) & set(new[0]))
    print(f"{len(olds)} old-version trials, {len(news)} new-version trials; "
          f"{len(set(old[0]))} / {len(set(new[0]))} enabled inherited inputs, {len(names)} in both")
    report("all inputs", names, old, new, ha, hb)
    if a.groups:
        g = {r["name"]: r["group"] for r in csv.DictReader(open(a.groups))}
        for grp in sorted(set(g.values())):
            report(f"group {grp}", [x for x in names if g.get(x) == grp], old, new, ha, hb)


if __name__ == "__main__":
    main()
