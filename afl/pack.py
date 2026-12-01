#!/usr/bin/env python3
"""Pack one AFL++ campaign directory into the committed data format (docs/PLAN-AFL.md, "Data layout").

    afl/pack.py <campaign dir> <dest dir> [key=value ...]     extra key=value pairs go into meta.json

<dest> gets:
  queue.tar.zst      queue/, crashes/ and hangs/ (zstd -19). Unpack: tar --zstd -xf queue.tar.zst
  afl.log.zst        afl.log up to "Entering queue cycle 1" (seed loading, calibration, skipped seeds),
                     plus its last 200 lines. The rest is one status line per fuzzed entry.
  coverage.csv, fuzzer_stats, fuzzer_setup, plot_data, cmdline, target_hash    copied as-is (when present)
  meta.json          the key=value pairs, plus the campaign's exit status and headline stats
Not kept: fuzz_bitmap and fastresume.bin (AFL++ resume state, derivable from the queue).
"""
import json, os, shutil, subprocess, sys, time

PLAIN = ("coverage.csv", "fuzzer_stats", "fuzzer_setup", "plot_data", "cmdline", "target_hash")
TAIL = 200


def stats(path):
    if not os.path.exists(path):
        return {}
    return dict(map(str.strip, l.split(":", 1)) for l in open(path, errors="replace") if ":" in l)


def trim_log(src):
    lines = open(src, "rb").read().split(b"\n")
    head = next((i + 1 for i, l in enumerate(lines) if b"Entering queue cycle 1" in l), len(lines))
    keep = lines[:head]
    if head < len(lines) - TAIL:
        keep += [b"[... %d status lines dropped by afl/pack.py ...]" % (len(lines) - TAIL - head)]
    keep += lines[max(head, len(lines) - TAIL):]
    return b"\n".join(keep)


def makedirs(d, tries=10):
    # NFS: right after another node or process creates a parent directory, this client can still see it as
    # missing (ENOENT). Retry rather than fail after a 30-minute campaign.
    for i in range(tries):
        try:
            os.makedirs(d, exist_ok=True)
            return
        except (FileNotFoundError, FileExistsError):
            if i == tries - 1:
                raise
            os.listdir(os.path.dirname(os.path.dirname(d.rstrip("/"))) or ".")   # refresh the cached listing
            time.sleep(3)


def pack(src, dest, meta):
    makedirs(dest)
    parts = [p for p in ("queue", "crashes", "hangs") if os.path.isdir(os.path.join(src, p))]
    with open(os.path.join(dest, "queue.tar.zst"), "wb") as out:
        tar = subprocess.Popen(["tar", "-cf", "-", "--sort=name", "-C", src, *parts], stdout=subprocess.PIPE)
        subprocess.run(["zstd", "-19", "-T0", "-q", "-c"], stdin=tar.stdout, stdout=out, check=True)
        if tar.wait():
            raise RuntimeError(f"tar failed on {src}")
    if os.path.exists(os.path.join(src, "afl.log")):
        subprocess.run(["zstd", "-19", "-q", "-c"], input=trim_log(os.path.join(src, "afl.log")),
                       stdout=open(os.path.join(dest, "afl.log.zst"), "wb"), check=True)
    for f in PLAIN:
        if os.path.exists(os.path.join(src, f)):
            shutil.copy2(os.path.join(src, f), dest)
    s = stats(os.path.join(src, "fuzzer_stats"))
    q = os.path.join(src, "queue")
    meta.update({
        "status": "ok" if s else "failed (no fuzzer_stats; see afl.log.zst)",
        "queue_entries": sum(f.startswith("id:") for f in os.listdir(q)) if os.path.isdir(q) else 0,
        **{k: s[k] for k in ("afl_version", "run_time", "execs_done", "execs_per_sec", "edges_found",
                             "total_edges", "stability", "exec_timeout", "saved_crashes", "saved_hangs") if k in s},
    })
    with open(os.path.join(dest, "meta.json"), "w") as f:
        json.dump(meta, f, indent=1)
        f.write("\n")


if __name__ == "__main__":
    src, dest = sys.argv[1], sys.argv[2]
    meta = dict(a.split("=", 1) for a in sys.argv[3:])
    pack(src, dest, meta)
    print(dest, meta["status"], meta.get("edges_found", ""), flush=True)
