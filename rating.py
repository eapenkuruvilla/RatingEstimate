from math import exp, fsum, log, tau

from scipy.optimize import brentq
from scipy.special import log_ndtr


# Both parameters are provisional pending validation on historical games.
# POINT_RATING_SCALE is reverse-engineered by fitting p = Phi(diff / scale) to
# DUPR's published forecast of projected scores vs. rating difference, weighting
# matchups within one rating point of even and dropping its censored blowout rows:
# https://www.reddit.com/r/Pickleball/comments/1nuz0ij/dupr_forecast_and_projected_winning_percentages/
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


def estimate_rating(partner_rating, opponent1_rating, opponent2_rating, points_ours, points_theirs):
    game_ids = partner_rating.keys()
    if any(column.keys() != game_ids for column in (opponent1_rating, opponent2_rating, points_ours, points_theirs)):
        raise ValueError("Every game needs three ratings and both scores.")

    matchups = []
    total_points = 0
    weighted_partners = 0.0
    weighted_opponents = 0.0

    for game in game_ids:
        ours, theirs = points_ours[game], points_theirs[game]
        if ours < 0 or theirs < 0:
            raise ValueError("Scores must be nonnegative.")
        points = ours + theirs
        if points == 0:
            continue
        partner = partner_rating[game]
        opponents = (opponent1_rating[game] + opponent2_rating[game]) / 2
        even_rating = 2 * opponents - partner
        matchups.append((even_rating, ours, theirs))

        total_points += points
        weighted_partners += points * partner
        weighted_opponents += points * opponents

    if not total_points:
        raise ValueError("Enter at least one complete row with points scored.")

    player = _fit_player_rating(matchups)
    average_partner = weighted_partners / total_points
    average_opponent = weighted_opponents / total_points
    team = (player + average_partner) / 2
    return tuple(round(value, 1) for value in (average_partner, average_opponent, team, player))
