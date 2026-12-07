"""Run one bounded self-play, validation, and publication cycle."""

import argparse
import hashlib
import json
import os
import random
import secrets
from pathlib import Path

import ai_weights
import game_log
import learning
import simulation

STATE_VERSION = 1
SPLITS = ("training", "validation")
REGRESSION_MARGIN_PP = 2.0


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: dict) -> None:
    pending = path.with_suffix(".tmp")
    pending.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    pending.replace(path)


def _fingerprint(weights: dict) -> str:
    return hashlib.sha256(json.dumps(weights, sort_keys=True).encode()).hexdigest()


def _regression(evaluation: dict) -> list[str]:
    left, right = (evaluation[name] for name in SPLITS)
    if not all(split["complete"] and split["games"] >= learning.MIN_HANCHAN_GAMES
               for split in (left, right)):
        raise ValueError("Incomplete post-adoption hanchan comparison")

    reasons = []
    if all(split["placement_gain"] <= -learning.MIN_PLACEMENT_GAIN
           and split["placement_ci95"][1] < 0 for split in (left, right)):
        reasons.append("average_placement")
    if all(split["score_ci95"][1] < 0 for split in (left, right)):
        reasons.append("average_score")
    for metric, direction in (("last_place_rate_change", 1), ("deal_in_rate_change", 1),
                              ("late_tenpai_rate_change", -1)):
        if all(split[metric] is not None and round(direction * split[metric], 9) >= REGRESSION_MARGIN_PP
               for split in (left, right)):
            reasons.append(metric)
    return reasons


def _evaluation_summary(evaluation: dict) -> dict:
    return {
        "seed": evaluation["seed"],
        "rules": evaluation["rules"],
        "code_sha256": evaluation["code_sha256"],
        "accepted": evaluation["accepted"],
        **{name: {key: val for key, val in evaluation[name].items() if key != "pairs"}
           for name in SPLITS},
    }


def _progress(split: str, finished: int, total: int) -> None:
    if finished == 1 or finished % 4 == 0 or finished == total:
        print(f"{split}: {finished}/{total} hanchan pairs", flush=True)


def run_cycle(state_dir: Path, *, run_id: str, self_play_games: int = 12) -> str:
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "state.json"
    weights_path = state_dir / "ai_weights.json"
    if state_path.exists():
        state = _read_json(state_path)
        if state["version"] != STATE_VERSION:
            raise ValueError("Unsupported learning state version")
        if state["last_run_id"] == run_id:
            return "already_processed"
        current = _read_json(weights_path)
        if state["weights_sha256"] != _fingerprint(current):
            raise ValueError("Published weights do not match learning state")
    else:
        if weights_path.exists():
            raise ValueError("Published weights exist without learning state")
        state = {"version": STATE_VERSION, "previous_weights": None, "blocked_weights": []}
        current = _read_json(ai_weights._PACKAGED_WEIGHTS_FILE)

    seeds = random.Random(secrets.randbits(128))
    self_play_seed, candidate_seed, recheck_seed = seeds.sample(range(2**63 - 1), 3)
    data_dir = game_log.LOG_FILE.parent
    audit = {"run_id": run_id, "before": _fingerprint(current), "self_play_seed": self_play_seed}
    status = "no_candidate"
    if state["previous_weights"] is not None:
        previous = state["previous_weights"]
        print("Rechecking published weights against the previous version", flush=True)
        evaluation = learning.evaluate_hanchan_weights(
            previous, current, seed=recheck_seed, games=learning.MIN_HANCHAN_GAMES,
            progress=_progress,
        )
        reasons = _regression(evaluation)
        _write_json(data_dir / "recheck.json", evaluation)
        audit["recheck"] = _evaluation_summary(evaluation)
        if reasons:
            audit["rollback_reasons"] = reasons
            state["blocked_weights"].append(_fingerprint(current))
            current = previous
            status = "rolled_back"
        state["previous_weights"] = None

    print(f"Generating {self_play_games} self-play games", flush=True)
    ai_weights.replace(current)
    batch = simulation.run_batch(
        self_play_games, self_play_seed, run_id=run_id, include_records=True, require_complete=True,
    )
    audit["games"] = batch["games"]
    audit["rounds"] = batch["rounds"]
    if status != "rolled_back":
        proposal = learning.propose_context_weights(batch["records"], base_weights=current)
        candidate = proposal["candidate_weights"]
        if proposal["changes"]:
            if _fingerprint(candidate) in state["blocked_weights"]:
                status = "blocked_candidate"
            else:
                print("Comparing candidate on two fresh hanchan splits", flush=True)
                evaluation = learning.evaluate_hanchan_candidate(
                    proposal, seed=candidate_seed, games=learning.MIN_HANCHAN_GAMES,
                    progress=_progress,
                )
                _write_json(data_dir / "evaluation.json", evaluation)
                audit["evaluation"] = _evaluation_summary(evaluation)
                audit["changes"] = proposal["changes"]
                if learning.passed_hanchan_gate(evaluation):
                    state["previous_weights"] = current
                    current = candidate
                    status = "adopted"
                else:
                    status = "rejected"

    state["last_run_id"] = run_id
    state["weights_sha256"] = _fingerprint(current)
    audit.update(status=status, after=state["weights_sha256"])
    _write_json(state_dir / "cycle.json", audit)
    _write_json(weights_path, current)
    _write_json(state_path, state)
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--run-id", required=True)
    args = parser.parse_args()
    if not os.environ.get("MAHJONG_DATA_DIR"):
        parser.error("set MAHJONG_DATA_DIR to an isolated log directory")
    print(run_cycle(args.state_dir, run_id=args.run_id))


if __name__ == "__main__":
    main()
