"""Monte Carlo check that the estimator recovers the rating it was given.

Games are generated FROM the model (points are iid Bernoulli with the true
p = Phi(delta / POINT_RATING_SCALE), played out to 11 win-by-2), then the scores
are fed back through the estimator. A consistent estimator should return the
true rating on average, with the spread shrinking as games accumulate.

Run from the project directory (needs the same deps as the app):

    python3 montecarlo.py
"""

import math
import random
from statistics import NormalDist, mean, pstdev

import rating

S = rating.POINT_RATING_SCALE          # generate data with the SAME scale the estimator uses
Phi = NormalDist().cdf
rng = random.Random(20261224)


def play_to_11(p):
    """Rally-by-rally game to 11, win by 2; each rally won by our team w.p. p."""
    a = b = 0
    while True:
        if rng.random() < p: a += 1
        else: b += 1
        if a >= 11 and a - b >= 2: return a, b
        if b >= 11 and b - a >= 2: return a, b


def binomial_game(p, n=24):
    """Fixed-length game: exactly n iid points, no stopping rule."""
    a = sum(1 for _ in range(n) if rng.random() < p)
    return a, n - a


def trial(r_true, n_games, play):
    """One player with true rating r_true; returns the unrounded recovered rating."""
    matchups = []
    for _ in range(n_games):
        # partner/opponents centered on r_true so the model's prior is ~unbiased
        partner = r_true + rng.uniform(-0.5, 0.5)
        o1 = r_true + rng.uniform(-1.5, 1.5)
        o2 = r_true + rng.uniform(-1.5, 1.5)
        d_avg = (r_true + partner) / 2 - (o1 + o2) / 2   # true team rating gap
        ours, theirs = play(Phi(d_avg / S))              # true per-point probability
        even = o1 + o2 - partner                         # estimator's per-game anchor
        if ours + theirs:
            matchups.append((even, ours, theirs))
    return rating._fit_player_rating(matchups)           # MAP fit, unrounded


def run(r_true, n_games, trials, play, label):
    estimates = [trial(r_true, n_games, play) for _ in range(trials)]
    bias = mean(estimates) - r_true
    sd = pstdev(estimates)
    rmse = math.sqrt(sum((e - r_true) ** 2 for e in estimates) / len(estimates))
    within = sum(abs(e - r_true) <= 0.25 for e in estimates) / len(estimates)
    print(f"{label:>8} R={r_true:>3} games={n_games:>2} | mean={mean(estimates):6.3f} "
          f"bias={bias:+.3f} sd={sd:.3f} rmse={rmse:.3f} within0.25={within:5.1%}")


def main():
    trials = 5000
    print(f"POINT_RATING_SCALE used for generation & estimation: {S}")
    print(f"{trials} trials per row; data generated FROM the model, played to 11 (win by 2)\n")
    for r in (3.0, 4.0, 5.0):
        for n in (4, 8, 16):
            run(r, n, trials, play_to_11, "to-11")
    print("\nSame setup but fixed 24 points/game (exact binomial, no stopping rule):")
    for n in (4, 8, 16):
        run(4.0, n, trials, binomial_game, "binom24")


if __name__ == "__main__":
    main()
