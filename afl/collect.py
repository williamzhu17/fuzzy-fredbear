#!/usr/bin/env python3
"""Summaries of the collected tree (docs/PLAN-AFL.md, "Data layout"), written next to the data:

    afl/collect.py [data/afl]      -> data/afl/<lib>/nodes.csv and data/afl/<lib>/curves.npz

nodes.csv has one row per finished node. curves.npz holds every node's curve on a 1-second grid,
edges[i, s] = edges covered after s seconds of fuzzing (s = 0..SECS; s = 0 is the starting corpus), plus the
node ids (lineage, node) and versions in the same row order as nodes.csv.
"""
import csv, glob, json, os, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tree  # noqa: E402

MARKS = (5, 10, 15, 20, 30)   # minutes, for the edges_<m> columns


def curve(path, secs):
    ts, es = [], []
    with open(path) as f:
        for r in csv.DictReader(f):
            ts.append(float(r["t_s"]))
            es.append(int(r["edges"]))
    grid = np.searchsorted(np.array(ts), np.arange(secs + 1), side="right") - 1
    return np.array(es)[np.maximum(grid, 0)], es[-1]


def main(root):
    for lib in tree.CHAINS:
        rows, curves = [], []
        for lin in tree.LINEAGES:
            for n in tree.nodes():
                d = tree.node_dir(lib, lin, n) if root == tree.DATA else os.path.join(root, lib, f"L{lin}", n)
                m = os.path.join(d, "meta.json")
                if not os.path.exists(m):
                    continue
                j = json.load(open(m))
                secs = int(j.get("secs", tree.SECS))
                c, last = curve(os.path.join(d, "coverage.csv"), tree.SECS)
                curves.append(c)
                rows.append({
                    "lib": lib, "lineage": lin, "node": n, "depth": tree.depth(n), "version": j["version"],
                    "parent": tree.parent(n) or "", "cut": tree.cut(n) or "",
                    "start_edges": int(c[0]),
                    **{f"edges_{k}": int(c[min(k * 60, secs)]) for k in MARKS},
                    "final_edges": last,
                    "corpus_in": j.get("corpus_in", ""), "corpus_out": j.get("queue_entries", ""),
                    "execs_per_sec": j.get("execs_per_sec", ""), "stability": j.get("stability", ""),
                    "seeds_skipped": j.get("seeds_skipped", ""), "host": j.get("host", ""),
                    "status": j.get("status", ""),
                })
        if not rows:
            continue
        out = os.path.join(root, lib)
        with open(os.path.join(out, "nodes.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        np.savez_compressed(os.path.join(out, "curves.npz"), edges=np.array(curves, dtype=np.int32),
                            lineage=np.array([r["lineage"] for r in rows]),
                            node=np.array([r["node"] for r in rows]),
                            version=np.array([r["version"] for r in rows]))
        print(f"{lib}: {len(rows)} nodes -> {out}/nodes.csv, curves.npz")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else tree.DATA)
