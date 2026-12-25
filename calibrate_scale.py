"""Reverse-engineer POINT_RATING_SCALE from a published rating forecast.

The rating model assumes a team's expected share of the points is a normal CDF
of the scaled rating gap:

    p = Phi(diff / s)

where `diff` is the rating difference between the teams, `s` is the scale we want
to recover (POINT_RATING_SCALE in rating.py), and `Phi` is the standard-normal
CDF. Inverting gives the implied z-score and the scale, one per data row:

    z = Phi_inv(p)        s = diff / z

The rating forecast table (rating difference -> projected loser score, point share,
win chance) therefore lets us back out `s`. Source of the table:
https://www.reddit.com/r/Pickleball/comments/1nuz0ij/

Only the standard library is used: statistics.NormalDist supplies both Phi (cdf)
and Phi_inv (inv_cdf, the probit / normal quantile function).
"""

from functools import lru_cache
from statistics import NormalDist

_N = NormalDist()          # standard normal, mean 0 / sd 1
Phi = _N.cdf               # p = Phi(z)
Phi_inv = _N.inv_cdf       # z = Phi_inv(p)   (probit)

WIN_SCORE = 11             # games are played to 11 (win by 2)

# Rating forecast: (rating difference, projected loser score).
# The point share and win chance columns are derived below, so we don't store
# them -- we recompute and check against the published values instead.
FORECAST_ROWS = [
    (1.803, 0), (1.169, 0), (1.007, 0), (1.005, 0),
    (0.965, 1.5), (0.957, 1.5),
    (0.784, 2.5), (0.739, 2.5), (0.733, 2.5),
    (0.647, 3.5), (0.617, 3.5),
    (0.444, 5.5), (0.405, 5.5), (0.371, 5.5),
    (0.291, 6.5), (0.272, 6.5),
    (0.248, 7.5),
    (0.177, 8.5), (0.139, 8.5),
    (0.106, 9.5), (0.020, 10.5), (0.0, 11),
]


def point_share(loser_score):
    """Winner's share of all points: winner scores 11, loser scores `loser_score`."""
    return WIN_SCORE / (WIN_SCORE + loser_score)


@lru_cache(maxsize=None)
def win_probability(p):
    """P(stronger side wins a game to 11, win by 2) if each rally is iid Bernoulli(p).

    Used only to validate that the table's point share really is the latent
    driver: feeding `p` through this should reproduce the forecast's "Chance of Winning".
    """
    @lru_cache(maxsize=None)
    def at(a, b):                       # probability stronger side wins from score a-b
        if a >= 11 and a - b >= 2:
            return 1.0
        if b >= 11 and b - a >= 2:
            return 0.0
        if a >= 10 and b >= 10:         # deuce: closed form for "win by 2 from tie"
            return p * p / (p * p + (1 - p) * (1 - p))
        return p * at(a + 1, b) + (1 - p) * at(a, b + 1)
    return at(0, 0)


def in_window(diff, limit=1.0):
    """Keep matchups within +/-`limit` of even.

    Rows outside the window here are exactly the saturated ones (loser score 0 ->
    share 1.0 -> Phi_inv(1) = +inf): right-censored, so they carry no finite
    scale information and are excluded from the fit.
    """
    return abs(diff) <= limit


def usable_rows():
    """Rows that yield a finite z: inside the window and with 0 < p < 1."""
    rows = []
    for diff, loser in FORECAST_ROWS:
        p = point_share(loser)
        if diff > 0 and in_window(diff) and 0 < p < 1:
            rows.append((diff, p, Phi_inv(p)))   # (diff, point share, z-score)
    return rows


def ternary_min(f, lo, hi, iters=200):
    """Minimize a unimodal f on [lo, hi] by ternary search; return the argmin."""
    for _ in range(iters):
        m1 = lo + (hi - lo) / 3
        m2 = hi - (hi - lo) / 3
        if f(m1) < f(m2):
            hi = m2
        else:
            lo = m1
    return (lo + hi) / 2


def fit_scale(rows):
    """Estimate `s` four independent ways; they should agree if the form is right."""
    diffs = [d for d, _, _ in rows]
    shares = [p for _, p, _ in rows]
    zs = [z for _, _, z in rows]

    # A) z-space regression through the origin: model z = diff/s, so minimizing
    #    sum (z - diff/s)^2 gives the closed form s = sum(diff^2) / sum(diff*z).
    s_z = sum(d * d for d in diffs) / sum(d * z for d, z in zip(diffs, zs))

    # B) least squares in point-share space: minimize sum (p - Phi(diff/s))^2.
    s_p = ternary_min(
        lambda s: sum((p - Phi(d / s)) ** 2 for d, p in zip(diffs, shares)),
        0.3, 2.5,
    )

    # C) least squares in projected-loser-score space (what the forecast actually prints).
    def loser_sse(s):
        total = 0.0
        for d, p in zip(diffs, shares):
            pred = Phi(d / s)
            total += (WIN_SCORE * (1 - p) / p - WIN_SCORE * (1 - pred) / pred) ** 2
        return total
    s_l = ternary_min(loser_sse, 0.3, 2.5)

    # D) robust check: median of the per-row s = diff/z.
    per_row = sorted(d / z for d, z in zip(diffs, zs))
    mid = len(per_row) // 2
    s_med = per_row[mid] if len(per_row) % 2 else (per_row[mid - 1] + per_row[mid]) / 2

    return {"z-regression": s_z, "point-share": s_p,
            "loser-score": s_l, "median per-row": s_med}


def main():
    rows = usable_rows()

    print("Per-row reverse-engineered z-score and scale")
    print(f"{'diff':>6} {'share p':>8} {'z=Phi_inv':>10} {'s=diff/z':>9}")
    for diff, p, z in rows:
        print(f"{diff:>6.3f} {p:>8.4f} {z:>10.4f} {diff / z:>9.4f}")

    fits = fit_scale(rows)
    print("\nFitted scale (in-window rows, censored rows dropped):")
    for name, value in fits.items():
        print(f"  {name:<16} s = {value:.4f}")
    recommended = sum(v for k, v in fits.items() if k != "median per-row") / 3
    print(f"  {'-> recommended':<16} s = {recommended:.3f}  (rounded: {round(recommended, 2)})")

    print("\nValidation: does point share drive the forecast's win chance (race to 11)?")
    print(f"{'share p':>8} {'race-to-11 win%':>16}")
    for p in sorted({point_share(l) for _, l in FORECAST_ROWS if 0 < point_share(l) < 1}):
        print(f"{p:>8.4f} {win_probability(p) * 100:>15.2f}%")


if __name__ == "__main__":
    main()
