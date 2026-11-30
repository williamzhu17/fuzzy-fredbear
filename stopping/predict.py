"""Go/no-go diagnostic: how well does each information source predict the rest of a run?

At time t into a test run, predict the remaining gain G(H) - G(t) with:
  - linear: the run's own rate over the last min(t, 120) s, extrapolated to H (no model, no history);
  - bayes-flat: the discovery-curve posterior under a flat prior (in-run data only);
  - prior-only: the cross-version prior's expected remaining gain, ignoring in-run data;
  - bayes-xv: the posterior under the cross-version prior (history + in-run data).
Same protocol as evaluate.py: the prior and phi come from the family's previous release.

Usage: python predict.py [--out results/predict]
"""
import argparse, os, re, sys, json
from collections import defaultdict
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data import load
import model as M
from evaluate import Path, dgrid, transitions, group_of
from summarize import group

TIMES = [30, 60, 120, 300, 600]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/predict")
    ap.add_argument("--hier", action="store_true")
    args = ap.parse_args()
    meta, curves = load()
    keep = [i for i, m in enumerate(meta) if m["H"] in (900, 3600) and len(curves[i]) == m["H"] + 1]
    fams = defaultdict(lambda: defaultdict(list))
    for i in keep:
        fams[meta[i]["family"]][meta[i]["step"]].append(i)
    trans = transitions(meta, curves, keep)
    err = defaultdict(lambda: defaultdict(list))   # (group, t) -> method -> (abs err, abs log ratio)
    for fam in sorted(fams):
        steps = sorted(fams[fam])
        for k in steps[1:]:
            prev = [curves[i] for i in fams[fam][max(s for s in steps if s < k)]]
            phi = M.overdispersion(prev)
            for i in fams[fam][k]:
                H = meta[i]["H"]
                prev_H = [g for g in prev if len(g) - 1 >= H] or prev
                hier = None
                if args.hier:
                    lr = [r for gname, r in trans if gname != group_of(fam)]
                    hier = (float(np.mean(lr)), float(np.std(lr, ddof=1)))
                xv = M.cross_version_prior(prev_H, H, phi, hier=hier)
                g = curves[i]
                pf, px = Path(M.Prior.flat(H), phi, g, H), Path(xv, phi, g, H)
                prior_w = np.exp(xv.logw) * (xv.k * xv.theta / M.F[:, H])
                for t in TIMES:
                    if t >= H:
                        continue
                    j = list(pf.d).index(t)
                    truth = g[H] - g[t]
                    w = min(t, 120)
                    preds = {
                        "linear": (g[t] - g[t - w]) / w * (H - t),
                        "bayes-flat": float((pf.w[:, j] * pf.ER[:, j]) @ (M.F[:, H] - M.F[:, t])),
                        "prior-only": float(prior_w @ (M.F[:, H] - M.F[:, t])),
                        "bayes-xv": float((px.w[:, j] * px.ER[:, j]) @ (M.F[:, H] - M.F[:, t])),
                    }
                    for name, p in preds.items():
                        for gk in (group(fam), "ALL"):
                            err[(gk, t)][name].append((abs(p - truth), abs(np.log((p + 1) / (truth + 1)))))
    lines = ["| Group | t (s) | n | " + " | ".join(["linear", "bayes-flat", "prior-only", "bayes-xv"]) + " |",
             "|---|---|---|---|---|---|---|"]
    for (gk, t) in sorted(err, key=lambda x: (x[0] == "ALL", x[0], x[1])):
        e = err[(gk, t)]
        n = len(e["linear"])
        cells = [f"{np.mean([a for a, _ in e[m]]):.1f} / {np.median([b for _, b in e[m]]):.2f}"
                 for m in ["linear", "bayes-flat", "prior-only", "bayes-xv"]]
        lines.append(f"| {gk} | {t} | {n} | " + " | ".join(cells) + " |")
    os.makedirs(args.out, exist_ok=True)
    open(os.path.join(args.out, "table.md"), "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
