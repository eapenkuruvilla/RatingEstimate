# Pickleball performance rating estimator

Estimate your individual performance rating from up to ten doubles games. Enter your partner’s rating, both opponents’ ratings, and each team’s score. The result shows the average partner and opponent ratings, your team’s performance rating, and your individual estimate.

## Run locally

From the project directory, create a Python virtual environment and install Flask and SciPy. These commands use a POSIX shell and Python 3.10.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install Flask SciPy
```

Generate a session key for your local shell and start the development server.

```sh
export FLASK_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')"
python -m flask --app flask_app run
```

Open [the local estimator](http://127.0.0.1:5000/). For a deployment, supply a persistent random `FLASK_SECRET_KEY` through the environment and share it across workers. Changing the key invalidates previously saved sessions.

The session cookie is marked `Secure` and `SameSite=Lax` by default. Because `127.0.0.1` and `localhost` count as secure contexts, the development server works as is. Set `SESSION_COOKIE_SECURE=0` only if you serve the app over plain HTTP on a LAN address.

## Enter games

Use any rows in the form. In each row you use, enter all three ratings (0–9.99, up to two decimal places) and both scores (whole numbers from 0–50). At least one game must have a point scored. Choose **Estimate** to calculate the result. **Estimate again** restores the last successful submission from your browser session.

## How the estimate works

Each scored row contributes its own matchup. Partial and tied scores count, and reaching 11 carries no separate win bonus. A 0–0 row contributes no evidence.

The model predicts your team’s share of the points in a game from a candidate player rating `r`:

```
p = Φ((r − even) / (2 × scale))
```

Reading it from the inside out:

- `even = opponent1 + opponent2 − partner` is your **break-even rating** for the game: the rating you would need for the two teams’ average ratings to be equal. (A team’s rating is the average of its two players, so solving `(r + partner) / 2 = (opponent1 + opponent2) / 2` gives it.) Playing exactly at `even` is a coin flip.
- `r − even` is your **edge**, in rating points, over that break-even. The `2` turns it into a team-level gap, because moving one player by a point shifts the two-player team average by only half a point.
- `scale` (0.87) converts the rating gap into standard-deviation units, so `(r − even) / (2 × scale)` is a **z-score**.
- `Φ` is the standard normal cumulative distribution function, the S-curve that maps the z-score to a probability. `Φ(0) = 0.5` (an even match splits the points), and it saturates toward 0 or 1 as the gap grows, keeping the share within 0–100%.
- `p` is the resulting predicted **share of points**, equivalently the chance of winning any single rally.

Each row then adds `our_points × log(p) + their_points × log(1 − p)` to the fit: the log-probability of that score if every point were a coin flip with win chance `p`. The estimator chooses the rating that maximizes this sum across all games, together with a Gaussian prior centered on the mean of the scored games’ even-match ratings. The prior keeps estimates finite for shutouts and gives more weight to observed performance as points accumulate. The result also reports a reliability range, a roughly 95% interval taken from the curvature of the fit, that narrows as you enter more games.

The point scale (0.87 team-rating units) is reverse-engineered by fitting the model's point-share curve to [a published rating forecast of projected scores versus rating difference](https://www.reddit.com/r/Pickleball/comments/1nuz0ij/), weighting matchups within one rating point of even and discarding its censored blowout rows. The prior standard deviation (1.0 individual-rating unit) is an initial choice. Both are provisional. Calibration against actual match results, as opposed to the rating forecast, with later games held out to check predictive accuracy, is still pending. The displayed partner and opponent averages are weighted by points played. The displayed team rating averages the fitted player rating and average partner rating before rounding.

Optionally, enter your **old rating** and a half-life to also see an updated rating. The half-life is the weight to give your old rating: set it to the number of recent rated games that rating reflects (DUPR® calls this weight the half-life). With half-life `k` and `n` scored games this session with performance `P`, the new rating is `(k × old + n × P) / (k + n)`. So when `n` reaches `k` the new rating sits halfway between your old rating and this session's performance, and a larger half-life moves it more slowly. The result shows the performance, the change, and the new rating.

## An equivalent view: inverse-variance weighting

The joint fit has a second reading that some find more intuitive. Solving a *single* game for the rating that exactly matches its score gives a per-game estimate:

```
r_game = even + 2 × scale × Φ⁻¹(our_points / (our_points + their_points))
```

Combining those per-game estimates into one number is a weighted average, **inverse-variance (precision) weighting**, where each game’s weight is its information: how sharply its score pins the rating, which grows with the points played and how lopsided the matchup was. The Gaussian prior joins as one extra pseudo-game, fixed at the mean even-match rating:

```
rating = ( Σ w_i · r_i  +  w_prior · center ) / ( Σ w_i  +  w_prior )
```

This reproduces the joint fit (exactly when each game’s likelihood is quadratic, and to a close approximation otherwise), so “more points mean more say” is a consequence of the model, not a separate rule.

The estimator still maximizes the summed log-likelihood directly, for two reasons: that form is exact where the quadratic approximation is not, and it handles **shutouts**. An 11–0 game has an infinite per-game estimate (`Φ⁻¹(1)`), which the weighted average cannot use but the joint fit folds in without trouble.

## Calibration and validation

Three standalone scripts document how the point scale was chosen and check that the model behaves as intended. None are needed to run the app.

- `calibrate_scale.py` reproduces the point scale. It recovers each rating-forecast row's point share, inverts the normal CDF to a z-score, and fits a single scale, arriving at `0.87`. It uses only the standard library, so it runs without the app's dependencies.
- `montecarlo.py` checks that the estimator recovers the rating it was given. It generates games from the model, feeds the scores back through the estimator, and reports bias and spread: the bias stays within Monte Carlo error of zero, and the spread shrinks as games accumulate.
- `forward_sim.py` checks the other direction. For a given rating difference it simulates games and confirms the average point share and win rate match the model's prediction, with the rating forecast shown alongside for reference.

Run any of them from the project directory. The simulations import the estimator, so run them with the virtual environment active.

```sh
python calibrate_scale.py
python montecarlo.py
python forward_sim.py
```

## Run tests

With the virtual environment active, run the test suite from the project directory. The tests supply their own session key.

```sh
python -m unittest -v
```

---

DUPR® is a registered trademark of its respective owner. This project is independent and not affiliated with, sponsored by, or endorsed by it.
