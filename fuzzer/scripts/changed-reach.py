#!/usr/bin/env python3
"""Label inputs by whether they execute code that changed between two libxml2 versions.

    scripts/changed-reach.py --old 2.14.5 --new 2.14.6 --inputs <file of input paths> --out reach.csv

Changed lines are the new-version lines that `git diff -U0 v<old> v<new>` adds or modifies in
library .c files (fuzz/ excluded); a pure deletion marks the new-version line it sits at. Each
input is replayed alone on build/<new>-cov/replay, and llvm-cov's lcov export (restricted to the
changed files) says which lines ran. Output: name, group (1 if any changed line ran), the number
of changed lines it ran, and the changed files it touched.
"""
import argparse
import csv
import os
import re
import subprocess
import tempfile
from collections import defaultdict
from multiprocessing import Pool

HERE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(HERE, "..", "targets", "libxml2")


def changed_lines(old, new):
    out = subprocess.run(["git", "-C", os.path.join(XML, "repo"), "diff", "-U0", f"v{old}", f"v{new}", "--", "*.c"],
                         capture_output=True, text=True, check=True).stdout
    lines, cur = defaultdict(set), None
    for l in out.splitlines():
        if l.startswith("+++ "):
            path = l[4:]
            cur = None if path == "/dev/null" else path[2:]
            if cur and (cur.startswith("fuzz/") or "test" in os.path.basename(cur)):
                cur = None
        elif l.startswith("@@") and cur:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", l)
            start, count = int(m.group(1)), int(m.group(2) or 1)
            if count == 0:
                lines[cur].add(max(start, 1))
            else:
                lines[cur].update(range(start, start + count))
    return lines


def job(args):
    path, replay, profdata, srcs, changed = args
    with tempfile.TemporaryDirectory() as tmp:
        raw, prof = os.path.join(tmp, "a.profraw"), os.path.join(tmp, "a.profdata")
        env = dict(os.environ, LLVM_PROFILE_FILE=raw)
        subprocess.run([replay], input=path + "\n", text=True, env=env, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
        if not os.path.exists(raw):
            return os.path.basename(path), 0, 0, ""
        subprocess.run([profdata, "merge", "-sparse", raw, "-o", prof], check=True)
        lcov = subprocess.run(["llvm-cov-18", "export", "-format=lcov", f"-instr-profile={prof}", replay] + srcs,
                              capture_output=True, text=True, check=True).stdout
    hit, files, cur = 0, set(), None
    for l in lcov.splitlines():
        if l.startswith("SF:"):
            cur = next((rel for rel in changed if l[3:].endswith("/" + rel)), None)
        elif l.startswith("DA:") and cur:
            ln, cnt = l[3:].split(",")[:2]
            if int(cnt) > 0 and int(ln) in changed[cur]:
                hit += 1
                files.add(cur)
    return os.path.basename(path), int(hit > 0), hit, "|".join(sorted(files))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=int(os.environ.get("SLURM_CPUS_PER_TASK", 4)))
    a = ap.parse_args()
    changed = changed_lines(a.old, a.new)
    src_root = os.path.join(XML, "build", f"{a.new}-cov", "src")
    srcs = [os.path.join(src_root, f) for f in changed if os.path.exists(os.path.join(src_root, f))]
    print(f"{sum(len(v) for v in changed.values())} changed lines in {len(changed)} files")
    replay = os.path.join(XML, "build", f"{a.new}-cov", "replay")
    paths = [l.strip() for l in open(a.inputs) if l.strip()]
    with Pool(a.jobs) as p:
        rows = p.map(job, [(x, replay, "llvm-profdata-18", srcs, changed) for x in paths], chunksize=16)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "group", "changed_lines_hit", "files"])
        w.writerows(rows)
    g1 = sum(r[1] for r in rows)
    print(f"{len(rows)} inputs; {g1} reach changed code ({g1 / max(len(rows), 1):.0%})")


if __name__ == "__main__":
    main()
