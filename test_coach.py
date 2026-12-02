from collections import Counter
from pathlib import Path
import unittest
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

import coach
import coach_ui
from game_logic import calculate_shanten_14


class CoachQuestionsTests(unittest.TestCase):
    def test_twenty_distinct_teachable_snapshots(self):
        questions = coach.load_questions()
        self.assertEqual(list(range(1, 21)), list(questions))
        self.assertEqual({"efficiency": 10, "defense": 10}, Counter(
            q["theme"] for q in questions.values()
        ))
        self.assertEqual(20, len({q["hand"] for q in questions.values()}))
        for number, question in questions.items():
            with self.subTest(question=number):
                hand = question["hand"].split()
                self.assertEqual(14, len(hand))
                self.assertGreaterEqual(calculate_shanten_14(hand), 0)
                visible = Counter(hand + question["dora"].split())
                for river in question["rivers"]:
                    visible.update(river.split())
                self.assertTrue(set(visible) <= set(coach.TILES))
                self.assertLessEqual(max(visible.values()), 4)
                for tile in visible:
                    suit = "j" if tile[1] == "z" else tile[1]
                    self.assertTrue(Path(__file__).with_name("images").joinpath(
                        f"0{suit}{tile[0]}.png"
                    ).is_file())
                self.assertEqual(4, len(question["scores"]))
                self.assertEqual(4, len(question["rivers"]))
                self.assertGreaterEqual(question["wall"], 1)
                self.assertLessEqual(question["wall"], 69)
                if question["theme"] == "defense":
                    self.assertIn(question["riichi"], (1, 2, 3))
                else:
                    self.assertIsNone(question["riichi"])
                metrics, accepted = coach.analyze_question(question)
                self.assertTrue(0 < len(accepted) < len(metrics))

    def test_efficiency_honors_ties_remaining_copies_and_shanten(self):
        metrics, accepted = coach.analyze_question(coach.load_questions()[1])
        self.assertEqual(("1m", "2z"), accepted)
        self.assertEqual((1, 8), metrics["1m"])
        self.assertEqual(metrics["1m"], metrics["2z"])
        self.assertEqual((1, 6), metrics["6m"])
        self.assertEqual((2, 17), metrics["9s"])

    def test_defense_takes_all_and_only_tiles_in_the_riichi_river(self):
        question = coach.load_questions()[12]
        metrics, accepted = coach.analyze_question(question)
        self.assertEqual(("2s", "7z"), accepted)
        self.assertFalse(metrics["4m"])

    def test_one_rack_can_progress_to_summary_and_retry(self):
        app_path = Path(__file__).with_name("app.py")
        app = AppTest.from_file(str(app_path)).run()
        self.assertFalse(app.exception)
        self.assertEqual("何切るコーチ", app.title[0].value)
        app.selectbox[0].select("efficiency").run()
        with patch.object(coach_ui, "_table", return_value=None) as table:
            app.button[0].click().run()
            for number in range(1, 11):
                self.assertEqual([], table.call_args.kwargs["recommended"])
                metrics, accepted = coach.analyze_question(coach.load_questions()[number])
                table.return_value = (
                    next(tile for tile in metrics if tile not in accepted)
                    if number == 1 else accepted[0]
                )
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(accepted, table.call_args.kwargs["recommended"])
                table.return_value = None
                app.button[-1].click().run()
            self.assertFalse(app.exception)
            self.assertEqual("練習結果：9 / 10問", app.subheader[0].value)
            app.button[-1].click().run()
            self.assertIn("問題 1：", app.subheader[0].value)
            self.assertIn("1 / 1問目", app.get("progress")[0].proto.text)

    def test_resetting_the_game_preserves_the_active_coach_run(self):
        app = AppTest.from_file(str(Path(__file__).with_name("app.py"))).run()
        app.selectbox(key="_coach_theme").select("efficiency").run()
        with patch.object(coach_ui, "_table", return_value=None) as table:
            app.button[0].click().run()
            table.return_value = "1m"
            app.run()
            table.return_value = None
            app.button[-1].click().run()
            app.sidebar.radio(key="app_mode").set_value("対局・AI学習").run()
            reset = next(button for button in app.sidebar.button if button.label == "🔄 対局をリセット")
            reset.click().run()
            self.assertEqual("対局・AI学習", app.sidebar.radio(key="app_mode").value)
            self.assertEqual([(1, True)], app.session_state.coach_run["answers"])
            app.sidebar.radio(key="app_mode").set_value("何切るコーチ").run()
            self.assertFalse(app.exception)
            self.assertIn("問題 2：", app.subheader[0].value)
            self.assertEqual("efficiency", app.selectbox(key="_coach_theme").value)
            app.button[0].click().run()
            self.assertIn("1 / 10問目", app.get("progress")[0].proto.text)


if __name__ == "__main__":
    unittest.main()
