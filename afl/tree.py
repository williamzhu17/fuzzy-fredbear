#!/usr/bin/env python3
"""The data-collection tree (docs/PLAN-AFL.md, step 4): configuration, node list, work queue, cut corpora.

For each target and lineage, a full tree of 30-minute campaigns over 4 releases. The root `r` runs v0 from
seeds, and every node on v_k has 3 children on v_{k+1}, started from its corpus cut at 5, 15 and 30 minutes.
Node names are the path of cuts: `r`, `r-05`, `r-05-30`, `r-05-30-15`. A finished node is
data/afl/<lib>/L<lineage>/<node>/meta.json (written last by afl/campaign.sh).

    afl/tree.py next [--job ID] [--max-depth D] [--lineages 1,2]   claim the next ready node; prints "lib lineage node"
                                                  exit 2: nothing ready yet (campaigns running), exit 1: nothing left
    afl/tree.py spec <lib> <lineage> <node>       shell variables for afl/campaign.sh
    afl/tree.py cut <lib> <lineage> <node> <dir>  write the node's input corpus (its parent's cut) into <dir>
    afl/tree.py status                            progress per target and depth, claims, failures, slow nodes
    afl/tree.py release <lib> <lineage> <node>    drop a claim (e.g. to rerun a failed node)

A node is claimed by creating afl/work/locks/<lib>.L<lineage>.<node>/ with mkdir, which the NFS server decides
atomically. Locks are permanent: a node runs at most once, even when another host's cached view of data/ has not yet
seen it finish. afl/work/claims/<id>/ is the node's working directory (job id, and `failed` if its campaign failed).
campaign.sh removes it when the node is done. A node whose worker died, or whose campaign failed, stays locked until
`release`d by hand.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# AFL_TREE_DATA / AFL_TREE_SECS override the data directory and campaign length, for tests only.
DATA = os.environ.get("AFL_TREE_DATA", os.path.join(ROOT, "data", "afl"))
CLAIMS = os.path.join(os.environ.get("AFL_TREE_WORK", os.path.join(ROOT, "afl", "work")), "claims")
LOCKS = os.path.join(os.path.dirname(CLAIMS), "locks")

CHAINS = {
    "libpng": ["1.6.47", "1.6.48", "1.6.49", "1.6.50"],
    "libxml2": ["2.15.0", "2.15.1", "2.15.2", "2.15.3"],
    "libtiff": ["4.4.0", "4.5.0", "4.5.1", "4.6.0"],
}
CUTS = (5, 15, 30)                  # minutes
LINEAGES = (1, 2, 3)
SECS = int(os.environ.get("AFL_TREE_SECS", 1800))
TIMEOUT_MS = {"libpng": 50, "libxml2": 200, "libtiff": 100}     # fixed afl-fuzz -t (libtiff: 1000 made hangs cost 1 s each, 3-6x slower)
MEM_MB = {"libpng": "none", "libxml2": "none", "libtiff": "3584"}  # afl-fuzz -m


def nodes(max_depth=None):
    """All node names, parents before children."""
    out, level = [], ["r"]
    for d in range(len(next(iter(CHAINS.values())))):
        if max_depth is not None and d > max_depth:
            break
        out += level
        level = [f"{n}-{c:02d}" for n in level for c in CUTS]
    return out


def depth(node):
    return node.count("-")


def parent(node):
    return node.rsplit("-", 1)[0] if "-" in node else None


def cut(node):
    return int(node.rsplit("-", 1)[1]) if "-" in node else None


def node_dir(lib, lin, node):
    return os.path.join(DATA, lib, f"L{lin}", node)


def done(lib, lin, node):
    return os.path.exists(os.path.join(node_dir(lib, lin, node), "meta.json"))


def seed(lib, lin, node):
    return zlib.crc32(f"{lib}/L{lin}/{node}".encode()) % 2**31


def claim_dir(lib, lin, node):
    """Working directory of a claimed node: holds `job`, and `failed` if its campaign failed. campaign.sh removes
    it when the node is done. Not authoritative (see lock_dir)."""
    return os.path.join(CLAIMS, f"{lib}.L{lin}.{node}")


def lock_dir(lib, lin, node):
    """The authoritative claim: created once with mkdir, which the NFS server decides atomically, and never
    removed automatically, so a node runs at most once. A client's cached view of data/ can be stale: right after
    a node finishes on one host, another host can still see its meta.json as missing for minutes, so `done()`
    alone must never be what stops a rerun. Remove a lock only by hand (`release`), for a failed node."""
    return os.path.join(LOCKS, f"{lib}.L{lin}.{node}")


def cmd_next(a):
    os.makedirs(CLAIMS, exist_ok=True)
    os.makedirs(LOCKS, exist_ok=True)
    lins = [int(x) for x in a.lineages.split(",")] if a.lineages else LINEAGES
    locked = set(os.listdir(LOCKS))
    ready = [(depth(n), lib, lin, n) for lib in CHAINS for lin in lins for n in nodes(a.max_depth)
             if f"{lib}.L{lin}.{n}" not in locked and not os.path.exists(claim_dir(lib, lin, n))
             and not done(lib, lin, n) and (parent(n) is None or done(lib, lin, parent(n)))]
    # Shallowest first: a node with more work below it starts earlier (critical-path order), so the end of the run
    # is the childless depth-3 nodes and all workers stay busy. Then spread across targets and lineages.
    for _, lib, lin, n in sorted(ready, key=lambda x: (x[0], x[3], x[2], x[1])):
        try:
            os.mkdir(lock_dir(lib, lin, n))
        except FileExistsError:
            continue
        c = claim_dir(lib, lin, n)
        os.makedirs(c, exist_ok=True)
        for d in (c, lock_dir(lib, lin, n)):
            with open(os.path.join(d, "job"), "w") as f:
                f.write(a.job or "")
        print(lib, lin, n)
        return
    # Nothing ready. Wait (exit 2) while locked nodes are unfinished and not failed (they may unlock children);
    # otherwise nothing is left (1). A stale view only makes a worker wait longer, never exit early.
    active = [x for x in os.listdir(LOCKS) if not done(*_split(x))
              and not os.path.exists(os.path.join(CLAIMS, x, "failed"))]
    sys.exit(2 if active else 1)


def _split(name):
    lib, lin, node = name.split(".", 2)
    return lib, int(lin[1:]), node


def cmd_spec(a):
    lib, lin, n = a.lib, int(a.lineage), a.node
    d = depth(n)
    v = CHAINS[lib][d]
    b = os.path.join(ROOT, "afl", "targets", lib, "build", v)
    spec = dict(LIB=lib, LINEAGE=lin, NODE=n, DEPTH=d, VERSION=v, PARENT=parent(n) or "", CUT=cut(n) or "",
                SEED=seed(lib, lin, n), SECS=SECS, TIMEOUT=TIMEOUT_MS[lib], MEM=MEM_MB[lib],
                BIN=os.path.join(b, "fuzz"), DICT=os.path.join(b, "dict"), SEEDS=os.path.join(b, "seeds"),
                DEST=node_dir(lib, lin, n), CLAIM=claim_dir(lib, lin, n))
    for k, v in spec.items():
        print(f"{k}={v}")


TIME = re.compile(r"(?:^|,)time:(\d+)")


def cmd_cut(a):
    """The parent's start corpus plus its finds up to the cut, under plain names (c000000, ...), so that AFL++
    renames them id:...,time:0,orig:c... and the child's time: stamps are all its own. The start corpus is the
    entries with time:0 (cut corpora are renamed this way, and seeds get time:0), so `time <= cut` covers both."""
    lib, lin, n, out = a.lib, int(a.lineage), a.node, a.dir
    p, c = parent(n), cut(n)
    if p is None:
        sys.exit("the root has no cut: it starts from the seeds")
    tmp = out.rstrip("/") + ".parent"
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(out, exist_ok=True)
    tar = os.path.join(node_dir(lib, lin, p), "queue.tar.zst")
    subprocess.run(f"zstd -dc '{tar}' | tar -x -C '{tmp}' --wildcards 'queue/id:*'", shell=True, check=True)
    q = os.path.join(tmp, "queue")
    picked = sorted(f for f in os.listdir(q) if f.startswith("id:") and int(TIME.search(f).group(1)) <= c * 60000)
    for k, f in enumerate(picked):
        os.rename(os.path.join(q, f), os.path.join(out, f"c{k:06d}"))
    shutil.rmtree(tmp)
    print(len(picked))


def cmd_status(a):
    print("| target | depth 0 | depth 1 | depth 2 | depth 3 | total |")
    print("|---|---|---|---|---|---|")
    total = 0
    for lib in CHAINS:
        row = []
        for d in range(4):
            ns = [n for n in nodes() if depth(n) == d]
            k = sum(done(lib, lin, n) for lin in LINEAGES for n in ns)
            total += k
            row.append(f"{k}/{len(ns) * len(LINEAGES)}")
        print(f"| {lib} | " + " | ".join(row) + f" | {sum(int(r.split('/')[0]) for r in row)}/{len(nodes()) * len(LINEAGES)} |")
    print(f"\n{total}/{len(nodes()) * len(LINEAGES) * len(CHAINS)} campaigns done")
    locks = sorted(os.listdir(LOCKS)) if os.path.isdir(LOCKS) else []
    failed = [os.path.join(CLAIMS, x) for x in locks if os.path.exists(os.path.join(CLAIMS, x, "failed"))]
    running = [x for x in locks if not done(*_split(x)) and os.path.join(CLAIMS, x) not in failed]
    print(f"running (locked, not done): {len(running)}; failed: {len(failed)}")
    for c in failed:
        print("  FAILED", os.path.basename(c), open(os.path.join(c, "failed")).read().strip()[:200])
    # Slow campaigns: under half the median execs/s of the same target and version.
    by = {}
    for m in glob.glob(os.path.join(DATA, "*", "L*", "*", "meta.json")):
        j = json.load(open(m))
        if "execs_per_sec" in j:
            by.setdefault((j["lib"], j["version"]), []).append((float(j["execs_per_sec"]), m))
    for key, xs in sorted(by.items()):
        med = sorted(x for x, _ in xs)[len(xs) // 2]
        for x, m in xs:
            if x < med / 2:
                print(f"  SLOW {os.path.relpath(os.path.dirname(m), DATA)}: {x:.0f} execs/s vs median {med:.0f}")


def cmd_release(a):
    """Allow a node to run again (a failed node, or one whose worker died). Never for a finished node."""
    if done(a.lib, int(a.lineage), a.node):
        sys.exit(f"{a.lib} L{a.lineage} {a.node} is done; not releasing")
    shutil.rmtree(claim_dir(a.lib, int(a.lineage), a.node), ignore_errors=True)
    shutil.rmtree(lock_dir(a.lib, int(a.lineage), a.node), ignore_errors=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("next"); s.add_argument("--job"); s.add_argument("--max-depth", type=int)
    s.add_argument("--lineages")
    for name in ("spec", "release"):
        s = sub.add_parser(name); s.add_argument("lib"); s.add_argument("lineage"); s.add_argument("node")
    s = sub.add_parser("cut"); s.add_argument("lib"); s.add_argument("lineage"); s.add_argument("node")
    s.add_argument("dir")
    sub.add_parser("status")
    a = ap.parse_args()
    {"next": cmd_next, "spec": cmd_spec, "cut": cmd_cut, "status": cmd_status, "release": cmd_release}[a.cmd](a)
