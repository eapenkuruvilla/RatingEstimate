from math import exp, fsum, log, sqrt, tau

from scipy.optimize import brentq
from scipy.special import log_ndtr


# Both parameters are provisional pending validation on historical games.
# POINT_RATING_SCALE is reverse-engineered by fitting p = Phi(diff / scale) to
# a published rating forecast of projected scores vs. rating difference, weighting
# matchups within one rating point of even and dropping its censored blowout rows:
# https://www.reddit.com/r/Pickleball/comments/1nuz0ij/
POINT_RATING_SCALE = 0.87  # Team rating difference per point-share z-score
PLAYER_PRIOR_SD = 1.0      # Individual rating units


def _fit_player_rating(matchups):
    """Fit one player rating to (even-match player rating, our points, their points)."""
    prior_center = sum(even for even, _, _ in matchups) / len(matchups)

    player_scale = 2 * POINT_RATING_SCALE
    log_normalizer = 0.5 * log(tau)

    def slope(player):
        # Derivative of the point log-likelihood plus Gaussian log-prior.
        terms = [(prior_center - player) / PLAYER_PRIOR_SD ** 2]
        for even_rating, ours, theirs in matchups:
            z = (player - even_rating) / player_scale
            log_density = -0.5 * z * z - log_normalizer
            gain = ours * exp(log_density - log_ndtr(z))
            loss = theirs * exp(log_density - log_ndtr(-z))
            terms.append((gain - loss) / player_scale)
        return fsum(terms)

    # The likelihood slope decreases, and the prior slope falls by 1 / SD²
    # per rating unit. This brackets the unique maximum even for shutouts.
    step = slope(prior_center) * PLAYER_PRIOR_SD ** 2
    return brentq(slope, prior_center + min(step, 0) - 1, prior_center + max(step, 0) + 1)


def _player_rating_sd(matchups, player, h=1e-3):
    """Standard error of the fitted rating, from the curvature of the log-posterior
    at its maximum (a Laplace approximation, validated against Monte Carlo). The
    Gaussian prior keeps the curvature positive, so the result is always finite."""
    prior_center = sum(even for even, _, _ in matchups) / len(matchups)

    def log_posterior(player_rating):
        total = -0.5 * ((player_rating - prior_center) / PLAYER_PRIOR_SD) ** 2
        for even_rating, ours, theirs in matchups:
            z = (player_rating - even_rating) / (2 * POINT_RATING_SCALE)
            total += ours * log_ndtr(z) + theirs * log_ndtr(-z)
        return total

    information = -(log_posterior(player + h) - 2 * log_posterior(player) + log_posterior(player - h)) / h ** 2
    return 1 / sqrt(information)


def estimate_rating(partner_ratings, opponent1_ratings, opponent2_ratings, points_ours, points_theirs):
    game_ids = partner_ratings.keys()
    if any(column.keys() != game_ids for column in (opponent1_ratings, opponent2_ratings, points_ours, points_theirs)):
        raise ValueError("Every game needs three ratings and both scores.")

    matchups = []
    total_points = 0
    weighted_partner_sum = 0.0
    weighted_opponent_sum = 0.0

    for game in game_ids:
        ours, theirs = points_ours[game], points_theirs[game]
        if ours < 0 or theirs < 0:
            raise ValueError("Scores must be nonnegative.")
        points = ours + theirs
        if points == 0:
            continue
        partner = partner_ratings[game]
        opponent_mean = (opponent1_ratings[game] + opponent2_ratings[game]) / 2
        even_rating = 2 * opponent_mean - partner
        matchups.append((even_rating, ours, theirs))

        total_points += points
        weighted_partner_sum += points * partner
        weighted_opponent_sum += points * opponent_mean

    if not total_points:
        raise ValueError("Enter at least one complete row with points scored.")

    player = _fit_player_rating(matchups)
    player_sd = _player_rating_sd(matchups, player)
    average_partner = weighted_partner_sum / total_points
    average_opponent = weighted_opponent_sum / total_points
    team = (player + average_partner) / 2
    rounded = tuple(round(value, 1) for value in (average_partner, average_opponent, team, player))
    return (*rounded, round(player_sd, 3), len(matchups))
