import io
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app
from table_setup import recommend_with_setup


class RecommendationTests(unittest.TestCase):
    def test_table_measurements_and_corrected_pocket_affect_shot(self):
        cue = (250, 300)
        corners = [[0, 0], [500, 0], [500, 1000], [0, 1000]]
        balls = [
            {"x": 250, "y": 300, "kind_guess": "cue"},
            {"x": 325, "y": 210, "kind_guess": "solid"},
        ]
        setup = {"dimensions": [50, 100], "pockets": {"TR": [450, 60]}}
        shot = recommend_with_setup(cue, balls, corners, "solids", setup)["shot"]
        self.assertEqual(shot["pocket_name"], "TR")
        for actual, expected in zip(shot["pocket_pos"], [450, 60]):
            self.assertAlmostEqual(actual, expected)
        wider_setup = dict(setup, dimensions=[70, 100])
        wider_shot = recommend_with_setup(cue, balls, corners, "solids", wider_setup)["shot"]
        self.assertNotAlmostEqual(shot["total_distance"], wider_shot["total_distance"])


class FlaskWorkflowTests(unittest.TestCase):
    def test_analyze_edit_and_reset(self):
        sample = Path(__file__).resolve().parents[1] / "test_images" / "photo_02.jpg"
        with tempfile.TemporaryDirectory() as results, patch.object(app, "RESULT_DIR", results):
            client = app.app.test_client()
            self.assertEqual(client.get("/").status_code, 200)
            response = client.post("/analyze", data={
                "photo": (io.BytesIO(sample.read_bytes()), sample.name), "group": "open",
            })
            self.assertEqual(response.status_code, 200)
            match = re.search(rb"/edit_table/(\d+)", response.data)
            self.assertIsNotNone(match)
            run_id = match[1].decode()
            state = app._load_state(run_id)
            self.assertTrue(state["table"]["quad_found"])
            self.assertGreater(state["balls"]["ball_count"], 0)

            x, y = state["table"]["corners"][0]
            response = client.post(f"/edit_table/{run_id}", data={
                "horizontal": "50", "vertical": "100",
                "pocket_TL_x": str(x), "pocket_TL_y": str(y),
            })
            self.assertEqual(response.status_code, 200)
            setup = app._load_state(run_id)["setup"]
            self.assertEqual(setup["dimensions"], [50, 100])
            self.assertEqual(setup["pockets"]["TL"], [x, y])

            ball_id = state["balls"]["balls"][0]["id"]
            response = client.post(f"/edit_balls/{run_id}", data={
                "action": "update", "ball_id": ball_id, "color_label": "manual label",
            })
            self.assertEqual(response.status_code, 200)
            edited = app._load_state(run_id)
            self.assertEqual(edited["setup"], setup)
            self.assertEqual(edited["balls"]["balls"][0]["color_label"], "manual label")

            with patch.object(app, "recommend_with_setup", wraps=recommend_with_setup) as recommend:
                for group in ("solids", "stripes", "open"):
                    with self.subTest(group=group):
                        response = client.post(f"/edit_group/{run_id}", data={"group": group})
                        self.assertEqual(response.status_code, 200)
                        self.assertIn(f'value="{group}" selected'.encode(), response.data)
                        switched = app._load_state(run_id)
                        self.assertEqual(switched["group"], group)
                        self.assertEqual(switched["balls"], edited["balls"])
                        self.assertEqual(switched["setup"], setup)
                        self.assertEqual(recommend.call_args.args[3], group)

            response = client.post(f"/edit_group/{run_id}", data={"group": "invalid"})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(app._load_state(run_id), switched)

            response = client.post(f"/edit_table/{run_id}", data={"action": "reset"})
            self.assertEqual(response.status_code, 200)
            reset = app._load_state(run_id)
            self.assertNotIn("setup", reset)
            self.assertEqual(reset["balls"], edited["balls"])
