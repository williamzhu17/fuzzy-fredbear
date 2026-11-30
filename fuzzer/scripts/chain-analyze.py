#!/usr/bin/env python3
"""Paired analysis of chain-step.py runs (C1, P1, P2).

    scripts/chain-analyze.py <root> <step> [--time 900] [--holm <root>:<step> ...]

Reads <root>/s<step>/<arm>-<l>.cov.csv (coverage.py output; one per trial) and reports, per
outcome (LLVM branches and lines covered, and inputs gained), each arm's mean gain
at --time and the comparisons transfer vs ts and transfer vs pooled (when present):
two-sided Mann-Whitney p and A12 (unpaired, as in analyze.py), and an exact two-sided Wilcoxon
signed-rank p on the per-lineage differences (arms share the lineage's step-0 run and trial seed).

With --holm, the transfer-vs-ts branches comparison of every listed root:step (plus this one) is
Holm-corrected together, as the pre-registered primary analysis does.
"""
import argparse
import csv
import itertools
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from analyze import a12, holm, mann_whitney  # noqa: E402

OUTCOMES = [("branches", "branches_covered"), ("lines", "lines_covered"), ("inputs", "new_inputs")]


def gains(root, step, t):
    """{arm: {lineage: {outcome: gain at t}}}."""
    d = os.path.join(root, f"s{step}")
    out = {}
    for f in sorted(os.listdir(d)):
        if not f.endswith(".cov.csv"):
            continue
        arm, l = f[: -len(".cov.csv")].rsplit("-", 1)
        rows = {int(r["t"]): r for r in csv.DictReader(open(os.path.join(d, f)))}
        if t not in rows or 0 not in rows:
            continue
        g = {}
        for name, col in OUTCOMES:
            g[name] = float(rows[t][col]) - (0.0 if col == "new_inputs" else float(rows[0][col]))
        out.setdefault(arm, {})[int(l)] = g
    return out


def wilcoxon(diffs):
    """Exact two-sided Wilcoxon signed-rank p (zeros dropped, ties get average ranks)."""
    d = [x for x in diffs if x != 0]
    n = len(d)
    if n == 0:
        return 1.0
    order = sorted(range(n), key=lambda i: abs(d[i]))
    ranks = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j + 1 < n and abs(d[order[j + 1]]) == abs(d[order[i]]):
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    w = sum(r for r, x in zip(ranks, d) if x > 0)
    mean = sum(ranks) / 2
    dev = abs(w - mean)
    hits = sum(1 for signs in itertools.product((0, 1), repeat=n)
               if abs(sum(r for r, s in zip(ranks, signs) if s) - mean) >= dev - 1e-9)
    return hits / 2 ** n


def compare(g, x, y, outcome):
    ls = sorted(set(g[x]) & set(g[y]))
    a = [g[x][l][outcome] for l in ls]
    b = [g[y][l][outcome] for l in ls]
    return dict(n=len(ls), mx=sum(a) / len(a), my=sum(b) / len(b), a12=a12(a, b),
                p_mw=mann_whitney(a, b), p_w=wilcoxon([u - v for u, v in zip(a, b)]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("step", type=int)
    ap.add_argument("--time", type=int, default=900)
    ap.add_argument("--holm", nargs="*", default=[], help="other root:step sets for the primary Holm")
    a = ap.parse_args()
    g = gains(a.root, a.step, a.time)
    print(f"# {a.root} step {a.step}, gains at {a.time} s")
    for name, _ in OUTCOMES:
        print(f"\n## {name}")
        for arm in sorted(g):
            v = [x[name] for x in g[arm].values()]
            print(f"  {arm:10s} n={len(v):2d}  mean {sum(v) / len(v):8.1f}  min {min(v):6.0f}  max {max(v):6.0f}")
        for x, y in (("transfer", "ts"), ("transfer", "pooled"), ("pooled", "ts")):
            if x in g and y in g:
                c = compare(g, x, y, name)
                print(f"  {x} vs {y}: {c['mx']:.1f} vs {c['my']:.1f} (x{c['mx'] / max(c['my'], 1e-9):.2f})  "
                      f"A12 {c['a12']:.2f}  MW p {c['p_mw']:.4f}  Wilcoxon p {c['p_w']:.4f}  (n={c['n']})")
    if a.holm:
        sets = [(a.root, a.step)] + [(s.rsplit(":", 1)[0], int(s.rsplit(":", 1)[1])) for s in a.holm]
        cs = [compare(gains(r, k, a.time), "transfer", "ts", "branches") for r, k in sets]
        print("\n## primary: transfer vs ts, branches, Holm across sets")
        for (r, k), c, hm, hw in zip(sets, cs, holm([c["p_mw"] for c in cs]), holm([c["p_w"] for c in cs])):
            print(f"  {r} s{k}: {c['mx']:.1f} vs {c['my']:.1f}  A12 {c['a12']:.2f}  "
                  f"MW Holm p {hm:.4f}  Wilcoxon Holm p {hw:.4f}")


if __name__ == "__main__":
    main()
