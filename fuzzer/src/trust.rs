//! Per-group trust in old-version seed statistics (the ts-trust seed policy).
//!
//! Model. Each inherited entry i, in group g(i), has a hidden z_i: valid (its productivity on the
//! new version follows its old counts) or stale (it follows the population prior).
//!   rho_g ~ Beta(trust_a, trust_b)                  fraction of valid entries in group g
//!   z_i   ~ Bernoulli(rho_g(i))
//!   theta_i | valid ~ Beta(a0 + w p_old, b0 + w (1 - p_old)),  w = min(n_old, cap)
//!   theta_i | stale ~ Beta(a0, b0)
//!   each execution with parent i succeeds with probability theta_i
//! With new-version data (s successes in n executions) the two hypotheses have Beta-Binomial
//! marginal likelihoods; r_i = L_valid / L_stale. The posterior over rho_g is kept on a grid:
//!   log p(rho | data) = log Beta(rho; trust_a, trust_b) + sum_i log(rho r_i + 1 - rho) + const
//! and P(z_i = valid | rho, data) = rho r_i / (rho r_i + 1 - rho).

use libm::lgamma;
use rand::RngExt;
use rand::rngs::StdRng;

use crate::seeds::OldCounts;

const GRID: usize = 101;

fn ln_beta(a: f64, b: f64) -> f64 {
    lgamma(a) + lgamma(b) - lgamma(a + b)
}

/// log Beta-Binomial likelihood of s successes in n trials, without the binomial coefficient
/// (it cancels in the ratio).
fn ln_bb(s: f64, n: f64, a: f64, b: f64) -> f64 {
    ln_beta(a + s, b + (n - s).max(0.0)) - ln_beta(a, b)
}

pub struct TrustModel {
    /// Grid posterior weights per group (normalised).
    post: Vec<[f64; GRID]>,
    prior: [f64; GRID],
    a0: f64,
    b0: f64,
    cap: f64,
    /// Entries seen per group in the last update.
    counts: Vec<usize>,
}

fn rho_at(k: usize) -> f64 {
    // Midpoints, so rho is never exactly 0 or 1.
    (k as f64 + 0.5) / GRID as f64
}

impl TrustModel {
    pub fn new(groups: usize, trust_a: f64, trust_b: f64, a0: f64, b0: f64, cap: f64) -> Self {
        let mut prior = [0.0; GRID];
        for (k, p) in prior.iter_mut().enumerate() {
            let r = rho_at(k);
            *p = (trust_a - 1.0) * r.ln() + (trust_b - 1.0) * (1.0 - r).ln();
        }
        let mut m = TrustModel { post: vec![[0.0; GRID]; groups.max(1)], prior, a0, b0, cap, counts: vec![0; groups.max(1)] };
        for g in 0..m.post.len() {
            m.post[g] = normalise(&m.prior);
        }
        m
    }

    pub fn groups(&self) -> usize {
        self.post.len()
    }

    /// log L_valid - log L_stale for one entry.
    pub fn log_ratio(&self, o: &OldCounts, n: f64, s: f64) -> f64 {
        if o.n <= 0.0 || n <= 0.0 {
            return 0.0;
        }
        let w = o.n.min(self.cap);
        let p = o.s / o.n;
        ln_bb(s, n, self.a0 + w * p, self.b0 + w * (1.0 - p)) - ln_bb(s, n, self.a0, self.b0)
    }

    /// Recompute every group's posterior from scratch from (old counts, new n, new s).
    pub fn update(&mut self, entries: &[(OldCounts, f64, f64)]) {
        let g_n = self.post.len();
        let mut logp: Vec<[f64; GRID]> = vec![self.prior; g_n];
        self.counts = vec![0; g_n];
        for (o, n, s) in entries {
            let g = o.group.min(g_n - 1);
            self.counts[g] += 1;
            if *n <= 0.0 {
                continue;
            }
            let lr = self.log_ratio(o, *n, *s);
            for (k, lp) in logp[g].iter_mut().enumerate() {
                let rho = rho_at(k);
                // log(rho r + 1 - rho), computed stably.
                let a = rho.ln() + lr;
                let b = (1.0 - rho).ln();
                let m = a.max(b);
                *lp += m + ((a - m).exp() + (b - m).exp()).ln();
            }
        }
        for g in 0..g_n {
            self.post[g] = normalise(&logp[g]);
        }
    }

    pub fn sample_rho(&self, g: usize, rng: &mut StdRng) -> f64 {
        let u: f64 = rng.random();
        let mut acc = 0.0;
        for k in 0..GRID {
            acc += self.post[g][k];
            if u <= acc {
                return rho_at(k);
            }
        }
        rho_at(GRID - 1)
    }

    pub fn mean_rho(&self, g: usize) -> f64 {
        (0..GRID).map(|k| self.post[g][k] * rho_at(k)).sum()
    }

    pub fn p_valid(&self, rho: f64, o: &OldCounts, n: f64, s: f64) -> f64 {
        let lr = self.log_ratio(o, n, s).clamp(-50.0, 50.0);
        let r = lr.exp();
        rho * r / (rho * r + 1.0 - rho)
    }

    pub fn log_line(&self, picks: u64) -> String {
        let groups: Vec<String> =
            (0..self.post.len()).map(|g| format!("[{},{:.4}]", self.counts[g], self.mean_rho(g))).collect();
        format!("{{\"picks\":{picks},\"groups\":[{}]}}", groups.join(","))
    }
}

fn normalise(logp: &[f64; GRID]) -> [f64; GRID] {
    let m = logp.iter().cloned().fold(f64::NEG_INFINITY, f64::max);
    let mut out = [0.0; GRID];
    let mut z = 0.0;
    for k in 0..GRID {
        out[k] = (logp[k] - m).exp();
        z += out[k];
    }
    for v in out.iter_mut() {
        *v /= z;
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use rand::SeedableRng;

    fn old(n: f64, s: f64, group: usize) -> OldCounts {
        OldCounts { n, s, group }
    }

    #[test]
    fn valid_evidence_raises_trust_and_stale_lowers_it() {
        // Old: 10 successes in 1000 (1%). Population prior mean 1e-4.
        let mut m = TrustModel::new(2, 1.0, 1.0, 1.0, 10000.0, 1000.0);
        // Group 0 keeps its 1% rate on the new version; group 1 drops to ~0.
        let mut entries = Vec::new();
        for _ in 0..30 {
            entries.push((old(1000.0, 10.0, 0), 500.0, 5.0));
            entries.push((old(1000.0, 10.0, 1), 500.0, 0.0));
        }
        m.update(&entries);
        assert!(m.mean_rho(0) > 0.8, "{}", m.mean_rho(0));
        assert!(m.mean_rho(1) < 0.2, "{}", m.mean_rho(1));
        // Per-entry validity follows.
        assert!(m.p_valid(0.5, &old(1000.0, 10.0, 0), 500.0, 5.0) > 0.9);
        // Zero successes in 500 runs is weak evidence: valid expects only ~0.5 of them.
        let weak = m.p_valid(0.5, &old(1000.0, 10.0, 0), 500.0, 0.0);
        assert!(weak > 0.2 && weak < 0.5, "{weak}");
        // Zero in 20,000 (valid expects ~20) is decisive.
        assert!(m.p_valid(0.5, &old(1000.0, 10.0, 0), 20000.0, 0.0) < 0.01);
        // No new data: p_valid is the prior rho.
        assert!((m.p_valid(0.3, &old(1000.0, 10.0, 0), 0.0, 0.0) - 0.3).abs() < 1e-9);
        let mut rng = StdRng::seed_from_u64(1);
        let draws: f64 = (0..1000).map(|_| m.sample_rho(0, &mut rng)).sum::<f64>() / 1000.0;
        assert!((draws - m.mean_rho(0)).abs() < 0.05);
    }

    #[test]
    fn no_data_leaves_prior() {
        let mut m = TrustModel::new(1, 2.0, 2.0, 1.0, 100.0, 100.0);
        m.update(&[(old(100.0, 1.0, 0), 0.0, 0.0)]);
        assert!((m.mean_rho(0) - 0.5).abs() < 0.01);
    }
}
