import os
import secrets
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from flask import before_render_template

from rating import estimate_rating

with patch.dict(os.environ, FLASK_SECRET_KEY=secrets.token_hex(32)):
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
        self.assertIn("My estimated performance rating", first)
        self.assertEqual(first, self.submit(game(9)))

        consecutive = self.submit(game(0) | game(1, ours="1", theirs="11"))
        self.assertNotEqual(first, consecutive)
        self.assertEqual(consecutive, self.submit(game(0) | game(9, ours="1", theirs="11")))

    def test_empty_and_scoreless_submissions(self):
        for data in ({}, game(3, ours="0", theirs="0")):
            with self.subTest(data=data):
                self.assertIn("at least one complete game with points", self.submit(data))
        self.assertIn("My estimated performance rating", self.submit(game(3, theirs="0")))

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
