//! One fuzzing campaign with a chosen operator-family policy. Writes to --out:
//!   batches.jsonl  one line per batch of executions (see policy::BatchRecord)
//!   coverage.csv   t, executions, corpus size, covered map entries
//!   queue/         the corpus (used as the inherited corpus for the next version)
//!   crashes/       crashing inputs
//!   seeds.csv      per corpus entry: executions as parent (n) and successes (s); see seeds.rs
//!   trust.jsonl    ts-trust only: per-group trust posterior over time

use std::fs::{self, File};
use std::io::Write;
use std::path::PathBuf;
use std::time::{Duration, Instant};

use clap::Parser;
use libafl::corpus::{Corpus, InMemoryOnDiskCorpus, OnDiskCorpus};
use libafl::events::SimpleEventManager;
use libafl::executors::{ExitKind, inprocess::InProcessExecutor};
use libafl::feedbacks::{CrashFeedback, MapFeedbackMetadata, MaxMapFeedback};
use libafl::fuzzer::{Evaluator, Fuzzer, StdFuzzer};
use libafl::inputs::{BytesInput, HasTargetBytes};
use libafl::monitors::NopMonitor;
use libafl::mutators::Tokens;
use libafl::observers::{CanTrack, HitcountsMapObserver, StdMapObserver};
use libafl::schedulers::IndexesLenTimeMinimizerScheduler;
use libafl::stages::StdMutationalStage;
use libafl::state::{HasCorpus, HasExecutions, StdState};
use libafl::{Error, HasMetadata, HasNamedMetadata};
use libafl_bolts::ToSlice;
use libafl_bolts::rands::StdRand;
use libafl_bolts::tuples::tuple_list;

use fredbear::mutator::{FAMILIES, FamilyMutator, base_counts_in_window};
use fredbear::policy::{Policy, PolicyConfig, PolicyKind, PriorSet};
use fredbear::seeds::{SeedConfig, SeedPolicy, SeedScheduler, SeedStats, TrustMode, read_seed_prior, write_seed_table};
use fredbear::toy;

#[cfg(harness)]
unsafe extern "C" {
    fn LLVMFuzzerTestOneInput(data: *const u8, size: usize) -> i32;
    /// From targets/harness_shim.c: calls LLVMFuzzerInitialize if the harness defines one.
    fn fredbear_harness_init();
    /// From targets/harness_shim.c: one input, recovering from a hang or crash (0 ok, 1 timeout,
    /// 2 crash).
    fn fredbear_run(data: *const u8, size: usize, timeout_ms: u32) -> i32;
    /// From targets/harness_shim.c: setrlimit(RLIMIT_AS) to mb megabytes.
    fn fredbear_set_mem_limit(mb: std::ffi::c_ulong) -> i32;
}

/// --recover: the CPU-time limit per input in ms (0: off, the harness is called directly).
static RECOVER_MS: std::sync::atomic::AtomicU32 = std::sync::atomic::AtomicU32::new(0);
/// --recover: hangs, crashes and out-of-memory inputs recovered from, written to recovered.txt at
/// the end.
static RECOVERED: [std::sync::atomic::AtomicU64; 3] = [
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
    std::sync::atomic::AtomicU64::new(0),
];

/// One-time harness setup, as libFuzzer does before the first input.
fn init_harness() {
    #[cfg(harness)]
    unsafe {
        fredbear_harness_init();
    }
}

/// The libFuzzer-style harness linked in by build.rs (FREDBEAR_HARNESS).
fn run_harness(_data: &[u8]) -> ExitKind {
    #[cfg(harness)]
    unsafe {
        let ms = RECOVER_MS.load(std::sync::atomic::Ordering::Relaxed);
        if ms == 0 {
            LLVMFuzzerTestOneInput(_data.as_ptr(), _data.len());
        } else {
            match fredbear_run(_data.as_ptr(), _data.len(), ms) {
                1 => {
                    RECOVERED[0].fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    // Keep hangs out of the corpus (as AFL does): no coverage, so not interesting.
                    let map = libafl_targets::edges_map_mut_ptr();
                    std::ptr::write_bytes(map, 0, libafl_targets::coverage::edges_max_num());
                    return ExitKind::Timeout;
                }
                2 => {
                    RECOVERED[1].fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    return ExitKind::Crash;
                }
                3 => {
                    // The harness threw a C++ exception (std::bad_alloc under --mem-limit-mb):
                    // an out-of-memory input. Kept out of the corpus like a hang.
                    RECOVERED[2].fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                    let map = libafl_targets::edges_map_mut_ptr();
                    std::ptr::write_bytes(map, 0, libafl_targets::coverage::edges_max_num());
                    return ExitKind::Oom;
                }
                _ => {}
            }
        }
    }
    ExitKind::Ok
}

#[derive(Parser)]
struct Args {
    /// Target to fuzz. "harness" is the library linked in at build time (targets/libpng/build.sh).
    #[arg(long, value_parser = ["toy-v1", "toy-v2", "harness"])]
    target: String,
    #[arg(long, value_enum)]
    policy: PolicyKind,
    /// batches.jsonl from uniform base runs on the previous version; builds the priors. Several
    /// files (one flag with several paths, or the flag repeated) are pooled by summing counts.
    #[arg(long, num_args = 1..)]
    base_log: Vec<PathBuf>,
    /// Only base-run batches before this many seconds feed the prior (PLAN section 3: first hour).
    #[arg(long, default_value_t = 3600.0)]
    base_cutoff: f64,
    /// Only base-run batches after this many seconds feed the prior (0: from the start). Use it to
    /// build the prior from the late, mature-corpus phase of the base runs.
    #[arg(long, default_value_t = 0.0)]
    base_from: f64,
    /// N: the most new-version observations the old evidence is worth, per family.
    #[arg(long, default_value_t = 5000.0)]
    cap_n: f64,
    #[arg(long, default_value_t = 256)]
    batch: u64,
    /// DTS only: per-batch decay of the transfer prior toward calib.
    #[arg(long, default_value_t = 0.999)]
    gamma_prior: f64,
    /// DTS only: per-batch decay of the observed counts (1 = no decay).
    #[arg(long, default_value_t = 1.0)]
    gamma_data: f64,
    /// Initial corpus directories (the inherited corpus on version v+1). Several directories are
    /// loaded in the order given; inputs that add no coverage over earlier ones are kept disabled.
    #[arg(long, num_args = 1..)]
    corpus: Vec<PathBuf>,
    /// Dictionary in AFL format.
    #[arg(long)]
    dict: Option<PathBuf>,
    #[arg(long, default_value_t = 60)]
    secs: u64,
    #[arg(long, default_value_t = 0)]
    seed: u64,
    #[arg(long)]
    out: PathBuf,
    /// Seed (corpus entry) scheduling policy; see src/seeds.rs.
    #[arg(long, value_enum, default_value_t = SeedPolicy::Queue)]
    seeds: SeedPolicy,
    /// ts-transfer / ts-trust: old-version per-entry counts (name,n,s[,group]; several files
    /// are summed per name, e.g. the seeds.csv of several old-version runs).
    #[arg(long, num_args = 1..)]
    seed_prior: Vec<PathBuf>,
    /// Population prior Beta(a0, b0) on an entry's per-execution success probability.
    #[arg(long, default_value_t = 1.0)]
    seed_a0: f64,
    #[arg(long, default_value_t = 5000.0)]
    seed_b0: f64,
    /// Most executions an entry's old counts are worth.
    #[arg(long, default_value_t = 1000.0)]
    seed_cap: f64,
    /// ts-trust: prior Beta(a, b) on each group's fraction of entries whose old counts still hold.
    #[arg(long, default_value_t = 1.0)]
    trust_a: f64,
    #[arg(long, default_value_t = 1.0)]
    trust_b: f64,
    /// ts policies: an entry's evidence (old counts and its own) fades by a factor e over this
    /// many of its own executions, for the diminishing returns of a heavily fuzzed entry (0: off).
    #[arg(long, default_value_t = 0.0)]
    seed_decay: f64,
    /// ts policies: rank entries by sampled successes per second rather than per execution.
    #[arg(long)]
    seed_cost: bool,
    /// Wrap the seed policy in LibAFL's IndexesLenTimeMinimizerScheduler (AFL-style favoured
    /// entries: the shortest entry for each covered map index; no calibration stage, so length
    /// only), skipping a non-favoured pick with this probability. 0 never skips (default);
    /// LibAFL's usual value is 0.95.
    #[arg(long, default_value_t = 0.0)]
    seed_minimizer: f64,
    /// ts-trust: sample validity per entry (Thompson) or use the more likely hypothesis.
    #[arg(long, value_enum, default_value_t = TrustMode::Sample)]
    trust_mode: TrustMode,
    /// Per-execution timeout in milliseconds. An input that runs longer ends the whole run
    /// (LibAFL's in-process timeout handler exits with status 55; there is no restarting manager).
    /// 5000 is LibAFL's default; OSS-Fuzz runs libFuzzer with 25 s.
    #[arg(long, default_value_t = 5000)]
    timeout_ms: u64,
    /// Survive hangs and crashes (harness target only): each input gets --timeout-ms of CPU time,
    /// enforced in targets/harness_shim.c, and a hang or crash returns Timeout or Crash instead of
    /// ending the run. Crashing inputs are still saved to crashes/; timeouts are not saved.
    /// LibAFL's wall-clock timeout becomes a backstop at 4 x --timeout-ms.
    #[arg(long)]
    recover: bool,
    /// Cap the address space at this many MB (harness target; 0: no cap), so a huge allocation
    /// in the library fails instead of thrashing (libFuzzer's malloc limit; OSS-Fuzz uses 2560).
    #[arg(long, default_value_t = 0)]
    mem_limit_mb: u64,
}

fn main() -> Result<(), Error> {
    let args = Args::parse();
    let needs_prior = !matches!(args.policy, PolicyKind::Uniform | PolicyKind::Fresh);
    if needs_prior && args.base_log.is_empty() {
        return Err(Error::illegal_argument(format!("--policy {:?} needs --base-log", args.policy)));
    }
    let priors = if needs_prior {
        let base = base_counts_in_window(&args.base_log, args.base_from, args.base_cutoff).map_err(Error::illegal_argument)?;
        base.validate(&FAMILIES).map_err(Error::illegal_argument)?;
        PriorSet::build(&base, args.cap_n, args.seed)
    } else {
        PriorSet::flat(FAMILIES.len())
    };
    let real = args.target == "harness";
    if real && !cfg!(harness) {
        return Err(Error::illegal_argument("this binary has no harness; build it with targets/libpng/build.sh"));
    }
    if real && args.corpus.is_empty() {
        return Err(Error::illegal_argument("--target harness needs --corpus (seeds or an inherited corpus)"));
    }
    if fs::exists(&args.out)? {
        return Err(Error::illegal_argument(format!("{} already exists", args.out.display())));
    }
    fs::create_dir_all(&args.out)?;
    let needs_seed_prior = matches!(args.seeds, SeedPolicy::TsTransfer | SeedPolicy::TsTrust);
    if needs_seed_prior && args.seed_prior.is_empty() {
        return Err(Error::illegal_argument(format!("--seeds {:?} needs --seed-prior", args.seeds)));
    }
    let mut old = std::collections::HashMap::new();
    for p in &args.seed_prior {
        for (k, v) in read_seed_prior(p).map_err(Error::illegal_argument)? {
            let e = old.entry(k).or_insert(fredbear::seeds::OldCounts { n: 0.0, s: 0.0, group: v.group });
            e.n += v.n;
            e.s += v.s;
        }
    }
    let seed_stats = std::rc::Rc::new(std::cell::RefCell::new(SeedStats::new(args.seed_decay)));
    let trust_log = if args.seeds == SeedPolicy::TsTrust { Some(File::create(args.out.join("trust.jsonl"))?) } else { None };
    let scheduler = SeedScheduler::new(
        SeedConfig {
            policy: args.seeds,
            a0: args.seed_a0,
            b0: args.seed_b0,
            cap: args.seed_cap,
            old,
            trust_a: args.trust_a,
            trust_b: args.trust_b,
            cost: args.seed_cost,
            trust_mode: args.trust_mode,
        },
        seed_stats.clone(),
        args.seed,
        trust_log,
    );

    #[cfg(harness)]
    if args.mem_limit_mb > 0 && unsafe { fredbear_set_mem_limit(args.mem_limit_mb as std::ffi::c_ulong) } != 0 {
        return Err(Error::illegal_argument("setrlimit(RLIMIT_AS) failed"));
    }
    if args.recover {
        RECOVER_MS.store(args.timeout_ms as u32, std::sync::atomic::Ordering::Relaxed);
    }
    let (target, map): (fn(&[u8]) -> ExitKind, _) = match args.target.as_str() {
        "toy-v1" => (|d| { toy::run(d, 1); ExitKind::Ok }, unsafe {
            StdMapObserver::from_mut_ptr("edges", (&raw mut toy::MAP).cast::<u8>(), toy::MAP_SIZE)
        }),
        "toy-v2" => (|d| { toy::run(d, 2); ExitKind::Ok }, unsafe {
            StdMapObserver::from_mut_ptr("edges", (&raw mut toy::MAP).cast::<u8>(), toy::MAP_SIZE)
        }),
        _ => (run_harness, unsafe { libafl_targets::std_edges_map_observer("edges") }),
    };
    // Track covered indexes per entry: the minimizer scheduler needs them.
    let observer = HitcountsMapObserver::new(map).track_indices();
    let mut feedback = MaxMapFeedback::new(&observer);
    let scheduler = IndexesLenTimeMinimizerScheduler::with_skip_prob(&observer, scheduler, args.seed_minimizer);
    let mut objective = CrashFeedback::new();
    let mut state = StdState::new(
        StdRand::with_seed(args.seed),
        InMemoryOnDiskCorpus::new(args.out.join("queue"))?,
        OnDiskCorpus::new(args.out.join("crashes"))?,
        &mut feedback,
        &mut objective,
    )?;
    if let Some(dict) = &args.dict {
        state.add_metadata(Tokens::from_file(dict)?);
    }
    let mut fuzzer = StdFuzzer::new(scheduler, feedback, objective);
    let mut mgr = SimpleEventManager::new(NopMonitor::new());
    let mut harness = |input: &BytesInput| target(&input.target_bytes().to_slice());
    let mut executor = InProcessExecutor::builder()
        .harness(&mut harness)
        .observers(tuple_list!(observer))
        .fuzzer(&mut fuzzer)
        .state(&mut state)
        .event_mgr(&mut mgr)
        .timeout(Duration::from_millis(if args.recover { 4 * args.timeout_ms } else { args.timeout_ms }))
        .build()?;

    if real {
        init_harness();
    }
    if args.corpus.is_empty() {
        fuzzer.add_input(&mut state, &mut executor, &mut mgr, BytesInput::new(b"FRED".to_vec()))?;
    } else {
        state.load_initial_inputs(&mut fuzzer, &mut executor, &mut mgr, &args.corpus)?;
    }

    let initial_count = state.corpus().count_all();
    let start = Instant::now();
    // Wall-clock time when fuzzing starts (after the corpus has loaded): t = 0 in coverage.csv.
    // Lets scripts/coverage.py place each new queue/ input on the same clock by its mtime.
    let epoch = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap_or_default();
    fs::write(args.out.join("start_epoch"), format!("{:.6}\n", epoch.as_secs_f64()))?;
    let cfg = PolicyConfig {
        kind: args.policy,
        batch: args.batch,
        gamma_prior: args.gamma_prior,
        gamma_data: args.gamma_data,
    };
    let mutator = FamilyMutator::new(Policy::new(cfg, priors, args.seed), File::create(args.out.join("batches.jsonl"))?, start)
        .with_seed_stats(seed_stats.clone());
    let mut stages = tuple_list!(StdMutationalStage::new(mutator));

    // The t=0 row is the inherited corpus's own coverage; only later gains count for a policy.
    let mut coverage = File::create(args.out.join("coverage.csv"))?;
    writeln!(coverage, "t,execs,corpus,edges")?;
    writeln!(coverage, "{}", coverage_row(&state, 0.0)?)?;
    // About one row per second. The iteration that crosses the deadline always writes the last row.
    let mut next_row = 1;
    while start.elapsed() < Duration::from_secs(args.secs) {
        fuzzer.fuzz_one(&mut stages, &mut executor, &mut state, &mut mgr)?;
        let now = start.elapsed();
        if now.as_secs() >= next_row {
            writeln!(coverage, "{}", coverage_row(&state, now.as_secs_f64())?)?;
            next_row = now.as_secs() + 1;
        }
    }
    write_seed_table(&args.out.join("seeds.csv"), &state, &seed_stats.borrow(), initial_count)?;
    if args.recover {
        let n = |i: usize| RECOVERED[i].load(std::sync::atomic::Ordering::Relaxed);
        std::fs::write(args.out.join("recovered.txt"), format!("timeouts {}\ncrashes {}\nooms {}\n", n(0), n(1), n(2)))?;
    }
    Ok(())
}

fn coverage_row<I, S>(state: &S, t: f64) -> Result<String, Error>
where
    S: HasExecutions + HasCorpus<I> + HasNamedMetadata,
{
    let edges = state.named_metadata::<MapFeedbackMetadata<u8>>("edges")?.num_covered_map_indexes;
    Ok(format!("{t:.1},{},{},{edges}", state.executions(), state.corpus().count()))
}
