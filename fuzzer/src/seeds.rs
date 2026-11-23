//! Seed (corpus entry) scheduling: which input the fuzzer mutates next.
//!
//! `SeedStats` counts, per corpus entry, how many executions used it as the parent (n) and how
//! many of those were added to the corpus (s). `FamilyMutator` fills it in; `SeedScheduler` reads
//! it. Policies (`--seeds`):
//!   queue        LibAFL's QueueScheduler order: round-robin over enabled entries, new ones last
//!   ts           Thompson sampling, every entry starts from the population prior Beta(a0, b0)
//!   ts-transfer  as ts, but an inherited entry whose file name (a content hash) appears in
//!                --seed-prior starts from its old-version counts, capped at --seed-cap executions
//!   ts-trust     as ts-transfer, but each entry's old counts are trusted only with a probability
//!                learned online per group of entries (see `TrustModel`)
//! --trust-mode map: ts-trust uses old counts iff P(valid) > 0.5 (no per-entry sampling).
//! --seed-cost ranks by sampled successes per second (time between picks is charged to the entry).
//! --seed-decay fades an entry's evidence (old and new) over its own executions.
//! At the end of a run `write_seed_table` writes seeds.csv with every entry's counts and parent.

use std::cell::RefCell;
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufRead, BufReader, Write};
use std::path::Path;
use std::rc::Rc;
use std::time::Instant;

use libafl::Error;
use libafl::corpus::{Corpus, CorpusId};
use libafl::schedulers::{RemovableScheduler, Scheduler};
use libafl::state::HasCorpus;
use rand::rngs::StdRng;
use rand::{RngExt, SeedableRng};
use rand_distr::{Beta, Distribution};

use crate::trust::TrustModel;

pub struct SeedStats {
    /// Executions with this entry as the parent, indexed by CorpusId.
    pub n: Vec<f64>,
    /// Of those, executions whose input was added to the corpus.
    pub s: Vec<f64>,
    /// Discounted versions of n and s, and the weight left on the entry's old counts: each
    /// execution of an entry multiplies all three by `gamma` (then adds itself to nd, sd), so an
    /// entry's evidence reflects its recent productivity. gamma = 1 turns discounting off.
    nd: Vec<f64>,
    sd: Vec<f64>,
    m: Vec<f64>,
    gamma: f64,
}

impl Default for SeedStats {
    fn default() -> Self {
        SeedStats::new(0.0)
    }
}

impl SeedStats {
    /// `decay` = the number of an entry's own executions over which its evidence fades by a
    /// factor e (0: no decay).
    pub fn new(decay: f64) -> Self {
        let gamma = if decay > 0.0 { (-1.0 / decay).exp() } else { 1.0 };
        SeedStats { n: Vec::new(), s: Vec::new(), nd: Vec::new(), sd: Vec::new(), m: Vec::new(), gamma }
    }

    pub fn record(&mut self, id: CorpusId, success: bool) {
        let i = id.0;
        if self.n.len() <= i {
            self.n.resize(i + 1, 0.0);
            self.s.resize(i + 1, 0.0);
            self.nd.resize(i + 1, 0.0);
            self.sd.resize(i + 1, 0.0);
            self.m.resize(i + 1, 1.0);
        }
        let x = success as u8 as f64;
        self.n[i] += 1.0;
        self.s[i] += x;
        self.nd[i] = self.gamma * self.nd[i] + 1.0;
        self.sd[i] = self.gamma * self.sd[i] + x;
        self.m[i] *= self.gamma;
    }

    /// (discounted n, discounted s, weight left on the old counts).
    pub fn discounted(&self, id: CorpusId) -> (f64, f64, f64) {
        match self.nd.get(id.0) {
            Some(&nd) => (nd, self.sd[id.0], self.m[id.0]),
            None => (0.0, 0.0, 1.0),
        }
    }
    pub fn get(&self, id: CorpusId) -> (f64, f64) {
        (self.n.get(id.0).copied().unwrap_or(0.0), self.s.get(id.0).copied().unwrap_or(0.0))
    }
}

pub type SharedStats = Rc<RefCell<SeedStats>>;

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decay_fades_old_evidence() {
        let mut st = SeedStats::new(0.0);
        st.record(CorpusId(0), true);
        st.record(CorpusId(0), false);
        assert_eq!(st.discounted(CorpusId(0)), (2.0, 1.0, 1.0));
        let mut st = SeedStats::new(100.0);
        for _ in 0..100 {
            st.record(CorpusId(3), false);
        }
        let (nd, sd, m) = st.discounted(CorpusId(3));
        assert!((m - (-1.0f64).exp()).abs() < 1e-9);
        assert!(nd < 100.0 && nd > 60.0 && sd == 0.0);
        assert_eq!(st.get(CorpusId(3)), (100.0, 0.0));
        assert_eq!(st.discounted(CorpusId(9)), (0.0, 0.0, 1.0));
    }
}

/// How ts-trust turns P(valid) into a decision per entry.
#[derive(Clone, Copy, Debug, PartialEq, Eq, clap::ValueEnum)]
pub enum TrustMode {
    /// Thompson: sample rho per group, then z_i ~ Bernoulli(P(valid | rho, data)) per entry.
    Sample,
    /// Use an entry's old counts iff P(valid | posterior-mean rho, data) > 0.5.
    Map,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, clap::ValueEnum)]
pub enum SeedPolicy {
    Queue,
    Ts,
    TsTransfer,
    TsTrust,
}

/// Old-version counts for one input, from a seeds.csv-style file.
#[derive(Clone, Copy, Debug)]
pub struct OldCounts {
    pub n: f64,
    pub s: f64,
    pub group: usize,
}

/// Read `name,n,s[,group]` lines (header first). Rows with the same name are summed, so the
/// seeds.csv files of several old-version runs can simply be concatenated.
pub fn read_seed_prior(path: &Path) -> Result<HashMap<String, OldCounts>, String> {
    let file = File::open(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut lines = BufReader::new(file).lines();
    let header = lines.next().ok_or("empty seed prior")?.map_err(|e| e.to_string())?;
    let cols: Vec<&str> = header.split(',').collect();
    let col = |name: &str| cols.iter().position(|c| *c == name);
    let (cn, cnn, cs) = (col("name").ok_or("no name column")?, col("n").ok_or("no n column")?, col("s").ok_or("no s column")?);
    let cg = col("group");
    let mut out: HashMap<String, OldCounts> = HashMap::new();
    for line in lines {
        let line = line.map_err(|e| e.to_string())?;
        let f: Vec<&str> = line.split(',').collect();
        if f.len() < cols.len() || f[cn] == "name" {
            continue;
        }
        let parse = |i: usize| f[i].parse::<f64>().map_err(|e| format!("{line}: {e}"));
        let (n, s) = (parse(cnn)?, parse(cs)?);
        let group = match cg {
            Some(i) => f[i].parse::<usize>().map_err(|e| format!("{line}: {e}"))?,
            None => 0,
        };
        let e = out.entry(f[cn].to_string()).or_insert(OldCounts { n: 0.0, s: 0.0, group });
        e.n += n;
        e.s += s;
    }
    Ok(out)
}

pub struct SeedConfig {
    pub policy: SeedPolicy,
    /// Population prior Beta(a0, b0) for entries with no usable old counts.
    pub a0: f64,
    pub b0: f64,
    /// Most executions an entry's old counts are worth.
    pub cap: f64,
    pub old: HashMap<String, OldCounts>,
    pub trust_a: f64,
    pub trust_b: f64,
    /// Rank entries by sampled successes per second instead of per execution.
    pub cost: bool,
    pub trust_mode: TrustMode,
}

pub struct SeedScheduler {
    cfg: SeedConfig,
    stats: SharedStats,
    rng: StdRng,
    /// Per CorpusId: the old counts matched by file name (None: no old counts).
    old: Vec<Option<OldCounts>>,
    matched: Vec<bool>,
    trust: TrustModel,
    /// Selections so far (for the trust model's update schedule).
    picks: u64,
    trust_log: Option<File>,
    /// The entry picked last and when: the time until the next pick is charged to it.
    last: Option<(CorpusId, Instant)>,
    /// Seconds spent fuzzing each entry (its mutational stages), indexed by CorpusId.
    secs: Vec<f64>,
}

impl SeedScheduler {
    pub fn new(cfg: SeedConfig, stats: SharedStats, seed: u64, trust_log: Option<File>) -> Self {
        let groups = cfg.old.values().map(|o| o.group + 1).max().unwrap_or(1);
        let trust = TrustModel::new(groups, cfg.trust_a, cfg.trust_b, cfg.a0, cfg.b0, cfg.cap);
        SeedScheduler {
            cfg,
            stats,
            rng: StdRng::seed_from_u64(seed ^ 0x5eed),
            old: Vec::new(),
            matched: Vec::new(),
            trust,
            picks: 0,
            trust_log,
            last: None,
            secs: Vec::new(),
        }
    }

    /// Look up (once) the old counts for an entry by its file name.
    fn old_for<I, S: HasCorpus<I>>(&mut self, state: &S, id: CorpusId) -> Option<OldCounts> {
        let i = id.0;
        if self.matched.len() <= i {
            self.matched.resize(i + 1, false);
            self.old.resize(i + 1, None);
        }
        if !self.matched[i] {
            self.matched[i] = true;
            if let Ok(tc) = state.corpus().get_from_all(id) {
                if let Some(name) = tc.borrow().filename() {
                    self.old[i] = self.cfg.old.get(name).copied();
                }
            }
        }
        self.old[i]
    }

    fn sample_beta(&mut self, a: f64, b: f64) -> f64 {
        Beta::new(a.max(1e-9), b.max(1e-9)).map(|d| d.sample(&mut self.rng)).unwrap_or(0.0)
    }
}

impl<I, S> RemovableScheduler<I, S> for SeedScheduler {}

impl<I, S> Scheduler<I, S> for SeedScheduler
where
    S: HasCorpus<I>,
{
    fn on_add(&mut self, state: &mut S, id: CorpusId) -> Result<(), Error> {
        let current = *state.corpus().current();
        state.corpus().get(id)?.borrow_mut().set_parent_id_optional(current);
        Ok(())
    }

    fn next(&mut self, state: &mut S) -> Result<CorpusId, Error> {
        if state.corpus().count() == 0 {
            return Err(Error::empty("No entries in corpus"));
        }
        let now = Instant::now();
        if let Some((prev, t0)) = self.last.take() {
            if self.secs.len() <= prev.0 {
                self.secs.resize(prev.0 + 1, 0.0);
            }
            self.secs[prev.0] += now.duration_since(t0).as_secs_f64();
        }
        // --seed-cost: seconds per execution, per entry, shrunk toward the mean over all entries
        // with K executions' worth of the mean (so a new entry is assumed average).
        const K: f64 = 200.0;
        let mean_cost = if self.cfg.cost {
            let st = self.stats.borrow();
            let (t, n) = (self.secs.iter().sum::<f64>(), st.n.iter().sum::<f64>());
            if n > 0.0 && t > 0.0 { t / n } else { 1e-3 }
        } else {
            1.0
        };
        let id = match self.cfg.policy {
            SeedPolicy::Queue => state
                .corpus()
                .current()
                .and_then(|id| state.corpus().next(id))
                .unwrap_or_else(|| state.corpus().first().unwrap()),
            policy => {
                if policy == SeedPolicy::TsTrust {
                    self.picks += 1;
                    if self.picks % 64 == 1 {
                        let ids: Vec<CorpusId> = state.corpus().ids().collect();
                        let entries: Vec<(OldCounts, f64, f64)> = ids
                            .iter()
                            .filter_map(|&id| {
                                let o = self.old_for(state, id)?;
                                // With --seed-decay the trust model sees the same faded evidence
                                // as the sampler (old counts scaled by m, discounted new counts).
                                let (nd, sd, m) = self.stats.borrow().discounted(id);
                                Some((OldCounts { n: m * o.n, s: m * o.s, group: o.group }, nd, sd))
                            })
                            .collect();
                        self.trust.update(&entries);
                        if let Some(log) = self.trust_log.as_mut() {
                            writeln!(log, "{}", self.trust.log_line(self.picks)).ok();
                        }
                    }
                }
                let ids: Vec<CorpusId> = state.corpus().ids().collect();
                let rho: Vec<f64> = if policy == SeedPolicy::TsTrust {
                    match self.cfg.trust_mode {
                        TrustMode::Sample => (0..self.trust.groups()).map(|g| self.trust.sample_rho(g, &mut self.rng)).collect(),
                        TrustMode::Map => (0..self.trust.groups()).map(|g| self.trust.mean_rho(g)).collect(),
                    }
                } else {
                    Vec::new()
                };
                let (mut best, mut best_v) = (ids[0], f64::NEG_INFINITY);
                for id in ids {
                    let (nd, sd, m) = self.stats.borrow().discounted(id);
                    let old = if policy == SeedPolicy::Ts { None } else { self.old_for(state, id) };
                    let (mut a, mut b) = (self.cfg.a0, self.cfg.b0);
                    if let Some(o) = old {
                        let use_old = match policy {
                            SeedPolicy::TsTransfer => true,
                            _ => {
                                // ts-trust: draw whether this entry's old counts still hold, given
                                // its group's sampled trust and its own new-version evidence.
                                let faded = OldCounts { n: m * o.n, s: m * o.s, group: o.group };
                                let p = self.trust.p_valid(rho[o.group], &faded, nd, sd);
                                match self.cfg.trust_mode {
                                    TrustMode::Sample => self.rng.random::<f64>() < p,
                                    TrustMode::Map => p > 0.5,
                                }
                            }
                        };
                        if use_old && o.n > 0.0 {
                            let w = m * o.n.min(self.cfg.cap);
                            let p = o.s / o.n;
                            a += w * p;
                            b += w * (1.0 - p);
                        }
                    }
                    let mut v = self.sample_beta(a + sd, b + (nd - sd).max(0.0));
                    if self.cfg.cost {
                        let n_raw = self.stats.borrow().get(id).0;
                        let t = self.secs.get(id.0).copied().unwrap_or(0.0);
                        v /= (t + K * mean_cost) / (n_raw + K);
                    }
                    if v > best_v {
                        best_v = v;
                        best = id;
                    }
                }
                best
            }
        };
        <Self as Scheduler<I, S>>::set_current_scheduled(self, state, Some(id))?;
        self.last = Some((id, Instant::now()));
        Ok(id)
    }

    fn set_current_scheduled(&mut self, state: &mut S, next_id: Option<CorpusId>) -> Result<(), Error> {
        *state.corpus_mut().current_mut() = next_id;
        Ok(())
    }
}

/// seeds.csv: one row per corpus entry (enabled or not) with its counts in this run.
/// `initial` = 1 for entries loaded before fuzzing started (ids below `initial_count`).
pub fn write_seed_table<I, S: HasCorpus<I>>(
    path: &Path,
    state: &S,
    stats: &SeedStats,
    initial_count: usize,
) -> Result<(), Error> {
    let mut f = std::io::BufWriter::new(File::create(path)?);
    writeln!(f, "name,initial,enabled,n,s,parent")?;
    let corpus = state.corpus();
    for k in 0..corpus.count_all() {
        let id = corpus.nth_from_all(k);
        let tc = corpus.get_from_all(id)?.borrow();
        let name = tc.filename().clone().unwrap_or_default();
        let parent = tc
            .parent_id()
            .and_then(|p| corpus.get_from_all(p).ok().and_then(|t| t.borrow().filename().clone()))
            .unwrap_or_default();
        let (n, s) = stats.get(id);
        writeln!(f, "{name},{},{},{n},{s},{parent}", (id.0 < initial_count) as u8, (!tc.disabled()) as u8)?;
    }
    Ok(())
}
