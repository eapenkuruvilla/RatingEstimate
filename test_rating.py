import os
import re
import secrets
import shutil
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from statistics import NormalDist
from threading import Barrier
from unittest.mock import patch

from flask import before_render_template

import rating
from rating import _fit_player_rating, estimate_rating

with patch.dict(os.environ, FLASK_SECRET_KEY=secrets.token_hex(32)):
    import flask_app
    from flask_app import app


def game(row, partner="3.5", ours="11", theirs="8"):
    return {
        f"game{row}_partner_rating": partner,
        f"game{row}_opponent1_rating": "4",
        f"game{row}_opponent2_rating": "4",
        f"game{row}_points_ours": ours,
        f"game{row}_points_theirs": theirs,
    }


class RatingTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()

    def submit(self, data):
        response = self.client.post("/", data=data)
        self.assertEqual(response.status_code, 200)
        return response.get_data(as_text=True)

    def test_complete_games_can_use_any_rows(self):
        first = self.submit(game(0))
        self.assertIn("My estimated rating", first)
        self.assertEqual(first, self.submit(game(9)))

        consecutive = self.submit(game(0) | game(1, ours="1", theirs="11"))
        self.assertNotEqual(first, consecutive)
        self.assertEqual(consecutive, self.submit(game(0) | game(9, ours="1", theirs="11")))

    def test_empty_and_scoreless_submissions(self):
        for data in ({}, game(3, ours="0", theirs="0")):
            with self.subTest(data=data):
                self.assertIn("at least one complete row with points", self.submit(data))
        self.assertIn("My estimated rating", self.submit(game(3, theirs="0")))

    def test_error_page_preserves_edits_and_session_preserves_last_success(self):
        self.submit(game(0))
        page = self.submit(game(0, partner="4.2") | {"game8_points_ours": "9"})
        self.assertIn("Game 9 is missing partner rating", page)
        self.assertIn('name="game0_partner_rating" value="4.2"', page)
        self.assertIn('name="game8_points_ours" value="9"', page)
        saved = self.client.get("/").get_data(as_text=True)
        self.assertIn('name="game0_partner_rating" value="3.5"', saved)
        self.assertIn('name="game8_points_ours" value=""', saved)

    def test_invalid_number_is_escaped_when_redisplayed(self):
        page = self.submit(game(0, partner="A&B"))
        self.assertIn("Game 1: enter a number", page)
        self.assertIn('value="A&amp;B"', page)
        self.assertNotIn("ValueError", page)

    def test_concurrent_forms_read_their_own_sessions(self):
        clients = [app.test_client(), app.test_client()]
        ratings = ["2.5", "4.5"]
        for client, rating in zip(clients, ratings):
            client.post("/", data=game(0, partner=rating))
        barrier = Barrier(2)

        def synchronize(sender, **kwargs):
            barrier.wait(timeout=5)

        def get_form(client):
            return client.get("/").get_data(as_text=True)

        with before_render_template.connected_to(synchronize, app), ThreadPoolExecutor(2) as pool:
            pages = list(pool.map(get_form, clients))

        for page, rating in zip(pages, ratings):
            self.assertIn(f'name="game0_partner_rating" value="{rating}"', page)

    def test_estimator_rejects_mismatched_rows(self):
        with self.assertRaises(ValueError):
            estimate_rating({1: 3.5}, {2: 4}, {1: 4}, {1: 11}, {1: 8})

    def test_rating_update_off_without_inputs(self):
        page = self.submit(game(0))
        self.assertIn("My estimated rating", page)
        self.assertNotIn("New rating", page)

    def test_rating_update_blends_current_and_performance(self):
        page = self.submit(game(0) | {"old_rating": "3.0", "half_life": "1"})
        performance = float(re.search(r'<p class="rating">([\d.]+)</p>', page).group(1))
        new = float(re.search(r'New rating</span>\s*<p class="rating">([\d.]+)', page, re.S).group(1))
        # one game, half-life 1: current rating and the game carry equal weight
        self.assertAlmostEqual(new, round((1 * 3.0 + 1 * performance) / (1 + 1), 1), places=6)
        self.assertIn("Old rating", page)
        self.assertIn("Rating change", page)

    def test_rating_update_zero_half_life_adopts_performance(self):
        page = self.submit(game(0) | {"old_rating": "3.0", "half_life": "0"})
        performance = float(re.search(r'<p class="rating">([\d.]+)</p>', page).group(1))
        new = float(re.search(r'New rating</span>\s*<p class="rating">([\d.]+)', page, re.S).group(1))
        self.assertEqual(new, performance)

    def test_rating_update_requires_both_fields(self):
        page = self.submit(game(0) | {"old_rating": "3.0"})
        self.assertIn("To see your rating change", page)
        self.assertNotIn("My estimated rating", page)

    def test_rating_update_rejects_out_of_range(self):
        page = self.submit(game(0) | {"old_rating": "3.0", "half_life": "50"})
        self.assertIn("for the half-life", page)
        self.assertNotIn("My estimated rating", page)

    def test_invalid_field_is_marked_for_correction(self):
        page = self.submit(game(0, partner=""))
        self.assertRegex(page, r'name="game0_partner_rating"[^>]*aria-invalid="true"')
        self.assertNotIn("My estimated rating", page)

    def test_result_explains_each_metric(self):
        page = self.submit(game(0))
        self.assertIn("weighted by points played", page)

    def test_result_shows_reliability_range(self):
        page = self.submit(game(0))
        self.assertIn("Based on 1 game.", page)
        self.assertRegex(page, r"likely between [\d.]+ and [\d.]+")

    def test_update_section_open_by_default(self):
        fresh = self.client.get("/").get_data(as_text=True)
        self.assertIn('id="rating-change" open', fresh)   # expanded by default
        self.assertNotIn("data-force-open", fresh)        # not forced when empty
        page = self.submit(game(0) | {"old_rating": "3.0"})
        self.assertIn('data-force-open="true"', page)     # forced open when it has input


class RatingMathTests(unittest.TestCase):
    @staticmethod
    def estimate(scores, opponents=None):
        partners = dict.fromkeys(range(len(scores)), 4.0)
        opponents = partners if opponents is None else dict(enumerate(opponents))
        return estimate_rating(
            partners, opponents, opponents,
            dict(enumerate(ours for ours, _ in scores)),
            dict(enumerate(theirs for _, theirs in scores)),
        )

    def test_improving_a_loss_to_a_win_increases_the_estimate(self):
        nine_wins = [(11, 9)] * 9
        matchups = [(4.0, ours, theirs) for ours, theirs in nine_wins]
        self.assertGreater(_fit_player_rating(matchups + [(4.0, 13, 11)]),
                           _fit_player_rating(matchups + [(4.0, 9, 11)]))
        self.assertGreaterEqual(self.estimate(nine_wins + [(13, 11)])[3],
                                self.estimate(nine_wins + [(9, 11)])[3])

    def test_balanced_results_recover_the_even_match_rating(self):
        self.assertEqual(self.estimate([(11, 8), (8, 11)])[:4], (4.0, 4.0, 4.0, 4.0))

    def test_repeated_shutouts_strengthen_the_evidence(self):
        win = self.estimate([(11, 0)])[3]
        loss = self.estimate([(0, 11)])[3]
        self.assertTrue(4 < win < 6)
        self.assertAlmostEqual(win - 4, 4 - loss)
        self.assertGreater(self.estimate([(11, 0)] * 5)[3], win)
        self.assertLess(self.estimate([(0, 11)] * 5)[3], loss)

    def test_shutout_win_against_weaker_opponents_can_lower_the_estimate(self):
        # A second 11-0 win is pure upward evidence, yet it can LOWER the estimate:
        # the prior center is the (point-unweighted) mean of the games' even-match
        # ratings, so a win against weaker opponents drags that center down and the
        # pull can outweigh the new points. This pins the current behavior -- giving
        # the prior a fixed center would flip the first assertion.
        one = _fit_player_rating([(4.0, 11, 0)])
        weaker = _fit_player_rating([(4.0, 11, 0), (2.0, 11, 0)])  # 2nd win vs 3.0 opp (even 2.0)
        same = _fit_player_rating([(4.0, 11, 0), (4.0, 11, 0)])    # 2nd win vs the same 4.0 lineup
        self.assertLess(weaker, one)     # easy win pulls the estimate down via the prior center
        self.assertGreater(same, one)    # same lineup -> center fixed -> more evidence raises it

    def test_mixed_opponents_recover_the_generating_rating(self):
        # True player 4.0 with a 4.0 partner, opponents symmetric around 4.0 (3.0
        # and 5.0) so each game's even-match rating (2*opp - partner) averages to
        # 4.0 -- the prior center then equals the generating rating, so a correct
        # recovery is 4.0. Scores are the model's expected points at the CURRENT
        # scale, so the fixture can't go stale if the scale is recalibrated.
        scale = rating.POINT_RATING_SCALE
        phi = NormalDist().cdf
        matchups = []
        for opponent in (3.0, 5.0):
            even = 2 * opponent - 4.0
            ours = round(48 * phi((4.0 - even) / (2 * scale)))
            matchups.append((even, ours, 48 - ours))
        self.assertAlmostEqual(_fit_player_rating(matchups * 5), 4.0, delta=0.05)
        # higher-rated opponents imply a higher rating for the same score
        self.assertGreater(self.estimate([(11, 8)], [4])[3], self.estimate([(11, 8)], [3])[3])

    def test_partial_and_complete_scores_count_points_the_same_way(self):
        self.assertEqual(self.estimate([(10, 9), (1, 1), (8, 11)])[:4],
                         self.estimate([(11, 10), (8, 11)])[:4])
        self.assertEqual(self.estimate([(11, 10), (0, 0)], [4, 8])[:4],
                         self.estimate([(11, 10)])[:4])


class ContactTests(unittest.TestCase):
    def setUp(self):
        self.client = app.test_client()
        self._tmp = tempfile.mkdtemp()
        self._saved = (flask_app.MESSAGES_PATH, flask_app.MIN_FILL_SECONDS)
        flask_app.MESSAGES_PATH = os.path.join(self._tmp, "messages.txt")

    def tearDown(self):
        flask_app.MESSAGES_PATH, flask_app.MIN_FILL_SECONDS = self._saved
        shutil.rmtree(self._tmp, ignore_errors=True)

    def token(self):
        return flask_app.contact_signer.dumps("contact")

    def send(self, **fields):
        data = {"t": self.token(), "website": "", "name": "", "email": "", "message": "Nice tool"}
        data.update(fields)
        return self.client.post("/contact", data=data).get_data(as_text=True)

    def stored(self):
        try:
            with open(flask_app.MESSAGES_PATH, encoding="utf-8") as handle:
                return handle.read()
        except FileNotFoundError:
            return ""

    def test_form_renders_with_honeypot(self):
        page = self.client.get("/contact").get_data(as_text=True)
        self.assertIn('name="message"', page)
        self.assertIn('name="website"', page)

    def test_valid_message_is_stored(self):
        flask_app.MIN_FILL_SECONDS = 0
        page = self.send(message="Love it", name="Pat", email="pat@example.com")
        self.assertIn("got it", page.lower())
        saved = self.stored()
        self.assertIn("Love it", saved)
        self.assertIn("pat@example.com", saved)

    def test_honeypot_submission_is_dropped(self):
        flask_app.MIN_FILL_SECONDS = 0
        self.send(message="buy now", website="http://spam.example")
        self.assertEqual(self.stored(), "")

    def test_too_fast_submission_is_dropped(self):
        # default MIN_FILL_SECONDS (3) with an immediate post looks like a bot
        self.send(message="instant bot")
        self.assertEqual(self.stored(), "")

    def test_empty_message_reports_error(self):
        flask_app.MIN_FILL_SECONDS = 0
        page = self.send(message="   ")
        self.assertIn("enter a message", page.lower())
        self.assertEqual(self.stored(), "")

    def test_bad_token_reports_error(self):
        flask_app.MIN_FILL_SECONDS = 0
        page = self.client.post(
            "/contact", data={"t": "forged", "website": "", "message": "hi"}
        ).get_data(as_text=True)
        self.assertIn("reload", page.lower())
        self.assertEqual(self.stored(), "")

    def test_rate_limit_blocks_excess(self):
        flask_app.MIN_FILL_SECONDS = 0
        for _ in range(flask_app.RATE_LIMIT):
            self.send(message="hello")
        page = self.send(message="one too many")
        self.assertIn("try again later", page.lower())

    def test_oldest_message_is_trimmed_when_over_cap(self):
        flask_app.MIN_FILL_SECONDS = 0
        saved_cap, saved_rate = flask_app.MAX_FILE_BYTES, flask_app.RATE_LIMIT
        flask_app.MAX_FILE_BYTES, flask_app.RATE_LIMIT = 400, 10_000
        try:
            self.send(message="OLDEST-UNIQUE-MARKER")
            for _ in range(6):
                self.send(message="filler message that pushes the file past the small cap")
            self.assertNotIn("OLDEST-UNIQUE-MARKER", self.stored())
        finally:
            flask_app.MAX_FILE_BYTES, flask_app.RATE_LIMIT = saved_cap, saved_rate
