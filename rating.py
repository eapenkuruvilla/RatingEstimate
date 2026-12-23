import scipy.stats as st
import math

# https://en.wikipedia.org/wiki/Elo_rating_system
#   std of the average of ratings of a two player team = std of rating of a single player / sqrt(2)
#   std of the diff of ratings between two players =  sqrt(2) * std of rating of a single player
#   std of the diff of ratings between two teams =  std of rating of a single player
# https://byjus.com/maths/z-score-table/

sampled_std_points_based = 1.444961934
sampled_std_games_based = 0.516507308

def estimate_rating(partner_rating, opponent1_rating, opponent2_rating, points_ours, points_theirs):

    game_ids = partner_rating.keys()
    if any(column.keys() != game_ids for column in (opponent1_rating, opponent2_rating, points_ours, points_theirs)):
        raise ValueError("Every game needs three ratings and both scores.")

    total_points_ours = 0
    total_point_theirs = 0
    total_partner_rating_pb = 0.0  # pb - points based
    total_opponent_rating_pb = 0.0
    total_partner_rating_gb = 0.0  # gb - games based
    total_opponent_rating_gb = 0.0
    total_wins = 0
    total_losses = 0

    for game in game_ids:
        total_points_ours += points_ours[game]
        total_point_theirs += points_theirs[game]
        total_partner_rating_pb += partner_rating[game] * (points_ours[game] + points_theirs[game])
        total_opponent_rating_pb += (opponent1_rating[game] + opponent2_rating[game]) / 2.0 * (points_ours[game] + points_theirs[game])

        if  points_ours[game] >= 11 or points_theirs[game] >= 11:
            if points_ours[game] > points_theirs[game]:
                total_wins += 1
            elif points_ours[game] < points_theirs[game]:
                total_losses += 1
            else:
                total_wins += 0.5
                total_losses += 0.5

            total_partner_rating_gb += partner_rating[game]
            total_opponent_rating_gb += (opponent1_rating[game] + opponent2_rating[game]) / 2.0

    # Points based estimation
    if total_points_ours + total_point_theirs <= 0:
        raise ValueError("Enter at least one complete game with points scored.")

    average_partner_rating_pb = total_partner_rating_pb / (total_points_ours + total_point_theirs)
    average_opponent_rating_pb = total_opponent_rating_pb / (total_points_ours + total_point_theirs)

    if total_points_ours == 0:
        total_points_ours = 0.5

    if total_point_theirs == 0:
        total_point_theirs = 0.5

    points_ratio = total_points_ours / (total_points_ours + total_point_theirs)
    team_perf_rtg_pb, est_rtg_pb =  compute_rating(points_ratio, average_partner_rating_pb, average_opponent_rating_pb, sampled_std_points_based)

    # Games based estimation
    if total_wins > 0 and total_losses > 0:
        average_partner_rating_gb = total_partner_rating_gb / (total_wins + total_losses)
        average_opponent_rating_gb = total_opponent_rating_gb / (total_wins + total_losses)

        win_ratio = total_wins / (total_wins + total_losses)
        team_perf_rtg_gb, est_rtg_gb =  compute_rating(win_ratio, average_partner_rating_gb, average_opponent_rating_gb, sampled_std_games_based)


    # Calculated the combined score
    if total_wins > 0 and total_losses > 0:
        std_pb = sampled_std_points_based / math.sqrt(total_points_ours + total_point_theirs)
        std_gb = sampled_std_games_based / math.sqrt(total_wins + total_losses)

        weight_pb = 1 / (std_pb * std_pb)
        weight_gb = 1 / (std_gb * std_gb)
        sum_weights = weight_pb + weight_gb
        weight_pb = weight_pb / sum_weights # normallize
        weight_gb = weight_gb / sum_weights

        average_partner_rating = average_partner_rating_pb * weight_pb + average_partner_rating_gb * weight_gb
        average_opponent_rating = average_opponent_rating_pb * weight_pb + average_opponent_rating_gb * weight_gb
        team_perf_rtg = team_perf_rtg_pb * weight_pb + team_perf_rtg_gb * weight_gb
        est_rtg = 2 * team_perf_rtg - average_partner_rating

    else:  # use points based values
        average_partner_rating, average_opponent_rating, team_perf_rtg, est_rtg = (average_partner_rating_pb, average_opponent_rating_pb, team_perf_rtg_pb, est_rtg_pb)

    return round(average_partner_rating, 1), round(average_opponent_rating, 1), round(team_perf_rtg, 1), round(est_rtg, 1)


def compute_rating(ratio, average_partner_rating, average_opponent_rating, sampled_std):
    z_score = st.norm.ppf(ratio) # https://stackoverflow.com/questions/20864847/probability-to-z-score-and-vice-versa
    performance_diff = z_score * sampled_std
    team_performance = average_opponent_rating + performance_diff
    performance = team_performance * 2 - average_partner_rating

    return(team_performance, performance)


