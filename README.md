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

For a candidate player rating `r`, let `even = opponent1 + opponent2 − partner`, the player rating that would make the teams’ mean ratings equal. The predicted share of scored points is `p = Φ((r − even) / (2 × scale))`, where Φ is the standard normal cumulative distribution function. Each row adds `our_points × log(p) + their_points × log(1 − p)` to the fit. The estimator chooses the rating that maximizes this sum with a Gaussian prior centered on the mean of the scored games’ even-match ratings. This keeps estimates finite for shutouts and gives more weight to observed performance as points accumulate.

The point scale (0.87 team-rating units) is reverse-engineered by fitting the model's point-share curve to [DUPR's published forecast of projected scores versus rating difference](https://www.reddit.com/r/Pickleball/comments/1nuz0ij/dupr_forecast_and_projected_winning_percentages/), weighting matchups within one rating point of even and discarding its censored blowout rows. The prior standard deviation (1.0 individual-rating unit) is an initial choice. Both are provisional. Calibration against actual match results, as opposed to DUPR's forecast, with later games held out to check predictive accuracy, is still pending. The displayed partner and opponent averages are weighted by points played. The displayed team rating averages the fitted player rating and average partner rating before rounding.

## Run tests

With the virtual environment active, run the test suite from the project directory. The tests supply their own session key.

```sh
python -m unittest -v
```
