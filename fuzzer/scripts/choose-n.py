#!/usr/bin/env python3
"""Choose the prior weight N for one target from its pooled base runs (docs/REPORT-PLAN.md).

    scripts/choose-n.py runs/libxml2/base-2.14.5-{1,2,3}/batches.jsonl

Pools the batches of all given logs up to --cutoff seconds (fredbear's --base-cutoff, default
3600), as fredbear itself does, and computes each family's rate p = (s + 1) / (n + 2), the
formula in PriorSet::build. N is the smallest power of ten with N * median(p) >= 1.

Prints a table of every family's p, its weight w = min(n, N), pseudo-successes w * p, and whether
n < N capped it, followed by the prior's total weight. The last line is "N=<value>", for scripts.
"""
import argparse
import json
import math
import statistics

FAMILIES = ["bitflip", "arith", "interesting", "random_bytes", "delete", "insert", "copy_swap",
            "splice", "dictionary"]


def pooled_counts(paths, cutoff):
    k = len(FAMILIES)
    s, n = [0.0] * k, [0.0] * k
    for path in paths:
        with open(path) as f:
            for line in f:
                b = json.loads(line)
                if b["t"] > cutoff:
                    break
                for i in range(k):
                    s[i] += b["s"][i]
                    n[i] += b["n"][i]
    return s, n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("logs", nargs="+", help="batches.jsonl of each base run")
    ap.add_argument("--cutoff", type=float, default=3600.0)
    a = ap.parse_args()

    s, n = pooled_counts(a.logs, a.cutoff)
    if min(n) == 0:
        raise SystemExit(f"a family was never executed: n = {n}")
    p = [(si + 1) / (ni + 2) for si, ni in zip(s, n)]
    med = statistics.median(p)
    big_n = 10 ** math.ceil(math.log10(1 / med) - 1e-9)

    print(f"{len(a.logs)} base runs, batches up to {a.cutoff:.0f} s, {sum(n):.3g} executions")
    print(f"{'family':<13} {'n':>10} {'s':>8} {'p':>10} {'w*p':>7}  capped")
    for f, si, ni, pi in zip(FAMILIES, s, n, p):
        w = min(ni, big_n)
        print(f"{f:<13} {ni:>10.0f} {si:>8.0f} {pi:>10.3g} {w * pi:>7.2f}  {'yes' if ni < big_n else ''}")
    total = sum(min(ni, big_n) * pi for ni, pi in zip(n, p))
    print(f"median p = {med:.3g}; N * median p = {big_n * med:.2f}; total pseudo-successes = {total:.1f}")
    print(f"N={big_n}")


if __name__ == "__main__":
    main()
