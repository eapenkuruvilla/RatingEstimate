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

## Enter games

Use any rows in the form. In each row you use, enter all three ratings (0–9.99, up to two decimal places) and both scores (whole numbers from 0–50). At least one game must have a point scored. Choose **Estimate** to calculate the result. **Estimate again** restores the last successful submission from your browser session.

The estimator uses your team’s share of all points scored. When a team reaches at least 11, the game also counts toward the win rate, with ties counting as half a win and half a loss. If the totals include both wins and losses, the estimator combines the points-based and win-based ratings. It then calculates your individual estimate as twice the team performance rating minus the average partner rating.

## Run tests

With the virtual environment active, run the test suite from the project directory. The tests supply their own session key.

```sh
python -m unittest -v
```
