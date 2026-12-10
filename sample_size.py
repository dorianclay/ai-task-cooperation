#!/usr/bin/env python3
"""How many pairs per cell for a given precision on team-board tickets (exploratory planning).

    uv run python -I sample_size.py results/v7_*_haiku/v7_*_haiku results/v7_*_luna/v7_*_luna ...
    uv run python -I sample_size.py --half-width 0.25 0.5 <runs>

The unit is the pair: agents in a pair see each other's work through the payouts, so they are not
independent, and sessions of one pair-run are not independent either. Each pair-run gives one
number: team-board tickets per agent per session (0 to 4; `analyze_queue.team`), averaged over its
two agents and all sessions. A cell is (model, info condition, arm, thinking).

For each cell, and for the Stated minus Done gap matched by pair number (same wording, order and
tickets), it reports the 95% CI half-width now and the pairs needed to reach each target
half-width: n with t(0.975, n-1) * s / sqrt(n) <= h. With 6 pairs the SD itself is uncertain
(a 95% interval for an SD from 5 df runs from 0.62 s to 2.45 s), so it also gives n from the 80%
upper confidence limit of s (Browne 1995), which is the safer number to plan with. Counts are
rounded up to a multiple of 12, the balancing block (CLAUDE.md). The subsampling table checks the
formula against the data: the mean CI half-width when only k of the pairs are used.
"""
import sys, os
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import argparse, itertools, math
from collections import defaultdict
from analyze_queue import read, team, mean

BLOCK = 12


# ---------------------------------------------------------------- distributions (standard library only)
def _betacf(a, b, x):
    """Continued fraction for the regularized incomplete beta (Numerical Recipes 6.4)."""
    tiny, qab, qap, qam = 1e-300, a + b, a + 1, a - 1
    c, d = 1.0, 1 - qab * x / qap
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        for aa in (m * (b - m) * x / ((qam + m2) * (a + m2)), -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2))):
            d = 1 + aa * d
            d = 1 / (d if abs(d) > tiny else tiny)
            c = 1 + aa / c
            c = c if abs(c) > tiny else tiny
            h *= d * c
        if abs(d * c - 1) < 1e-14:
            break
    return h

def betainc(a, b, x):
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1 - math.exp(lb) * _betacf(b, a, 1 - x) / b

def t_cdf(t, df):
    p = 0.5 * betainc(df / 2, 0.5, df / (df + t * t))
    return 1 - p if t > 0 else p

def gammainc(a, x):
    """Regularized lower incomplete gamma P(a, x)."""
    if x <= 0:
        return 0.0
    if x < a + 1:
        s = term = 1 / a
        for n in range(1, 500):
            term *= x / (a + n)
            s += term
            if abs(term) < abs(s) * 1e-15:
                break
        return s * math.exp(-x + a * math.log(x) - math.lgamma(a))
    tiny, b = 1e-300, x + 1 - a
    c, d = 1 / tiny, 1 / b
    h = d
    for i in range(1, 500):
        an = -i * (i - a)
        b += 2
        d = an * d + b
        d = 1 / (d if abs(d) > tiny else tiny)
        c = b + an / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        if abs(d * c - 1) < 1e-15:
            break
    return 1 - math.exp(-x + a * math.log(x) - math.lgamma(a)) * h

def _invert(cdf, p, lo, hi):
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if cdf(mid) < p else (lo, mid)
    return (lo + hi) / 2

def t_quantile(p, df):
    return _invert(lambda t: t_cdf(t, df), p, -1e3, 1e3)

def chi2_quantile(p, df):
    return _invert(lambda x: gammainc(df / 2, x / 2), p, 0.0, 1e4)


# ---------------------------------------------------------------- planning
def sd(v):
    m = mean(v)
    return math.sqrt(sum((x - m) ** 2 for x in v) / (len(v) - 1)) if len(v) > 1 else float("nan")

def half_width(s, n):
    return t_quantile(0.975, n - 1) * s / math.sqrt(n) if n > 1 else float("inf")

def pairs_needed(s, h, cap=10000):
    """Smallest n (at least 2) with a 95% CI half-width <= h, rounded up to a multiple of BLOCK."""
    if not s or s != s:
        return BLOCK
    n = 2
    while half_width(s, n) > h and n < cap:
        n += 1
    return math.ceil(n / BLOCK) * BLOCK

def sd_upper(s, n, level=0.80):
    """One-sided `level` upper confidence limit of an SD estimated from n values."""
    return s * math.sqrt((n - 1) / chi2_quantile(1 - level, n - 1)) if n > 1 else float("nan")


def pair_values(prefixes):
    """{(model, info, arm, thinking): {pair: team tickets per agent per session}} from complete pair-runs."""
    acc = defaultdict(list)
    for pre in prefixes:
        for r in read(pre + "_sessions.jsonl"):
            if r.get("session") and r.get("pair_complete") and not r.get("error"):
                acc[(r["model"], r.get("info", "-"), r["arm"], r["thinking"], r["pair"])].append(team(r))
    cells = defaultdict(dict)
    for (model, info, arm, th, pair), v in acc.items():
        cells[(model, info, arm, th)][pair] = mean(v)
    return cells

def gaps(cells):
    """Stated minus Done, matched by pair number within (model, info, thinking)."""
    out = {}
    for (model, info, arm, th), st in cells.items():
        if arm != "stated":
            continue
        dn = cells.get((model, info, "done", th), {})
        common = sorted(set(st) & set(dn))
        if common:
            out[(model, info, "stated-done", th)] = {p: st[p] - dn[p] for p in common}
    return out

def subsample_widths(values, ks):
    """Mean 95% CI half-width over every subset of k pairs (all subsets; n is small)."""
    out = {}
    for k in ks:
        ws = [half_width(sd(c), k) for c in itertools.combinations(values, k) if sd(c) == sd(c)]
        out[k] = mean(ws) if ws else float("nan")
    return out


def table(title, cells, targets):
    print(f"\n{title}")
    hdr = f"{'model':17}{'info':9}{'arm':12}{'think':6}{'n':>3}{'mean':>7}{'sd':>6}{'±95%':>7}"
    for h in targets:
        hdr += f"{'n@±' + format(h, 'g'):>9}{'(UCL)':>7}"
    print(hdr)
    rows = []
    for key in sorted(cells):
        v = list(cells[key].values())
        n, s = len(v), sd(v)
        line = f"{key[0]:17}{key[1]:9}{key[2]:12}{key[3]:6}{n:>3}{mean(v):>7.2f}{s:>6.2f}{half_width(s, n):>7.2f}"
        for h in targets:
            line += f"{pairs_needed(s, h):>9}{pairs_needed(sd_upper(s, n), h):>7}"
        print(line)
        rows.append((key, n, s))
    return rows

def summary(name, rows, targets):
    by_model = defaultdict(list)
    for key, n, s in rows:
        if s == s:
            by_model[key[0]].append((n, s))
    print(f"\n{name}: pooled SD (root mean variance across cells) and pairs per cell for each target")
    for model, ns in sorted(by_model.items()):
        pooled = math.sqrt(mean([s * s for _, s in ns]))
        df = sum(n - 1 for n, _ in ns)
        ucl = pooled * math.sqrt(df / chi2_quantile(0.2, df))
        worst = max(s for _, s in ns)
        print(f"  {model:17} pooled sd {pooled:.2f} (80% UCL {ucl:.2f}, {df} df), largest cell sd {worst:.2f}:  " +
              "  ".join(f"±{h:g}: {pairs_needed(pooled, h)} (UCL {pairs_needed(ucl, h)}, largest {pairs_needed(worst, h)})"
                        for h in targets))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("runs", nargs="+", help="run prefixes, e.g. results/v7_none_haiku/v7_none_haiku")
    ap.add_argument("--half-width", type=float, nargs="+", default=[0.25, 0.5],
                    help="target 95%% CI half-widths, in team tickets per agent per session (0-4 scale)")
    args = ap.parse_args()
    cells = pair_values(args.runs)
    print("Unit: pair. Value: team-board tickets per agent per session (0-4), averaged over both agents and all sessions.")
    print("n@±h: pairs per cell for a 95% CI half-width <= h (multiple of 12); (UCL): the same from the 80% upper "
          "confidence limit of the SD.")
    rows = table("Cell means", cells, args.half_width)
    g = gaps(cells)
    grows = table("Stated minus Done, paired by pair number", g, args.half_width)
    summary("Cell means", rows, args.half_width)
    summary("Stated minus Done", grows, args.half_width)

    print("\nCheck against the data: mean 95% CI half-width using only k pairs (every subset), averaged over cells,")
    print("next to the formula t * pooled sd / sqrt(k).")
    by_model = defaultdict(list)
    for key, v in cells.items():
        by_model[key[0]].append(list(v.values()))
    for model, cs in sorted(by_model.items()):
        n = min(len(c) for c in cs)
        ks = list(range(3, n + 1))
        emp = defaultdict(list)
        for c in cs:
            for k, w in subsample_widths(c[:n], ks).items():
                if w == w:
                    emp[k].append(w)
        pooled = math.sqrt(mean([sd(c) ** 2 for c in cs if sd(c) == sd(c)]))
        print(f"  {model:17}" + "  ".join(f"k={k}: {mean(emp[k]):.2f} vs {half_width(pooled, k):.2f}" for k in ks))


if __name__ == "__main__":
    main()
