#!/usr/bin/env python3
"""CI-style fuzzing across consecutive libxml2 releases, with the old version's statistics coming
from the previous run of a normal cost-aware Thompson-sampling campaign.

    scripts/chain-step.py <step> --root <dir> --base <version> --versions 2.15.0,2.15.1,... \\
        --prior <a0>:<b0> [--lineages 8] [--secs 900] [--times 0,300,600,900] [--target xml|png|tiff]

Each lineage l is one simulated pipeline. The corpus at step 0 is the union of the base runs of
<base> (runs/xml/base-<base>-{1,2,3}).
  step 0     cost-ts on versions[0] (<root>/s0/L<l>); shared by both arms
  step k>=1  on versions[k], each arm continues its own lineage:
             ts        cost-ts; the corpus carries over (inherited corpus + every earlier step's
                       finds), no statistics
             transfer  the same, plus the lineage's per-input counts from every earlier step,
                       summed (--seed-prior s0/L<l>/seeds.csv s1/transfer-<l>/seeds.csv ...)
             pooled    (--pooled) as transfer, but every entry's old successes are replaced by
                       its old executions times the lineage's pooled old rate (sum s / sum n), so
                       only the executions and the overall rate carry over, not the ranking
                       (<root>/s<k>/pooled-<l>.prior.csv)
Every run, at every step and in both arms, uses the population prior Beta(a0, b0). The trial seed
is 100 * l + k in both arms, so arms are paired by lineage.

Writes <root>/s<k>/tasks.txt (for slurm/pack.sbatch), per-trial <name>.names (sorted, for
run-trial.sh) and <name>.paths (for coverage.py), and <root>/s<k>/coverage-tasks.txt (one
coverage.py call per trial, each with its own inherited corpus; none for step 0).
"""
import argparse
import csv
import os

# Paths per target: base runs, inherited lists, builds, dictionary.
TARGETS = {
    "xml": ("runs/xml/base-{v}", "runs/xml/inherited-{v}", "targets/libxml2/build", "xml.dict"),
    "png": ("runs/base-{v}", "runs/inherited-{v}", "targets/libpng/build", "png.dict"),
    "tiff": ("runs/tiff/base-{v}", "runs/tiff/inherited-{v}", "targets/libtiff/build", "tiff.dict"),
}


def step0_names(l, workers):
    """Step-0 trial names of lineage l: one run, or `workers` parallel instances."""
    return [f"L{l}"] if workers == 1 else [f"L{l}-w{w}" for w in range(1, workers + 1)]


def history(root, arm, l, k, workers=1):
    """Earlier trial folders of a lineage, oldest first (all step-0 instances first)."""
    return [os.path.join(root, "s0", n) for n in step0_names(l, workers)] + [os.path.join(root, f"s{j}", f"{arm}-{l}") for j in range(1, k)]


def write_pooled(files, out):
    """Sum per-input counts over files; replace each s by n times the pooled rate."""
    n = {}
    s_tot = 0.0
    for f in files:
        for row in csv.DictReader(open(f)):
            n[row["name"]] = n.get(row["name"], 0.0) + float(row["n"])
            s_tot += float(row["s"])
    rate = s_tot / max(sum(n.values()), 1.0)
    with open(out, "w") as f:
        f.write("name,n,s\n")
        for name in sorted(n):
            f.write(f"{name},{n[name]:.1f},{n[name] * rate:.6g}\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("step", type=int)
    ap.add_argument("--root", required=True)
    ap.add_argument("--base", required=True, help="version whose base runs give the step-0 corpus")
    ap.add_argument("--versions", required=True, help="comma-separated releases, step 0 first")
    ap.add_argument("--prior", required=True, help="population prior a0:b0, used by every run")
    ap.add_argument("--lineages", type=int, default=8)
    ap.add_argument("--secs", type=int, default=900)
    ap.add_argument("--times", default="0,300,600,900", help="coverage times for coverage-tasks.txt")
    ap.add_argument("--target", choices=TARGETS, default="xml")
    ap.add_argument("--pooled", action="store_true", help="add the pooled-rate control arm")
    ap.add_argument("--workers", type=int, default=1,
                    help="parallel step-0 instances per lineage; their finds are merged and their "
                         "per-input counts summed for later steps (seed 10000 + 100 l + w)")
    ap.add_argument("--arms", default="ts,transfer", help="arms at steps >= 1 (ts, transfer); --pooled adds pooled")
    ap.add_argument("--bin", default="fredbear-next", help="fuzzer binary name in build/<version>/")
    ap.add_argument("--extra", default="", help="flags appended to every fredbear command, e.g. "
                    "'--recover --timeout-ms 1000 --mem-limit-mb 2560' (libtiff)")
    a = ap.parse_args()
    base_fmt, inh_fmt, B, dict_name = TARGETS[a.target]
    versions = a.versions.split(",")
    k, v = a.step, versions[a.step]
    a0, b0 = a.prior.split(":")
    out = os.path.join(a.root, f"s{k}")
    os.makedirs(out, exist_ok=True)
    inherited = inh_fmt.format(v=a.base)
    names0 = set(l.strip() for l in open(inherited + ".names"))
    paths0 = [l.strip() for l in open(inherited + ".paths")]
    tasks, cov = [], []
    arms = [("L", "ts")] if k == 0 else [(x, x) for x in a.arms.split(",")] + ([("pooled", "pooled")] if a.pooled else [])
    jobs = []
    for l in range(1, a.lineages + 1):
        for arm, kind in arms:
            if k == 0:
                for w, n0 in enumerate(step0_names(l, a.workers), 1):
                    jobs.append((l, kind, n0, 100 * l if a.workers == 1 else 10000 + 100 * l + w))
            else:
                jobs.append((l, kind, f"{arm}-{l}", 100 * l + k))
    for l, kind, name, seed in jobs:
            arm = name.rsplit("-", 1)[0]
            hist = [] if k == 0 else history(a.root, arm, l, k, a.workers)
            names, paths = set(names0), list(paths0)
            for d in hist:
                nd = os.path.join(d, "new")
                if not os.path.isdir(nd):
                    raise SystemExit(f"missing {nd}: run step {k - 1} first")
                for f in sorted(os.listdir(nd)):
                    if f not in names:
                        names.add(f)
                        paths.append(os.path.join(nd, f))
            with open(os.path.join(out, name + ".names"), "w") as f:
                f.write("\n".join(sorted(names)) + "\n")
            with open(os.path.join(out, name + ".paths"), "w") as f:
                f.write("\n".join(paths) + "\n")
            corpus = " ".join([f"{base_fmt.format(v=a.base)}-{i}/queue" for i in (1, 2, 3)] + [os.path.join(d, "new") for d in hist])
            cmd = (f"scripts/run-trial.sh {out}/{name} {out}/{name}.names {B}/{v}/{a.bin} "
                   f"--target harness --policy uniform --dict {B}/{v}/{dict_name} --secs {a.secs} "
                   f"--seed {seed} --seed-cost --seed-a0 {a0} --seed-b0 {b0} --corpus {corpus}")
            if kind == "transfer":
                cmd += " --seeds ts-transfer --seed-cap 1e9 --seed-prior " + " ".join(os.path.join(d, "seeds.csv") for d in hist)
            elif kind == "pooled":
                pf = os.path.join(out, f"pooled-{l}.prior.csv")
                write_pooled([os.path.join(d, "seeds.csv") for d in hist], pf)
                cmd += " --seeds ts-transfer --seed-cap 1e9 --seed-prior " + pf
            else:
                cmd += " --seeds ts"
            if a.extra:
                cmd += " " + a.extra
            tasks.append(cmd)
            if k > 0:
                cov.append(f"python3 scripts/coverage.py --jobs 1 --replay {B}/{v}-cov/replay "
                           f"--inherited {out}/{name}.paths --times {a.times} "
                           f"--out {out}/{name}.cov.csv {out}/{name}/")
    open(os.path.join(out, "tasks.txt"), "w").write("\n".join(tasks) + "\n")
    if cov:
        open(os.path.join(out, "coverage-tasks.txt"), "w").write("\n".join(cov) + "\n")
    print(f"{a.root} step {k} ({v}): {len(tasks)} trials")


if __name__ == "__main__":
    main()
