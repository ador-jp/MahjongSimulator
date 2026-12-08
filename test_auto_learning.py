import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import ai_weights
import auto_learning
import game_log
import learning
import simulation


def comparison(**changes):
    return {
        "complete": True, "games": 24, "placement_gain": 0.1, "placement_ci95": (0.02, 0.2),
        "score_gain": 1000, "score_ci95": (100, 2000), "last_place_rate_change": 0,
        "deal_in_rate_change": 0, "late_tenpai_rate_change": 0, "pairs": [],
        **changes,
    }


def evaluation(training=None, validation=None):
    return {
        "mode": "hanchan", "seed": 7, "rules": "test", "code_sha256": "test",
        "training_passed": True, "validation_passed": True, "accepted": True,
        "training": training or comparison(), "validation": validation or comparison(),
    }


class AutoLearningTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.addCleanup(ai_weights.replace, ai_weights.snapshot())
        log = patch.object(game_log, "LOG_FILE", self.root / "game_logs.jsonl")
        log.start()
        self.addCleanup(log.stop)
        self.current = auto_learning._read_json(ai_weights._PACKAGED_WEIGHTS_FILE)
        self.candidate = {**self.current, "context_profiles": {"example": {"acc_norm": 23}}}
        self.batch = self.enterContext(patch.object(simulation, "run_batch", return_value={
            "games": 12, "rounds": 100, "records": [],
        }))
        self.proposal = self.enterContext(patch.object(learning, "propose_context_weights", return_value={
            "changes": [{"context_key": "example"}], "baseline_weights": self.current,
            "candidate_weights": self.candidate,
        }))
        self.evaluate = self.enterContext(patch.object(learning, "evaluate_hanchan_candidate",
                                                       return_value=evaluation()))

    def read(self, filename):
        return auto_learning._read_json(self.root / filename)

    def cycle(self, run_id="one"):
        return auto_learning.run_cycle(self.root, run_id=run_id)

    def test_publishes_only_after_both_splits_pass_and_remembers_previous(self):
        self.assertEqual("adopted", self.cycle())
        self.assertEqual(self.candidate, self.read("ai_weights.json"))
        self.assertEqual(self.current, self.read("state.json")["previous_weights"])
        self.assertEqual(24, self.evaluate.call_args.kwargs["games"])
        self.assertNotEqual(self.batch.call_args.args[1], self.evaluate.call_args.kwargs["seed"])
        self.assertTrue((self.root / "evaluation.json").is_file())
        self.assertEqual("already_processed", self.cycle())
        self.evaluate.assert_called_once()
        self.batch.assert_called_once()

    def test_unseen_regression_rejects_candidate_even_if_accepted_flag_is_true(self):
        self.evaluate.return_value = evaluation(validation=comparison(deal_in_rate_change=0.1))
        self.assertEqual("rejected", self.cycle())
        self.assertEqual(self.current, self.read("ai_weights.json"))
        self.assertIsNone(self.read("state.json")["previous_weights"])

    def test_rolls_back_and_blocks_identical_candidate(self):
        self.assertEqual("adopted", self.cycle())
        worse = comparison(placement_gain=-0.2, placement_ci95=(-0.4, -0.03))
        with patch.object(learning, "evaluate_hanchan_weights",
                          return_value=evaluation(worse, worse)) as recheck:
            self.assertEqual("rolled_back", self.cycle("two"))
            self.assertEqual((self.current, self.candidate), recheck.call_args.args)
        self.assertEqual(self.current, self.read("ai_weights.json"))
        self.assertEqual(["average_placement"], self.read("cycle.json")["rollback_reasons"])
        self.assertIsNone(self.read("state.json")["previous_weights"])
        self.assertEqual("blocked_candidate", self.cycle("three"))
        self.evaluate.assert_called_once()

    def test_no_rollback_on_one_noisy_split(self):
        self.assertEqual("adopted", self.cycle())
        self.proposal.return_value["changes"] = []
        worse = comparison(deal_in_rate_change=5)
        with patch.object(learning, "evaluate_hanchan_weights",
                          return_value=evaluation(validation=worse)):
            self.assertEqual("no_candidate", self.cycle("two"))
        self.assertEqual(self.candidate, self.read("ai_weights.json"))
        self.assertIsNone(self.read("state.json")["previous_weights"])

    def test_guardrail_rollback_includes_exact_two_point_cutoff(self):
        difference = 2.3 - 0.3
        self.assertLess(difference, 2.0)
        boundary = comparison(deal_in_rate_change=difference)
        self.assertEqual(["deal_in_rate_change"], auto_learning._regression(evaluation(boundary, boundary)))
        below = comparison(deal_in_rate_change=1.99)
        self.assertEqual([], auto_learning._regression(evaluation(boundary, below)))

    def test_incomplete_recheck_leaves_published_state_unchanged(self):
        self.assertEqual("adopted", self.cycle())
        prior_state = self.read("state.json")
        with patch.object(learning, "evaluate_hanchan_weights",
                          return_value=evaluation(validation=comparison(complete=False))):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                self.cycle("two")
        self.assertEqual(prior_state, self.read("state.json"))
        self.assertEqual(self.candidate, self.read("ai_weights.json"))

    def test_rejects_published_weights_that_do_not_match_state(self):
        self.assertEqual("adopted", self.cycle())
        auto_learning._write_json(self.root / "ai_weights.json", self.current)
        with self.assertRaisesRegex(ValueError, "do not match"):
            self.cycle("two")
        self.batch.assert_called_once()

    def test_refreshing_the_published_base_does_not_overwrite_manual_weights(self):
        manual_path = self.root / "manual.json"
        published_path = self.root / "published.json"
        with patch.object(ai_weights, "_WEIGHTS_FILE", manual_path), patch.object(
            ai_weights, "_BASE_WEIGHTS_FILE", published_path
        ):
            auto_learning._write_json(published_path, self.candidate)
            self.assertTrue(ai_weights.load())
            self.assertEqual(self.candidate, ai_weights.snapshot())
            ai_weights.update({"acc_norm": 22.0})
            ai_weights.save()
            refreshed = {**self.current, "acc_norm": 21.0}
            auto_learning._write_json(published_path, refreshed)
            self.assertTrue(ai_weights.load())
            self.assertEqual(22.0, ai_weights.get()["acc_norm"])
            ai_weights.reset_to_default()
            self.assertTrue(ai_weights.load())
            self.assertEqual(ai_weights.DEFAULT_WEIGHTS["acc_norm"], ai_weights.get()["acc_norm"])
            self.assertEqual(refreshed, auto_learning._read_json(published_path))
            manual_path.unlink()
            self.assertTrue(ai_weights.load())
            self.assertEqual(refreshed, ai_weights.snapshot())
