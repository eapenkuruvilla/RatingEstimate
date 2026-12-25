"""Forward check: does the average simulated score match the model's prediction?

For a rating difference `delta`, the model predicts a per-point probability
p = Phi(delta / POINT_RATING_SCALE). This simulates many games to 11 win-by-2 at
that p and compares the simulated averages to the predictions (and to a
published rating forecast for reference):

  * point share  -- simulated average share should equal p exactly
  * win rate     -- simulated should equal the analytic race-to-11 probability
  * loser score  -- note that "projected loser score" = 11*(1-p)/p is a point
                    prediction (the typical winning margin), NOT the mean loser
                    score; the two agree only for lopsided games.

Run from the project directory:

    python3 forward_sim.py
"""

import random
from functools import lru_cache
from statistics import NormalDist

import rating

S = rating.POINT_RATING_SCALE
Phi = NormalDist().cdf
rng = random.Random(42)
GAMES = 30000


@lru_cache(maxsize=None)
def win_prob_race(p):
    """Analytic P(stronger side wins a game to 11, win by 2) with iid points."""
    @lru_cache(maxsize=None)
    def at(a, b):
        if a >= 11 and a - b >= 2: return 1.0
        if b >= 11 and b - a >= 2: return 0.0
        if a >= 10 and b >= 10:    return p * p / (p * p + (1 - p) * (1 - p))
        return p * at(a + 1, b) + (1 - p) * at(a, b + 1)
    return at(0, 0)


def play(p):
    """One game to 11, win by 2; the stronger side scores each rally w.p. p."""
    a = b = 0
    while True:
        if rng.random() < p: a += 1
        else: b += 1
        if a >= 11 and a - b >= 2: return a, b
        if b >= 11 and b - a >= 2: return a, b


# (delta, forecast projected loser score, forecast chance of winning) -- one row per loser level
FORECAST_ROWS = [(1.005, 0, 1.0000), (0.965, 1.5, 1.0000), (0.784, 2.5, 0.9997),
         (0.647, 3.5, 0.9963), (0.444, 5.5, 0.9515), (0.291, 6.5, 0.8974),
         (0.248, 7.5, 0.8227), (0.177, 8.5, 0.7338), (0.106, 9.5, 0.6389),
         (0.020, 10.5, 0.5447), (0.0, 11, 0.5000)]


def main():
    print(f"Simulating {GAMES} games/delta at p=Phi(delta/{S}), played to 11 (win by 2)\n")
    print(f"{'delta':>6} {'pred p':>6} | {'pred loser':>10} {'sim loser':>9} {'fcst':>5} "
          f"| {'sim share':>9} | {'pred win%':>9} {'sim win%':>8} {'fcst%':>6}")
    for d, fcst_loser, fcst_win in FORECAST_ROWS:
        p = Phi(d / S)
        pred_loser = 11 * (1 - p) / p
        pred_win = win_prob_race(p)
        stronger_pts = loser_pts = wins = total_pts = 0
        for _ in range(GAMES):
            a, b = play(p)
            stronger_pts += a
            total_pts += a + b
            loser_pts += min(a, b)
            wins += (a > b)
        print(f"{d:>6.3f} {p:>6.3f} | {pred_loser:>10.2f} {loser_pts / GAMES:>9.2f} "
              f"{fcst_loser:>5} | {stronger_pts / total_pts:>9.3f} "
              f"| {pred_win:>9.3f} {wins / GAMES:>8.3f} {fcst_win:>6.3f}")


if __name__ == "__main__":
    main()
