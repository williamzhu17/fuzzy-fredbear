#!/usr/bin/env python3
"""Exact coverage curves of AFL++ campaigns, rebuilt from their timestamped queues.

AFL++'s plot_data skips the first 60 s (and is every 5 s after), so instead every queue entry is
replayed once with afl-showmap and the curve is the union of edges over entries in discovery-time
order (queue file names carry `time:<ms>`). Entries loaded from -i count as time 0, so the t=0 value is
the starting corpus's coverage and gain(t) = edges(t) - edges(0), as for fredbear's coverage.csv.

Seeds loaded from -i are renamed `id:...,time:0,...,orig:<name>`. But -i files already named `id:NNNNNN,...`
(an inherited queue) keep their names, including their old `time:` stamps, so for an inherited run
(`<rep>/inh-<v>/` next to `<rep>/inherited-in/`) every queue entry whose name is in inherited-in/ is time 0.

    afl/curves.py <campaign dir> ...      writes <dir>/coverage.csv  (t_s,edges,entries)

A campaign dir is AFL++'s output (it has cmdline and queue/). Edges are distinct map indices hit
(hit counts ignored), so they match fredbear's "edges".
"""
import os, re, subprocess, sys, tempfile

AFL = os.environ.get("AFL", os.path.expanduser("~/cs238/tools/AFLplusplus"))


def curve(d):
    binary = open(os.path.join(d, "cmdline")).read().split("\n")[0]   # the target's argv, one per line
    q = os.path.join(d, "queue")
    entries = sorted(f for f in os.listdir(q) if f.startswith("id:"))
    inh = os.path.join(os.path.dirname(os.path.normpath(d)), "inherited-in")
    start = set(os.listdir(inh)) if os.path.basename(os.path.normpath(d)).startswith("inh-") else set()
    times = {f: 0 if f in start else int(re.search(r"time:(\d+)", f).group(1)) for f in entries}
    with tempfile.TemporaryDirectory() as out:
        subprocess.run([os.path.join(AFL, "afl-showmap"), "-q", "-i", q, "-o", out, "-t", "5000", "-m", "4096",
                        "--", binary], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        seen, rows, n = set(), [], 0
        for f in sorted(entries, key=lambda f: (times[f], f)):
            p = os.path.join(out, f)
            if os.path.exists(p):
                seen.update(line.split(":", 1)[0] for line in open(p) if line.strip())
            n += 1
            rows.append((times[f] / 1000.0, len(seen), n))
    # one row per distinct time (last value at that time)
    dedup = {}
    for t, e, k in rows:
        dedup[t] = (e, k)
    with open(os.path.join(d, "coverage.csv"), "w") as f:
        f.write("t_s,edges,entries\n")
        for t in sorted(dedup):
            f.write(f"{t:.3f},{dedup[t][0]},{dedup[t][1]}\n")
    return len(seen)


if __name__ == "__main__":
    for d in sys.argv[1:]:
        print(d, curve(d), "edges", flush=True)
