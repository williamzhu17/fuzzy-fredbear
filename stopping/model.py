"""Bayesian discovery-curve model for when to stop a fuzzing campaign.

Model (Poisson-gamma species model)
-----------------------------------
Each release has R undiscovered-but-reachable edges; each has its own per-second discovery rate
drawn from Gamma(alpha, 1/beta). The expected number found by time t is then

    E[G(t)] = R * F(t),   F(t; alpha, beta) = 1 - (1 + t / beta) ** (-alpha)

which is heavy-tailed (each further edge costs more time). Edges found in second j are modelled as
Poisson(R * dF_j). Edges arrive in clumps (one input can add several), so the likelihood is
tempered by an overdispersion factor phi (quasi-Poisson / compound Poisson): counts y and
exposures F are both divided by phi.

Belief: a grid over the shape (alpha, beta); given the shape, R has a conjugate Gamma posterior,
so R is integrated out exactly. The prior on R given the shape is set through the gain over the
horizon, G_H = R * F(H): G_H ~ Gamma(k, theta) implies R ~ Gamma(k, rate = F(H) / theta).
"""
import numpy as np
from scipy.special import gammaln, xlog1py

import os
_G = float(os.environ.get("STOP_GRID", "1"))   # grid resolution multiplier (sensitivity runs)
ALPHAS = np.logspace(-2, 1, int(round(24 * _G)) + 1)
BETAS = np.logspace(-0.5, 5, int(round(33 * _G)) + 1)
A_, B_ = np.meshgrid(ALPHAS, BETAS, indexing="ij")
A_, B_ = A_.ravel(), B_.ravel()
S = A_.size
TMAX = 3600
_t = np.arange(TMAX + 1, dtype=float)
F = 1.0 - (1.0 + _t[None, :] / B_[:, None]) ** (-A_[:, None])          # S x (TMAX+1)
LOGDF = np.log(np.maximum(np.diff(F, axis=1), 1e-300))                 # S x TMAX; second j -> col j-1


def increments(g):
    y = np.diff(g.astype(float))
    return np.maximum(y, 0.0)   # edge counts never fall; guard against resampling artifacts


def overdispersion(curves, skip=10):
    """phi = E[y^2]/E[y] over 1-second bins: the mean clump size seen by a discovery (compound Poisson).

    The first `skip` seconds are left out: runs from a seed corpus open with a burst of hundreds of
    edges that would dominate the estimate.
    """
    num = den = 0.0
    for g in curves:
        y = increments(g)[skip:]
        num += (y ** 2).sum(); den += y.sum()
    return max(num / den, 1.0) if den > 0 else 1.0


class Prior:
    """log w over the shape grid, and a Gamma(k, theta) prior on the horizon gain G_H."""

    def __init__(self, logw, k, theta, H):
        self.logw, self.k, self.theta, self.H = logw, k, theta, H

    @staticmethod
    def flat(H, mean_gain=50.0, k=0.3):
        # Vague: uniform over the shape grid; G_H with mean `mean_gain` and shape 0.3 (sd ~1.8x mean).
        return Prior(np.full(S, -np.log(S)), k, mean_gain / k, H)


class Belief:
    """Exact posterior after observing a curve up to time t (seconds)."""

    def __init__(self, prior, phi, g, t):
        H = prior.H
        y = increments(g[: t + 1]) / phi
        self.t = t
        self.phi = phi
        a0 = prior.k
        b0 = F[:, H] / prior.theta
        Y = y.sum()
        Ft = F[:, t] / phi
        nz = np.nonzero(y)[0]
        shape_ll = (LOGDF[:, nz] * y[nz]).sum(axis=1) if nz.size else np.zeros(S)
        self.a = a0 + Y
        self.b = b0 + Ft
        logm = a0 * np.log(b0) - gammaln(a0) + gammaln(self.a) - self.a * np.log(self.b) + shape_ll
        lw = prior.logw + logm
        lw -= lw.max()
        w = np.exp(lw)
        self.w = w / w.sum()

    def expected_gain(self, u):
        """E[G(u) - G(t)] for an array of future times u (seconds) under the posterior."""
        u = np.asarray(u)
        ER = self.a / self.b                                 # posterior mean of R, in edges
        return (self.w * ER) @ (F[:, u] - F[:, [self.t]])


def lookahead_value(belief, lam, H, step):
    """Open-loop value of continuing: max over future decision times u of E[G(u)-G(t)] - lam (u-t)."""
    t = belief.t
    if t >= H:
        return 0.0
    u = np.arange(t + step, H + 1, step)
    if u.size == 0 or u[-1] != H:
        u = np.append(u, H)
    return float(np.max(belief.expected_gain(u) - lam * (u - t)))


def voi_value(belief, lam, H, step, zmax=40):
    """Closed-loop for one block: continue one block, observe its count, then act open-loop.

    Q = E_z[ phi*z + V_ol(t+step, belief | z) ] - lam*step, where z = y/phi is the block's
    effective count, negative binomial given the shape. V_ol is max(0, lookahead_value).
    """
    t = belief.t
    t2 = min(t + step, H)
    dF = (F[:, t2] - F[:, t]) / belief.phi                       # S
    a, b, w = belief.a, belief.b, belief.w
    z = np.arange(zmax + 1)
    p = np.minimum(b / (b + dF), 1.0)                           # S; dF can underflow to 0
    # NB(z; r=a, p): log pmf, S x Z
    lp = (gammaln(a[:, None] + z[None, :]) - gammaln(a[:, None]) - gammaln(z[None, :] + 1)
          + a[:, None] * np.log(p[:, None]) + xlog1py(z[None, :], -p[:, None]))
    joint = w[:, None] * np.exp(lp)                              # S x Z
    pz = joint.sum(axis=0)
    total = pz.sum()
    q = 0.0
    u = np.arange(t2 + step, H + 1, step)
    if u.size and u[-1] != H:
        u = np.append(u, H)
    Fu = F[:, u] - F[:, [t2]] if u.size else None
    for zi in range(zmax + 1):
        if pz[zi] < 1e-9:
            continue
        w2 = joint[:, zi] / pz[zi]
        ER = (a + zi) / (b + dF)
        v = 0.0
        if u.size:
            v = max(0.0, float(np.max((w2 * ER) @ Fu - lam * (u - t2))))
        q += pz[zi] * (belief.phi * zi + v)
    q /= total
    return q - lam * (t2 - t)


def fit_shape_posterior(g, H, phi):
    """Posterior over the shape grid for a whole finished run, under a flat prior (for building priors)."""
    pr = Prior.flat(H, mean_gain=max(float(g[H]), 1.0), k=0.3)
    return Belief(pr, phi, g, H)


def cross_version_prior(prev_curves, H, phi, eps=0.1, inflate=2.0, hier=None):
    """Prior from earlier releases' finished runs.

    Shape: the average of their shape posteriors, mixed with eps of uniform.
    G_H: Gamma moment-matched to their gains at H, with the variance inflated by `inflate`
    (releases differ more than runs within a release).

    hier=(mu, sigma): hierarchical release-to-release model instead. The next release's gain is
    the previous mean times r, log r ~ N(mu, sigma^2), with mu and sigma learned from other
    experiments' transitions. G_H then gets a Gamma prior with mean m * exp(mu + sigma^2 / 2) and
    the lognormal's coefficient of variation (k = 1 / (exp(sigma^2) - 1)), plus the previous
    release's own spread.
    """
    ws = []
    gains = []
    for g in prev_curves:
        h = min(H, len(g) - 1)
        b = fit_shape_posterior(g, h, phi)
        ws.append(b.w)
        gains.append(float(g[h]) * (1.0 if h == H else _scale(b, h, H)))
    w = (1 - eps) * np.mean(ws, axis=0) + eps / S
    m = max(np.mean(gains), 0.5)
    if hier is not None:
        mu, sig = hier
        mean = m * np.exp(mu + sig * sig / 2)
        cv2 = np.exp(sig * sig) - 1 + np.var(gains) / (m * m)
        k = 1.0 / cv2
        return Prior(np.log(w), k, mean / k, H)
    v = max(np.var(gains), m) * inflate
    k = m * m / v
    return Prior(np.log(w), k, m / k, H)


def _scale(belief, h, H):
    num = belief.w @ (F[:, H] / F[:, h])
    return float(num)
