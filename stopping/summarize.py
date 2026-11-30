"""Tables from evaluate.py output: regret vs the hindsight oracle, CPU used and coverage kept.

Usage: python summarize.py results [--by group|family]
"""
import json, sys, re
from collections import defaultdict
import numpy as np

ORDER = ["oracle", "full", "fixed-tuned", "plateau-tuned", "rate-tuned", "prior-plan",
         "bayes-flat-myopic", "bayes-flat-lookahead", "bayes-flat-voi",
         "bayes-xv-myopic", "bayes-xv-lookahead", "bayes-xv-voi"]


def group(fam):
    fam = re.sub(r"/(ours|flat|k1000)$", "", fam)
    return fam


def load(d):
    return [json.loads(l) for l in open(f"{d}/rows.jsonl")]


def table(rows, key):
    """Mean regret per episode (edges), CPU used (% of H), edges kept (% of G(H)), per value."""
    cell = defaultdict(lambda: defaultdict(list))
    orc = {}
    for r in rows:
        if r["policy"] == "oracle":
            orc[(r["run"], r["value"])] = r["reward"]
    for r in rows:
        k = (key(r), r["value"])
        cell[k][r["policy"]].append((orc[(r["run"], r["value"])] - r["reward"], r["tau"] / r["H"],
                                     r["gain"], r["gainH"]))
    return cell


def fmt(cell, groups, values, pols):
    out = []
    for gname in groups:
        n = len(cell[(gname, values[0])]["oracle"])
        out.append(f"\n**{gname}** (n = {n} runs). Mean regret vs hindsight oracle, in edges per run "
                   f"(lower is better); in brackets CPU used % / edges kept %.\n")
        out.append("| Policy | " + " | ".join(f"1 edge = {v}s" for v in values) + " |")
        out.append("|---" * (len(values) + 1) + "|")
        for p in pols:
            if p not in cell[(gname, values[0])]:
                continue
            cs = []
            for v in values:
                a = np.array(cell[(gname, v)][p])
                reg = a[:, 0].mean()
                cpu = 100 * a[:, 1].mean()
                kept = 100 * a[:, 2].sum() / max(a[:, 3].sum(), 1)
                cs.append(f"{reg:.1f} ({cpu:.0f}/{kept:.0f})")
            out.append(f"| {p} | " + " | ".join(cs) + " |")
    return "\n".join(out)


if __name__ == "__main__":
    d = sys.argv[1]
    by = sys.argv[2] if len(sys.argv) > 2 else "group"
    rows = load(d)
    key = (lambda r: group(r["family"])) if by == "group" else (lambda r: r["family"])
    if by == "all":
        key = lambda r: "all test runs"
    cell = table(rows, key)
    values = sorted({r["value"] for r in rows})
    groups = sorted({k[0] for k in cell})
    print(fmt(cell, groups, values, ORDER))


def paired(rows, a, b, key, reps=2000, seed=0):
    """Mean of regret(a) - regret(b) per run with a 95% bootstrap CI, per (group, value). <0: a better."""
    rng = np.random.default_rng(seed)
    rew = defaultdict(dict)
    for r in rows:
        rew[(r["run"], r["value"])][r["policy"]] = r["reward"]
    gk = {r["run"]: key(r) for r in rows}
    cells = defaultdict(list)
    for (run, v), d in rew.items():
        if a in d and b in d:
            cells[(gk[run], v)].append(d[b] - d[a])   # regret(a) - regret(b) = reward(b) - reward(a)
    out = {}
    for k, x in cells.items():
        x = np.array(x)
        bs = rng.choice(x, size=(reps, x.size)).mean(axis=1)
        out[k] = (x.mean(), np.percentile(bs, 2.5), np.percentile(bs, 97.5))
    return out


def paired_table(rows, comps, key):
    values = sorted({r["value"] for r in rows})
    lines = []
    for a, b in comps:
        res = paired(rows, a, b, key)
        groups = sorted({k[0] for k in res})
        lines.append(f"\n**{a} minus {b}**: mean regret difference per run, edges, 95% bootstrap CI "
                     f"(negative: {a} better; * CI excludes 0)\n")
        lines.append("| Group | " + " | ".join(f"{v}s" for v in values) + " |")
        lines.append("|---" * (len(values) + 1) + "|")
        for gname in groups:
            cs = []
            for v in values:
                m, lo, hi = res[(gname, v)]
                star = "*" if (hi < 0 or lo > 0) else ""
                cs.append(f"{m:+.1f} [{lo:+.1f}, {hi:+.1f}]{star}")
            lines.append(f"| {gname} | " + " | ".join(cs) + " |")
    return "\n".join(lines)


def robustness(rows, pols, key):
    """Per (group, value) cell: each policy's mean regret minus the best non-oracle policy's.
    Returns {policy: (mean excess, worst excess, worst cell, cells where it is within 1 edge of best)}."""
    cell = table(rows, key)
    out = {}
    exc = defaultdict(list)
    for k, d in cell.items():
        regs = {p: np.mean([x[0] for x in d[p]]) for p in pols if p in d}
        best = min(regs.values())
        for p, r in regs.items():
            exc[p].append((r - best, k))
    for p, xs in exc.items():
        e = [x for x, _ in xs]
        w = max(xs)
        out[p] = (np.mean(e), w[0], w[1], sum(1 for x in e if x <= 1.0), len(e))
    return out
