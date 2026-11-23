#!/usr/bin/env python3
"""Build the seed-prior files and corpus lists used by the seed-scheduling experiments.

    scripts/seed-priors.py [--out runs/seeds]

Inputs (from M1 and the labelling job, docs/RESULTS-SEEDS.md):
  runs/seeds/m1/{small,big}/old-*/seeds.csv   old-version round-robin runs
  runs/seeds/m1/{small,big}/old-*/new/        their new inputs (the old campaign's finds)
  runs/seeds/reach-small.csv                  name,group (scripts/changed-reach.py)
  runs/xml/inherited-<old>.{names,paths}      the inherited corpus (scripts/inherited.sh)

Outputs (small = 2.14.5 -> 2.14.6, big = 2.14.6 -> 2.15.0):
  e1/prior-<t>.csv            pooled old counts of the inherited entries (name,n,s,group); group =
                              reaches changed code (small only; big is all 0). Used by E1, E2.
  e1/prior-<t>-shuffled.csv   the same with (n, s) shuffled among executed entries (E2)
  absorbed/inherited-<t>.{names,paths}
                              inherited corpus + the old campaign's finds (E3-E6)
  absorbed/prior-<t>.csv      pooled old counts of every entry, finds included, one group
  absorbed/prior-<t>-shuffled.csv, absorbed/prior-<t>-pooled.csv
                              shuffled counts (E5, E6); every entry at the pooled old rate (E4)
The transitions are processed in a fixed order with fixed shuffle seeds, so the files used in
the experiments are reproduced exactly.
"""
import argparse
import csv
import glob
import os
import random
from collections import defaultdict

TRANSITIONS = (("small", "2.14.5"), ("big", "2.14.6"))


def old_counts(t, initial_only):
    n, s = defaultdict(float), defaultdict(float)
    for p in glob.glob(f"runs/seeds/m1/{t}/old-*/seeds.csv"):
        for r in csv.DictReader(open(p)):
            if initial_only and r["initial"] != "1":
                continue
            n[r["name"]] += float(r["n"])
            s[r["name"]] += float(r["s"])
    return n, s


def write_prior(path, rows, unix=False):
    # Line ends match the files used in the experiments: csv's default \r\n for the E1 files; for
    # the absorbed ones (post-processed with awk at the time) a \r\n header and \n rows.
    # read_seed_prior accepts either.
    with open(path, "w", newline="") as f:
        f.write("name,n,s,group\r\n")
        csv.writer(f, lineterminator="\n" if unix else "\r\n").writerows(rows)


def shuffled(path_in, path_out, rng):
    rows = list(csv.DictReader(open(path_in)))
    ex = [r for r in rows if float(r["n"]) > 0]
    ns = [(r["n"], r["s"]) for r in ex]
    rng.shuffle(ns)
    for r, (n, s) in zip(ex, ns):
        r["n"], r["s"] = n, s
    with open(path_out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["name", "n", "s", "group"])
        w.writeheader()
        w.writerows(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="runs/seeds")
    a = ap.parse_args()
    e1, ab = os.path.join(a.out, "e1"), os.path.join(a.out, "absorbed")
    os.makedirs(e1, exist_ok=True)
    os.makedirs(ab, exist_ok=True)
    groups = {r["name"]: r["group"] for r in csv.DictReader(open("runs/seeds/reach-small.csv"))}

    # E1/E2: inherited entries only.
    for t, _ in TRANSITIONS:
        g = groups if t == "small" else {}
        n, s = old_counts(t, initial_only=True)
        write_prior(os.path.join(e1, f"prior-{t}.csv"), [[k, n[k], s[k], g.get(k, "0")] for k in sorted(n)])
    rng = random.Random(7)
    for t, _ in TRANSITIONS:
        shuffled(os.path.join(e1, f"prior-{t}.csv"), os.path.join(e1, f"prior-{t}-shuffled.csv"), rng)

    # E3-E6: inherited corpus plus the old campaign's finds; one trust group.
    for t, cv in TRANSITIONS:
        names = set(l.strip() for l in open(f"runs/xml/inherited-{cv}.names"))
        paths = [l.strip() for l in open(f"runs/xml/inherited-{cv}.paths")]
        extra = {}
        for d in sorted(glob.glob(f"runs/seeds/m1/{t}/old-*/new")):
            for f in os.listdir(d):
                if f not in names and f not in extra:
                    extra[f] = os.path.join(d, f)
        with open(os.path.join(ab, f"inherited-{t}.names"), "w") as f:
            f.write("\n".join(sorted(names | set(extra))) + "\n")
        with open(os.path.join(ab, f"inherited-{t}.paths"), "w") as f:
            f.write("\n".join(paths + [extra[k] for k in sorted(extra)]) + "\n")
        n, s = old_counts(t, initial_only=False)
        write_prior(os.path.join(ab, f"prior-{t}.csv"), [[k, n[k], s[k], 0] for k in sorted(n)], unix=True)
        rate = sum(s.values()) / sum(n.values())
        write_prior(os.path.join(ab, f"prior-{t}-pooled.csv"),
                    [[k, n[k], f"{n[k] * rate:.6g}", 0] for k in sorted(n)], unix=True)
        print(f"{t}: {len(names)} inherited + {len(extra)} old finds; pooled old rate {rate:.3g}")
    rng = random.Random(11)
    for t, _ in TRANSITIONS:
        shuffled(os.path.join(ab, f"prior-{t}.csv"), os.path.join(ab, f"prior-{t}-shuffled.csv"), rng)


if __name__ == "__main__":
    main()
