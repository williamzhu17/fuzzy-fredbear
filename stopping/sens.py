"""Sensitivity table: does the ranking of stopping policies survive changes to the model's knobs?

Usage: python sens.py <label>=<results dir> ...   (writes nothing; prints a markdown table)
For each run: pooled regret (all test runs) at 30 and 120 CPU-s per edge for the main policies, and
the robustness summary over (group x cost) cells with the base groups excluded.
"""
import sys
import numpy as np
from summarize import load, table, robustness, paired, group

POLS = ["full", "fixed-tuned", "plateau-tuned", "rate-tuned", "prior-plan", "bayes-flat-myopic",
        "bayes-flat-voi", "bayes-xv-myopic", "bayes-xv-voi"]


def main():
    head = ("| Config | regret @30 s: xv-voi / fixed-tuned / flat-voi | regret @120 s: xv-voi / fixed / flat-voi "
            "| xv-voi − flat-voi @30 s [95% CI] | robustness xv-voi: mean / worst | best other worst-cell "
            "| xv-voi rank (mean excess) |")
    lines = [head, "|---|---|---|---|---|---|---|"]
    for arg in sys.argv[1:]:
        label, d = arg.split("=", 1)
        rows = [r for r in load(d) if "/base" not in r["family"]]
        allk = lambda r: "all"
        cell = table(rows, allk)
        reg = lambda v, p: np.mean([x[0] for x in cell[("all", v)][p]])
        pr = paired(rows, "bayes-xv-voi", "bayes-flat-voi", allk)[("all", 30)]
        rob = robustness(rows, POLS, lambda r: group(r["family"]))
        others = {p: v for p, v in rob.items() if p != "bayes-xv-voi"}
        bo = min(others, key=lambda p: others[p][1])
        rank = 1 + sum(1 for p in others if others[p][0] < rob["bayes-xv-voi"][0])
        lines.append(
            f"| {label} | {reg(30, 'bayes-xv-voi'):.1f} / {reg(30, 'fixed-tuned'):.1f} / {reg(30, 'bayes-flat-voi'):.1f} "
            f"| {reg(120, 'bayes-xv-voi'):.1f} / {reg(120, 'fixed-tuned'):.1f} / {reg(120, 'bayes-flat-voi'):.1f} "
            f"| {pr[0]:+.1f} [{pr[1]:+.1f}, {pr[2]:+.1f}] "
            f"| {rob['bayes-xv-voi'][0]:.1f} / {rob['bayes-xv-voi'][1]:.1f} "
            f"| {others[bo][1]:.1f} ({bo}) | {rank} of {len(rob)} |")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
