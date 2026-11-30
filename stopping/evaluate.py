"""Replay evaluation of stopping policies on logged coverage curves.

Stopping does not change what a campaign finds before the stop, so a policy's result on a logged
run is exactly that run truncated at the policy's stopping time. Every policy is scored on the
same runs, with no counterfactual estimation.

Protocol. A test episode is a run at release step k >= 1 of a family. Everything a policy may use
from the past comes from that family's runs at step k-1 (the previous release): the knobs of the
baselines are tuned on them, and the cross-version prior is built from them. The overdispersion phi
is also estimated from them (and given to the flat-prior Bayes policies too, so that the only
difference between flat and cross-version Bayes is the prior).

Reward of stopping at tau: G(tau) - lam * tau, with G the edges gained over the inherited corpus
and lam in edges per CPU-second (1/lam = CPU-seconds one new edge is worth). Decisions every
STEP seconds, minimum run STEP seconds, horizon H (the logged run length).

Usage: python evaluate.py [--out results] [--families REGEX] [--prior-steps last|all]
"""
import argparse, json, os, re, sys, time
from collections import defaultdict
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from data import load
import model as M

STEP = 10
VALUES = [10, 30, 60, 120, 300, 900]            # CPU-seconds per edge; lam = 1 / value
PLATEAU_M = [30, 60, 120, 240, 480, 900]
RATE_W = [30, 60, 120, 300, 600]


def dgrid(H):
    return np.arange(STEP, H + 1, STEP)


# ---------- simple rules ----------

def stop_fixed(g, H, T):
    return min(T, H)


def stop_plateau(g, H, m):
    for t in dgrid(H):
        if t >= m and g[t] == g[t - m]:
            return t
    return H


def stop_rate(g, H, w, lam):
    for t in dgrid(H):
        if t >= w and (g[t] - g[t - w]) / w < lam:
            return t
    return H


def reward(g, tau, lam):
    return g[tau] - lam * tau


def oracle(g, H, lam):
    d = dgrid(H)
    r = g[d] - lam * d
    return int(d[np.argmax(r)])


def tune(rule, knobs, prev, lam, H):
    """Knob with the best mean reward on the previous release's runs (evaluated at horizon H)."""
    best, bk = -np.inf, knobs[0]
    for k in knobs:
        rs = []
        for g in prev:
            h = min(H, len(g) - 1)
            rs.append(reward(g, rule(g, h, k), lam))
        if np.mean(rs) > best:
            best, bk = np.mean(rs), k
    return bk


# ---------- Bayes ----------

class Path:
    """Posterior quantities at every decision time of one run, computed incrementally."""

    def __init__(self, prior, phi, g, H):
        self.H, self.phi = H, phi
        d = dgrid(H)
        self.d = d
        y = M.increments(g[: H + 1]) / phi               # y[j-1] = edges in second j
        a0, b0 = prior.k, M.F[:, H] / prior.theta
        # cumulative shape log-likelihood at each decision time
        nz = np.nonzero(y)[0]
        contrib = M.LOGDF[:, nz] * y[nz]                   # S x nnz
        cum = np.zeros((M.S, d.size))
        if nz.size:
            pos = np.searchsorted(d, nz + 1, side="left")  # second nz+1 belongs to first d >= nz+1
            # accumulate per decision bucket, then cumsum
            buckets = np.zeros((M.S, d.size))
            np.add.at(buckets.T, pos, contrib.T)
            cum = np.cumsum(buckets, axis=1)
        Y = np.concatenate([[0.0], np.cumsum(y)])[d]       # sum of y up to second t
        self.a = a0 + Y                                    # D
        self.b = b0[:, None] + M.F[:, d] / phi             # S x D
        logm = (a0 * np.log(b0)[:, None] - M.gammaln(a0) + M.gammaln(self.a)[None, :]
                - self.a[None, :] * np.log(self.b) + cum)
        lw = prior.logw[:, None] + logm
        lw -= lw.max(axis=0, keepdims=True)
        w = np.exp(lw)
        self.w = w / w.sum(axis=0, keepdims=True)          # S x D
        self.ER = self.a[None, :] / self.b                 # S x D, posterior mean of R per shape

    def belief(self, i):
        b = M.Belief.__new__(M.Belief)
        b.t, b.phi = int(self.d[i]), self.phi
        b.a, b.b, b.w = np.full(M.S, self.a[i]), self.b[:, i], self.w[:, i]
        return b

    def future_gain(self, i):
        """E[G(u) - G(t)] for u = later decision times (and H)."""
        t = self.d[i]
        u = self.d[i + 1:]
        if u.size == 0:
            return u, np.zeros(0)
        coef = self.w[:, i] * self.ER[:, i]
        return u, coef @ (M.F[:, u] - M.F[:, [t]])


def bayes_stops(path, lams, voi=False):
    """Stopping times for myopic, open-loop lookahead and (optionally) one-block closed-loop VOI."""
    H = path.H
    D = path.d.size
    out = {"myopic": [H] * len(lams), "lookahead": [H] * len(lams)}
    if voi:
        out["voi"] = [H] * len(lams)
    done = {k: [False] * len(lams) for k in out}
    for i in range(D - 1):
        t = path.d[i]
        u, eg = path.future_gain(i)
        for j, lam in enumerate(lams):
            if not done["myopic"][j] and eg[0] <= lam * (u[0] - t):
                out["myopic"][j], done["myopic"][j] = int(t), True
            la = np.max(eg - lam * (u - t))
            if not done["lookahead"][j] and la <= 0:
                out["lookahead"][j], done["lookahead"][j] = int(t), True
            if voi and not done["voi"][j] and la <= 0:
                q = M.voi_value(path.belief(i), lam, H, STEP)
                assert np.isfinite(q), (t, lam)
                if q <= 0:
                    out["voi"][j], done["voi"][j] = int(t), True
        if all(all(v) for v in done.values()):
            break
    return out


def prior_plan(prior, phi, H, lams):
    """Plan a fixed budget before the run from the prior alone (open-loop, no in-run data)."""
    d = dgrid(H)
    coef = np.exp(prior.logw) * (prior.k * prior.theta / M.F[:, H])
    eg = coef @ M.F[:, d]
    return [int(d[np.argmax(eg - lam * d)]) for lam in lams]


# ---------- driver ----------

def group_of(fam):
    return re.sub(r"/(ours|flat|k1000)$", "", fam)


def transitions(meta, curves, keep):
    """(group, log ratio of mean gain) for every release-to-release transition, at a common horizon."""
    d = defaultdict(lambda: defaultdict(list))
    for i in keep:
        d[meta[i]["family"]][meta[i]["step"]].append(curves[i])
    out = []
    for fam in d:
        st = sorted(d[fam])
        for a, b in zip(st, st[1:]):
            H = min(len(g) for g in d[fam][a] + d[fam][b]) - 1
            ma = np.mean([g[H] for g in d[fam][a]]); mb = np.mean([g[H] for g in d[fam][b]])
            out.append((group_of(fam), float(np.log(max(mb, 0.5) / max(ma, 0.5)))))
    return out

def transitions_full(meta, curves, keep):
    """(group, family, step b, log ratio of mean gain from step b-1 to b), at a common horizon."""
    d = defaultdict(lambda: defaultdict(list))
    for i in keep:
        d[meta[i]["family"]][meta[i]["step"]].append(curves[i])
    out = []
    for fam in d:
        st = sorted(d[fam])
        for a, b in zip(st, st[1:]):
            H = min(len(g) for g in d[fam][a] + d[fam][b]) - 1
            ma = np.mean([g[H] for g in d[fam][a]]); mb = np.mean([g[H] for g in d[fam][b]])
            out.append((group_of(fam), fam, b, float(np.log(max(mb, 0.5) / max(ma, 0.5)))))
    return out


def hier_online(full, fam, k, sw_min=0.3):
    """Release-ratio prior for step k of `fam`, learned along its own chain.

    Two levels: a family's log ratios are N(mu_f, s_w^2), and mu_f ~ N(mu_0, tau^2) across families.
    mu_0, tau and s_w are estimated from other groups by method of moments (s_w from the spread
    within families that have several transitions). The family's own transitions before step k then
    update mu_f (Normal-Normal); the predictive for the next log ratio is N(mu_post, s_w^2 + v_post).
    With no earlier transitions this is N(mu_0, s_w^2 + tau^2), close to the --hier prior."""
    g = group_of(fam)
    other = defaultdict(list)
    for gname, f, b, r in full:
        if gname != g:
            other[f].append(r)
    allr = [r for rs in other.values() for r in rs]
    mu0 = float(np.mean(allr))
    within = [(r - np.mean(rs)) ** 2 for rs in other.values() if len(rs) > 1 for r in rs]
    dof = sum(len(rs) - 1 for rs in other.values() if len(rs) > 1)
    sw2 = float(np.sum(within) / dof) if dof else float(np.var(allr, ddof=1)) / 2
    sw2 = max(sw2, sw_min ** 2)    # few families have several transitions; don't trust a tiny spread
    fmeans = [np.mean(rs) for rs in other.values()]
    nbar = np.mean([len(rs) for rs in other.values()])
    tau2 = max(float(np.var(fmeans, ddof=1)) - sw2 / nbar, 0.05)
    own = [r for gname, f, b, r in full if f == fam and b < k]
    v = 1.0 / (1.0 / tau2 + len(own) / sw2)
    m = v * (mu0 / tau2 + sum(own) / sw2)
    return m, float(np.sqrt(sw2 + v))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results")
    ap.add_argument("--families", default=".")
    ap.add_argument("--prior-steps", default="last", choices=["last", "all"])
    ap.add_argument("--voi", action="store_true")
    ap.add_argument("--inflate", type=float, default=2.0)
    ap.add_argument("--eps", type=float, default=0.1)
    ap.add_argument("--step", type=int, default=10, help="seconds between decisions")
    ap.add_argument("--phi-scale", type=float, default=1.0, help="multiply the estimated phi")
    ap.add_argument("--hier-scale", type=float, default=1.0, help="multiply the hierarchical sigma")
    ap.add_argument("--hier-online", action="store_true",
                    help="hierarchical prior whose ratio mean is also learned along the family's own chain")
    ap.add_argument("--hier", action="store_true",
                    help="hierarchical release-to-release prior, learned leave-one-group-out")
    args = ap.parse_args()
    global STEP
    STEP = args.step

    meta, curves = load()
    keep = [i for i, m in enumerate(meta) if m["H"] in (900, 3600) and len(curves[i]) == m["H"] + 1]
    fams = defaultdict(lambda: defaultdict(list))
    for i in keep:
        if re.search(args.families, meta[i]["family"]):
            fams[meta[i]["family"]][meta[i]["step"]].append(i)

    lams = [1.0 / v for v in VALUES]
    trans = transitions(meta, curves, keep)
    full = transitions_full(meta, curves, keep)
    rows = []
    t0 = time.time()
    for fam in sorted(fams):
        steps = sorted(fams[fam])
        for k in steps:
            if k == 0:
                continue
            src = [s for s in steps if s < k] if args.prior_steps == "all" else [max(s for s in steps if s < k)]
            prev = [curves[i] for s in src for i in fams[fam][s]]
            phi = max(M.overdispersion(prev) * args.phi_scale, 1.0)
            for H in sorted({meta[i]["H"] for i in fams[fam][k]}):
                tests = [i for i in fams[fam][k] if meta[i]["H"] == H]
                prev_H = [g for g in prev if len(g) - 1 >= H] or prev
                hier = None
                if args.hier:
                    lr = [r for gname, r in trans if gname != group_of(fam)]
                    hier = (float(np.mean(lr)), args.hier_scale * float(np.std(lr, ddof=1)))
                if args.hier_online:
                    hier = hier_online(full, fam, k)
                xv = M.cross_version_prior(prev_H, H, phi, eps=args.eps, inflate=args.inflate, hier=hier)
                flat = M.Prior.flat(H, mean_gain=50.0)
                plan = prior_plan(xv, phi, H, lams)
                knobs = {}
                for j, lam in enumerate(lams):
                    hs = [min(H, len(g) - 1) for g in prev_H]
                    knobs[j] = dict(
                        T=tune(stop_fixed, list(dgrid(H)), prev_H, lam, H),
                        m=tune(stop_plateau, PLATEAU_M, prev_H, lam, H),
                        w=tune(lambda g, h, w, lam=lam: stop_rate(g, h, w, lam), RATE_W, prev_H, lam, H))
                for i in tests:
                    g = curves[i]
                    bf = bayes_stops(Path(flat, phi, g, H), lams, voi=args.voi)
                    bx = bayes_stops(Path(xv, phi, g, H), lams, voi=args.voi)
                    for j, lam in enumerate(lams):
                        kn = knobs[j]
                        taus = {
                            "oracle": oracle(g, H, lam),
                            "full": H,
                            "fixed-tuned": stop_fixed(g, H, kn["T"]),
                            "plateau-tuned": stop_plateau(g, H, kn["m"]),
                            "rate-tuned": stop_rate(g, H, kn["w"], lam),
                            "prior-plan": plan[j],
                            "bayes-flat-myopic": bf["myopic"][j],
                            "bayes-flat-lookahead": bf["lookahead"][j],
                            "bayes-xv-myopic": bx["myopic"][j],
                            "bayes-xv-lookahead": bx["lookahead"][j],
                        }
                        if args.voi:
                            taus["bayes-flat-voi"] = bf["voi"][j]
                            taus["bayes-xv-voi"] = bx["voi"][j]
                        for pol, tau in taus.items():
                            rows.append(dict(family=fam, step=k, H=H, run=meta[i]["path"], value=VALUES[j],
                                             policy=pol, tau=int(tau), gain=int(g[tau]), gainH=int(g[H]),
                                             reward=float(reward(g, tau, lam))))
            print(f"{fam} step {k}: done ({time.time() - t0:.0f}s)", flush=True)
    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "rows.jsonl"), "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")
    json.dump(vars(args), open(os.path.join(args.out, "args.json"), "w"))
    print(f"wrote {len(rows)} rows")


if __name__ == "__main__":
    main()
