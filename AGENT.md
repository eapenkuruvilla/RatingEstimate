# Contributor guide

## Where to make changes

- [flask_app.py](flask_app.py) handles GET and POST at `/`, parses form values, and saves successful submissions. The `fields` mapping also supplies the input bounds and steps to the form template.
- [rating.py](rating.py) contains the numerical model. Keep the calculation callable independently of Flask.
- [templates/form.html](templates/form.html) renders inputs and validation errors. [templates/result.html](templates/result.html) displays the four values returned by the estimator.

## Behavior to preserve

- Pass the same game IDs in all five mappings accepted by `estimate_rating`. IDs are original form row indices and can have gaps. The return order is average partner rating, average opponent rating, team performance rating, individual estimate, the estimate's standard error, and the number of scored games.
- Keep submitted rows local to each request. On a validation error, redisplay the submitted values and identify the row using its one-based number. Update the session only after the estimate succeeds.
- Preserve the `game{index}_{field}` names when working with saved forms. The form and session use the same keys. Render their values through Jinja’s HTML autoescaping.

## Verify changes

Follow the environment setup in [README.md](README.md#run-locally), then run `python -m unittest -v` from the project directory. [test_rating.py](test_rating.py) covers sparse rows, invalid submissions, escaped values, and isolation between concurrent sessions. For changes to the rating formula, also check a points-only example and an example containing both a win and a loss.
