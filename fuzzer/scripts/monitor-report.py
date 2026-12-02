#!/usr/bin/env python3
"""Watch the report's Slurm jobs and exit as soon as something needs attention.

    scripts/monitor-report.py runs/report-jobs.tsv

runs/report-jobs.tsv has one job per line: <job id> <kind: base|main|score> <target> <version or label>.
Every --every seconds this checks each job and prints an event, then exits, when:
  - a job reaches a final state (COMPLETED, FAILED, TIMEOUT, CANCELLED, ...);
  - a job has run longer than expected (base > 75 min, main > 105 min, score > 40 min);
  - a running base run's coverage.csv stopped growing for 5 min;
  - at least 2 runs of a base job execute < SLOW x the median rate of the target's other base runs;
  - a main job's finished trials run < SLOW x the median of its target's other main trials.
Each event is reported once (runs/report-monitor.state). A COMPLETED job is only logged
(runs/report-monitor.log), not reported, and with --submit it unblocks the next steps.

--submit also submits the report's remaining jobs (the STEPS below) whenever the interactive QOS
has a free slot (it allows 4 submitted jobs per user, pending included) and the step's
prerequisite has COMPLETED: base runs first, then scoring, then main trials. Submitted jobs are
appended to the jobs file. A step whose job failed is resubmitted (up to MAX_TRIES jobs per step);
the failure is still reported.
Exits 0 with "all jobs finished" when every step has COMPLETED.
"""
import argparse
import csv
import glob
import json
import os
import statistics
import subprocess
import sys
import time

TRANSITIONS = [("libpng", "1.6.39", "1.6.40", "small"), ("libpng", "1.6.46", "1.6.47", "large"),
               ("libxml2", "2.14.5", "2.14.6", "small"), ("libxml2", "2.14.6", "2.15.0", "large"),
               ("sqlite3", "3.54.0", "3.54.1", "small"), ("sqlite3", "3.53.0", "3.54.0", "large")]
# (kind, target, what) -> (prerequisite step or None, sbatch arguments). Order = priority.
STEPS = {}
for t, old, new, label in TRANSITIONS:
    STEPS[("base", t, old)] = (None, ["-J", f"base-{t}-{old}", "slurm/report-base.sbatch", t, old])
for t, old, new, label in TRANSITIONS:
    STEPS[("score", t, label)] = (("main", t, label), ["-J", f"score-{t}-{label}", "slurm/report-score.sbatch", t, old, new, label])
for t, old, new, label in TRANSITIONS:
    STEPS[("main", t, label)] = (("base", t, old), ["-J", f"main-{t}-{label}", "slurm/report-main.sbatch", t, old, new, label])
MAX_SUBMITTED = 4
MAX_TRIES = 3  # jobs per step; the job scripts keep finished runs, so a retry redoes only the rest

FINAL = {"COMPLETED", "FAILED", "TIMEOUT", "CANCELLED", "OUT_OF_MEMORY", "NODE_FAIL", "PREEMPTED", "BOOT_FAIL", "DEADLINE"}
MAX_MIN = {"base": 75, "main": 105, "score": 40}
SLOW = 0.4


def sacct(ids):
    out = subprocess.run(["sacct", "-X", "-n", "-P", "-j", ",".join(ids), "-o", "jobid,state,elapsedraw,nodelist"],
                         capture_output=True, text=True).stdout
    info = {}
    for line in out.splitlines():
        jid, state, elapsed, node = line.split("|")
        info[jid] = (state.split()[0], int(elapsed or 0), node)
    return info


def last_row(path):
    try:
        with open(path) as f:
            rows = list(csv.reader(f))
        t, execs = float(rows[-1][0]), float(rows[-1][1])
        return t, execs, os.path.getmtime(path)
    except (OSError, IndexError, ValueError):
        return None


def trial_rate(d):
    r = last_row(os.path.join(d, "coverage.csv"))
    return r[1] / r[0] if r and r[0] > 0 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jobs")
    ap.add_argument("--every", type=int, default=120)
    ap.add_argument("--submit", action="store_true", help="also submit the remaining STEPS")
    a = ap.parse_args()
    log = open(os.path.join(os.path.dirname(a.jobs), "report-monitor.log"), "a")
    state_path = os.path.join(os.path.dirname(a.jobs), "report-monitor.state")
    seen = set(json.load(open(state_path))) if os.path.exists(state_path) else set()

    while True:
        jobs = [l.split() for l in open(a.jobs) if l.strip() and not l.startswith("#")]
        info = sacct([j[0] for j in jobs])
        events, all_final = [], not a.submit
        now = time.time()
        # Rates of every base run and main trial, by target, for the slow checks.
        base_rates, main_rates = {}, {}
        for jid, kind, target, what in jobs:
            if kind == "base":
                for d in glob.glob(f"runs/{target}/base-{what}-[0-9]"):
                    r = last_row(os.path.join(d, "coverage.csv"))
                    if r and r[0] >= 300:
                        base_rates.setdefault(target, {})[d] = r[1] / r[0]
            elif kind == "main":
                for d in glob.glob(f"runs/{target}/{what}/*-[0-9]*"):
                    if os.path.exists(os.path.join(d, "time.txt")) and trial_rate(d):
                        main_rates.setdefault(target, {}).setdefault(jid, []).append(trial_rate(d))

        for jid, kind, target, what in jobs:
            st, elapsed, node = info.get(jid, ("UNKNOWN", 0, ""))
            tag = f"{kind} {target} {what} (job {jid}, {node or 'no node'})"
            if st == "COMPLETED" and f"final:{jid}" not in seen:
                seen.add(f"final:{jid}")
                json.dump(sorted(seen), open(state_path, "w"))
                print(time.strftime("%H:%M"), f"COMPLETED: {tag} after {elapsed // 60} min", file=log, flush=True)
            if st in FINAL:
                if f"final:{jid}" not in seen:
                    out_file = glob.glob(f"slurm-logs/*-{jid}.out")
                    tail = subprocess.run(["tail", "-3", out_file[0]], capture_output=True, text=True).stdout if out_file else ""
                    events.append((f"final:{jid}", f"{st}: {tag} after {elapsed // 60} min\n{tail}"))
                continue
            all_final = False
            if st != "RUNNING":
                continue
            if elapsed > MAX_MIN[kind] * 60:
                events.append((f"long:{jid}", f"LONG: {tag} has run {elapsed // 60} min (expected < {MAX_MIN[kind]})"))
            if kind == "base":
                rates = base_rates.get(target, {})
                for d in glob.glob(f"runs/{target}/base-{what}-[0-9]"):
                    r = last_row(os.path.join(d, "coverage.csv"))
                    if r and r[0] < 3590 and now - r[2] > 300:  # finished runs (kept by a retry) are not stalled
                        events.append((f"stall:{d}:{int(r[0])}", f"STALLED: {d} has not written coverage.csv for {(now - r[2]) / 60:.0f} min ({tag})"))
                # A job is slow only if at least 2 of its runs are: one slow run is usually its own
                # inputs (large PNGs, say), which a restart with the same seed would repeat.
                mine = [d for d in glob.glob(f"runs/{target}/base-{what}-[0-9]") if d in rates]
                others = [v for k, v in rates.items() if k not in mine]
                slow = [d for d in mine if others and rates[d] < SLOW * statistics.median(others)]
                if len(slow) >= 2 and len(others) >= 2:
                    events.append((f"slow:{jid}", f"SLOW: {tag}: {', '.join(f'{d} {rates[d]:.0f}' for d in slow)} execs/s, median of other {target} base runs {statistics.median(others):.0f}"))
            elif kind == "main":
                mine = main_rates.get(target, {}).get(jid, [])
                others = [v for k, vs in main_rates.get(target, {}).items() if k != jid for v in vs]
                if len(mine) >= 2 and len(others) >= 4 and statistics.median(mine) < SLOW * statistics.median(others):
                    events.append((f"slow:{jid}:{len(mine)}", f"SLOW: {tag}: its {len(mine)} finished trials run {statistics.median(mine):.0f} execs/s, median of other {target} jobs {statistics.median(others):.0f}"))

        if a.submit:
            latest, tries = {}, {}  # step -> state of its most recent job, number of jobs
            for jid, kind, target, what in jobs:
                latest[(kind, target, what)] = info.get(jid, ("PENDING", 0, ""))[0]
                tries[(kind, target, what)] = tries.get((kind, target, what), 0) + 1
            out = subprocess.run(["squeue", "-a", "-h", "-u", os.environ["USER"], "-q", "interactive", "-o", "%i"],
                                 capture_output=True, text=True).stdout
            free = MAX_SUBMITTED - len(out.split())
            for step, (dep, args) in STEPS.items():
                if free <= 0:
                    break
                retry = latest.get(step) in FINAL - {"COMPLETED"} and tries[step] < MAX_TRIES
                if (step in latest and not retry) or (dep is not None and latest.get(dep) != "COMPLETED"):
                    continue
                r = subprocess.run(["slurm/fresh", "sbatch", "--parsable"] + args, capture_output=True, text=True)
                if r.returncode != 0:
                    events.append((f"submitfail:{step}:{int(now) // 600}", f"SUBMIT FAILED: {step}: {r.stderr.strip()}"))
                    break
                jid = r.stdout.strip().split(";")[0]
                with open(a.jobs, "a") as f:
                    f.write(f"{jid} {' '.join(step)}\n")
                print(time.strftime("%H:%M"), f"submitted {jid} {' '.join(step)}" + (f" (retry {tries[step]})" if retry else ""), file=log, flush=True)
                latest[step] = "PENDING"
                free -= 1
            all_final = all(latest.get(step) == "COMPLETED" for step in STEPS)

        new = [(k, m) for k, m in events if k not in seen]
        if new:
            seen.update(k for k, _ in new)
            json.dump(sorted(seen), open(state_path, "w"))
            print(time.strftime("%H:%M"), "events:")
            for _, m in new:
                print(" -", m)
            sys.exit(0)
        if all_final:
            print("all jobs finished")
            sys.exit(0)
        time.sleep(a.every)


if __name__ == "__main__":
    main()
