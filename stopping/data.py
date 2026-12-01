"""Load coverage curves from fuzzer/runs into release-sequence episodes.

NOTE (AFL++ phase): this loader reads the earlier fredbear campaigns (fuzzer/runs/, not in this
branch; history at badc096). An AFL++ loader for afl/curves.py's coverage.csv files replaces it
after the pilot (docs/PLAN-AFL.md).

Each run's coverage.csv has about one row per second: t, execs, corpus, edges. The t=0 row is the
inherited corpus, so the reward of fuzzing until time t is gain(t) = edges(t) - edges(0).
Curves are resampled to a 1-second grid (step function) and cached in curves.npz.

An *episode* is one campaign on one release. Episodes are grouped into *families* (same target,
same pipeline), and each has a *step*: its position in the release sequence. The prior for a
test episode at step k is built only from episodes of the same family at steps < k.
"""
import csv, glob, os, re, json
import numpy as np

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fuzzer", "runs")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "curves.npz")


# Release chains run for the stopping study (fuzzer/runs/seeds/stop/, docs/RESULTS-STOPPING.md).
STOP_CHAINS = {
    "png-a": (["1.6.40", "1.6.41", "1.6.42", "1.6.43", "1.6.44"], "libpng"),
    "png-b": (["1.6.46", "1.6.47", "1.6.48", "1.6.49", "1.6.50", "1.6.51"], "libpng"),
    "tiff": (["4.6.0", "4.7.0", "4.7.1", "4.7.2"], "libtiff"),
}


def classify(rel):
    """Map a run path (relative to fuzzer/runs) to (family, step, release, target, horizon_hint)."""
    p = rel.split("/")
    m = re.match(r"base-(1\.6\.\d+)-\d+$", p[0])
    if m:  # libpng base runs from the seed corpus, one per release
        order = ["1.6.39", "1.6.45", "1.6.46"]
        return "libpng/base", order.index(m.group(1)), m.group(1), "libpng"
    if p[0] == "xml" and p[1].startswith("base-"):
        v = p[1][5:].rsplit("-", 1)[0]
        return "libxml2/base", ["2.14.5", "2.14.6", "2.15.0"].index(v), v, "libxml2"
    if p[0] == "tiff" and p[1].startswith("base-"):
        v = p[1][5:].rsplit("-", 1)[0]
        return "libtiff/base", ["4.5.1", "4.6.0"].index(v), v, "libtiff"
    if p[0] != "seeds":
        return None
    exp = p[1]
    if exp == "stop" and len(p) == 5:  # seeds/stop/<chain>/s<k>/<lineage>: chains run for this study
        chain, s = p[2], int(p[3][1:])
        rels, target = STOP_CHAINS[chain]
        return f"{target}/stop-{chain}", s, rels[s], target
    if exp == "c1":  # seeds/c1/<prior>/<setup>/s<k>/<arm>
        prior, setup, s = p[2], p[3], int(p[4][1:])
        rel_ = {"chain": ["2.15.0", "2.15.1", "2.15.2", "2.15.3", "2.15.4"],
                "small": ["2.14.5", "2.14.6"], "big": ["2.14.6", "2.15.0"]}[setup][s]
        return f"libxml2/c1-{setup}/{prior}", s, rel_, "libxml2"
    if exp in ("c2", "c2long"):
        setup, s = p[2], int(p[3][1:])
        rel_ = {"small": ["2.14.5", "2.14.6"], "big": ["2.14.6", "2.15.0"]}[setup][s]
        return f"libxml2/{exp}-{setup}", s, rel_, "libxml2"
    if exp == "p1":  # libpng, C1 protocol
        return f"libpng/p1/{p[2]}", int(p[3][1:]), ["1.6.45", "1.6.46"][int(p[3][1:])], "libpng"
    if exp == "p2" and len(p) == 6 and p[4].startswith("s"):  # libtiff, C1 protocol, setups a/b
        s = int(p[4][1:])
        return f"libtiff/p2-{p[3]}/{p[2]}", s, f"{p[3]}{s}", "libtiff"
    return None


def load(refresh=False, stop_chains=None):
    """All curves. The chains run for this study (families "*/stop-*") are left out unless
    stop_chains=True or STOP_CHAINS=1: every result in docs/RESULTS-STOPPING.md predates them."""
    if stop_chains is None:
        stop_chains = os.environ.get("STOP_CHAINS") == "1"
    if os.path.exists(CACHE) and not refresh:
        z = np.load(CACHE, allow_pickle=True)
        meta, curves = list(z["meta"]), list(z["curves"])
    else:
        meta, curves = _build()
    if not stop_chains:
        keep = [i for i, m in enumerate(meta) if "/stop-" not in m["family"]]
        meta, curves = [meta[i] for i in keep], [curves[i] for i in keep]
    return meta, curves


def _build():
    meta, curves = [], []
    for f in sorted(glob.glob(os.path.join(ROOT, "**", "coverage.csv"), recursive=True)):
        rel = os.path.relpath(os.path.dirname(f), ROOT)
        c = classify(rel)
        if c is None:
            continue
        rows = list(csv.reader(open(f)))[1:]
        if len(rows) < 10:
            continue
        t = np.array([float(r[0]) for r in rows]); e = np.array([int(r[3]) for r in rows])
        H = int(round(t[-1]))
        H = 3600 if H > 3000 else (1800 if H > 1500 else (900 if H > 800 else H))
        grid = np.arange(H + 1)
        idx = np.searchsorted(t, grid + 1e-6, side="right") - 1
        g = (e[np.clip(idx, 0, None)] - e[0]).astype(np.int32)
        fam, step, release, target = c
        meta.append(dict(path=rel, family=fam, step=step, release=release, target=target, H=H,
                         e0=int(e[0]), lineage=lineage_of(rel)))
        curves.append(g)
    np.savez_compressed(CACHE, meta=np.array(meta, dtype=object), curves=np.array(curves, dtype=object))
    return meta, curves


def lineage_of(rel):
    m = re.search(r"(?:L(\d+)(?:-w\d+)?|-(\d+))$", rel)
    return int(m.group(1) or m.group(2)) if m else -1


if __name__ == "__main__":
    meta, curves = load(refresh=True)
    from collections import defaultdict
    agg = defaultdict(list)
    for m, g in zip(meta, curves):
        agg[(m["family"], m["step"], m["release"], m["H"])].append(int(g[-1]))
    for k in sorted(agg):
        v = agg[k]
        print(f"{k[0]:24s} step {k[1]} {k[2]:7s} H={k[3]:5d} n={len(v):3d} final gain median {np.median(v):7.1f} [{min(v)}, {max(v)}]")
