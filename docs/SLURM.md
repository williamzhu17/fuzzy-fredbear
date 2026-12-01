# Running jobs on FarmShare (Slurm)

> **Scope: Stanford FarmShare compute nodes only.** Partitions, limits, paths and the header fixes
> below are specific to FarmShare's Slurm cluster and its Ubuntu 24.04 nodes. FarmShare's own docs:
> <https://docs.farmshare.stanford.edu/docs/slurm/>. A longer version of this guide (with the
> fredbear-specific parts) is in git history at commit `badc096`.

## TL;DR

```bash
cd ~/cs238/fuzzy-fredbear                     # every script is run from the repo root
afl/slurm/fresh sbatch afl/build-aflpp.sbatch  # once: build AFL++
afl/slurm/fresh sbatch afl/build-targets.sbatch
afl/slurm/fresh sbatch -J pilot-libpng afl/pilot.sbatch libpng 1.6.46 1.6.47
squeue -a -u $USER                            # -a matters: the interactive partition is hidden
```

## Where you are

- Login nodes (`rice`, via `ssh <sunetid>@login.farmshare.stanford.edu` or OnDemand) are for editing
  and submitting. FarmShare limits real work there, and a fuzzer pegs a core for hours: always build
  and fuzz on compute nodes.
- An **OnDemand desktop** is itself a Slurm job (partition `caddyshack`, 1 CPU). Check with
  `echo $SLURM_JOB_ID`.
- **Storage:** `~` is NFS, seen by every node, with a 50 GB quota. `/scratch/users/$USER` is NFS with
  files purged after 90 days unused. `/tmp` and `$TMPDIR` are local to a node and deleted when the job
  ends. `afl/pilot.sbatch` fuzzes in `$TMPDIR`, because AFL++ writes often and NFS would slow it, and
  copies each campaign back to `afl/runs/` when it ends.

## Gotcha: submitting from inside a job

A shell in an OnDemand desktop (or a Claude session running in one) carries the desktop job's
`SLURM_*` variables:
- a plain `srun` then tries to start a step inside that 1-CPU job and hangs;
- the inherited `SLURM_EXPORT_ENV=NONE` starts new jobs with an empty `PATH`;
- a build submitted with plain `sbatch` once failed silently.

**Submit every `srun` and `sbatch` through `afl/slurm/fresh`**, which removes every `SLURM_*` variable.
Outside a job it changes nothing. Also:
- pass `-n 1` to `srun`, or it can start the command twice;
- a job with `--dependency=afterok:<id>` is cancelled automatically if `<id>` fails.

## Partitions and limits (account `operator`, checked Nov 2026)

| Partition / QOS | Per-user limits | Max time | Notes |
|---|---|---|---|
| `-p interactive -q interactive` (hidden) | **16 CPUs, 64 GB, 4 jobs** | 1 day | Usually starts within seconds. The pilot uses it. |
| `-p normal` (default) | 512 CPUs, 128 running jobs | 2 days | Often full; waits of 10 min to days. For the large data collection. |
| `-p normal -q long` | 128 CPUs, 4 running jobs | 7 days | |
| `caddyshack` (hidden) | 8 CPUs, 1 job | 90 days | Taken by the OnDemand desktop. Don't use. |

- Memory per CPU is capped at 4000 MB. Asking for more `--mem` silently raises the CPU count, and
  some nodes round CPU counts up because of hyperthreading. Both count against the 16-CPU limit.
- **Avoid the `rye` nodes for fuzzing** (`--exclude=rye-01,rye-02`). On Nov 30, rye-02 had a load
  average of 220, and each 1-CPU fuzzing trial got about 20% of a core. Fuzzing time is wall-clock, so
  such runs are not comparable. Check `execs_per_sec` in `fuzzer_stats` against other runs.
- Hidden partitions need `squeue -a` and `sinfo -a`. Free CPUs: `sinfo -a -o "%P %C"`. Start estimate
  without submitting: `sbatch --test-only <flags> script`.

## Toolchain notes

- The system clang 18 (`/usr/lib/llvm-18`, with `llvm-config-18` and the development headers) builds
  AFL++'s LLVM mode. AFL++ itself is built from a pinned tag by `afl/build-aflpp.sbatch`, into
  `~/cs238/tools/AFLplusplus` (override with `AFL=`).
- **C++ headers and libraries:** `clang++` picks GCC 14, but only GCC 13's libstdc++ is installed.
  Every build job sets:
  ```bash
  export CPLUS_INCLUDE_PATH=/usr/include/c++/13:/usr/include/x86_64-linux-gnu/c++/13
  export LIBRARY_PATH=/usr/lib/gcc/x86_64-linux-gnu/13
  ```
  Without `LIBRARY_PATH`, CMake's compiler check fails with `cannot find -lstdc++` (libtiff).
- **libtiff ≥ 4.7.2** looks for the system libjpeg-turbo even with `-Djpeg=OFF`. The build passes
  `-DCMAKE_DISABLE_FIND_PACKAGE_JPEG=ON -DCMAKE_DISABLE_FIND_PACKAGE_libjpeg-turbo=ON`.
- iron-04 had no `clang` or LLVM tools (Nov 19). Jobs that compile need `--exclude=iron-04`.
  Fuzzing binaries are self-contained and run anywhere.

## Monitoring

```bash
squeue -a -u $USER                               # your jobs, including hidden partitions
squeue -a -u $USER --start                       # estimated start times
sacct -X -u $USER -S today --format=jobid,jobname%20,partition,state,elapsed,maxrss,nodelist
sstat -a -j <jobid> --format=JobID,AveCPU,MaxRSS # live CPU use (low AveCPU = starved node)
afl/slurm/fresh srun --jobid=<jobid> --overlap ps -u $USER -o pid,etime,time,pcpu,args   # look inside a job
scancel <jobid>                                  # never cancel the sys/dashboard desktop job
```

**Data-collection workers** (`afl/worker.sbatch`): `.venv/bin/python afl/tree.py status` shows progress, failed nodes
and slow campaigns. Claims are in `afl/work/claims/`. To rerun a failed node, run
`afl/tree.py release <lib> <lineage> <node>`.

A job that hits its time limit is killed without a clean shutdown. Set `-t` comfortably above the
campaign length (the pilot asks for 4 h 40 min for 2 × 2 h).
