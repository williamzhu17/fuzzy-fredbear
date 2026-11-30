#!/usr/bin/env python3
"""How well do old per-input counts predict new-version productivity? Scores each old source
(M1 old round-robin, C1 step-0 cost-ts runs, C2 pooled parallel instances) against M1 new-version round-robin: execution
concentration, inputs with successes, capture of new successes by the top 10%, Spearman; and an
exhaustion check by step-0 executions. Run from fuzzer/: python3 scripts/prior-quality.py"""
import csv, glob, random, statistics as st
def load(files):
    n, s = {}, {}
    for f in files:
        for r in csv.DictReader(open(f)):
            n[r["name"]] = n.get(r["name"], 0) + float(r["n"]); s[r["name"]] = s.get(r["name"], 0) + float(r["s"])
    return n, s
def spearman(x, y):
    def rk(v):
        o = sorted(range(len(v)), key=lambda i: v[i]); r = [0]*len(v); i = 0
        while i < len(v):
            j = i
            while j+1 < len(v) and v[o[j+1]] == v[o[i]]: j += 1
            for k in range(i, j+1): r[o[k]] = (i+j)/2
            i = j+1
        return r
    a, b = rk(x), rk(y); ma, mb = st.mean(a), st.mean(b)
    num = sum((p-ma)*(q-mb) for p, q in zip(a, b)); den = (sum((p-ma)**2 for p in a)*sum((q-mb)**2 for q in b))**.5
    return num/den
for t, c1base in (("small", "small"), ("big", "big")):
    nn, sn = load(glob.glob(f"runs/seeds/m1/{t}/new-*/seeds.csv"))      # truth: new-version round-robin
    names = [k for k in nn if nn[k] > 0]
    tot = sum(sn[k] for k in names)
    srcs = {"M1 old round-robin, 8x30 min": [load(glob.glob(f"runs/seeds/m1/{t}/old-*/seeds.csv"))]}
    for p in ("ours", "k1000", "flat"):
        srcs[f"C1 step-0 cost-ts ({p}), one 15-min run"] = [load([f]) for f in sorted(glob.glob(f"runs/seeds/c1/{p}/{c1base}/s0/L*/seeds.csv"))]
    srcs["C1 step-0 cost-ts (ours), 8 runs pooled"] = [load(glob.glob(f"runs/seeds/c1/ours/{c1base}/s0/L*/seeds.csv"))]
    # C2: each lineage's 8 parallel step-0 instances, pooled (one source per lineage).
    for exp, lab in (("c2", "C2"), ("c2long", "C2-long (1 h)")):
        c2 = sorted(glob.glob(f"runs/seeds/{exp}/{t}/s0/L*-w1/seeds.csv"))
        if c2:
            srcs[f"{lab} one instance (w1)"] = [load([f]) for f in c2]
            srcs[f"{lab} 8 parallel instances pooled"] = [load(glob.glob(f.replace("-w1/", "-w*/"))) for f in c2]
    print(f"\n=== {t}: {len(names)} inherited inputs run in M1-new; {tot:.0f} new-version successes")
    print(f"{'old source':45s} {'n=0':>6s} {'top10% exec share':>17s} {'inputs s>0':>10s} {'capture@10%':>11s} {'spearman':>8s}")
    for lab, runs in srcs.items():
        z, top, pos, cap, rho = [], [], [], [], []
        for no, so in runs:
            ns = [no.get(k, 0) for k in names]; ss = [so.get(k, 0) for k in names]
            z.append(sum(1 for v in ns if v == 0)/len(ns))
            srt = sorted(ns, reverse=True); top.append(sum(srt[:len(ns)//10])/max(sum(ns), 1))
            pos.append(sum(1 for v in ss if v > 0))
            random.seed(0); score = [(s+0.5)/(n+5000) + random.random()*1e-12 for n, s in zip(ns, ss)]
            o = sorted(range(len(names)), key=lambda i: -score[i])[:len(names)//10]
            cap.append(sum(sn[names[i]] for i in o)/tot)
            rho.append(spearman(score, [(sn[k]+0.5)/(nn[k]+5000) for k in names]))
        print(f"{lab:45s} {st.mean(z):6.0%} {st.mean(top):17.0%} {st.mean(pos):10.0f} {st.mean(cap):11.2f} {st.mean(rho):8.2f}")
    # exhaustion: one C1 step-0 run per lineage (ours), binned by its executions of the input
    print("  exhaustion, C1 step-0 (ours) vs M1-new round-robin, by step-0 executions of the input:")
    bins = [(0, 0), (1, 999), (1000, 9999), (10000, 99999), (100000, 1e12)]
    agg = {b: [0, 0, 0, 0, 0] for b in bins}
    for no, so in srcs["C1 step-0 cost-ts (ours), one 15-min run"]:
        for k in names:
            v = no.get(k, 0)
            for b in bins:
                if b[0] <= v <= b[1]:
                    a = agg[b]; a[0] += 1; a[1] += v; a[2] += so.get(k, 0); a[3] += nn[k]; a[4] += sn[k]
    for b, a in agg.items():
        if a[0]:
            r0 = a[2]/a[1] if a[1] else float("nan")
            print(f"    step-0 n in [{b[0]:.0f}, {b[1]:.0g}]: {a[0]/8:7.0f} inputs/run  step-0 rate {r0:.2e}  new round-robin rate {a[4]/a[3]:.2e}")
