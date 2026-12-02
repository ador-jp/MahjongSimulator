"""門前の何切る教材。対局結果やAIの重みではなく、見えている根拠で採点する。"""

from collections import Counter
from functools import lru_cache
import json
from pathlib import Path

from game_logic import calculate_shanten, calculate_shanten_14

SEATS = ("自分", "下家", "対面", "上家")
THEMES = {"efficiency": "牌効率", "defense": "リーチへの守備"}
PROMPTS = {
    "efficiency": "何を切るとシャンテン数が最小になりますか？ 同じなら、受け入れが最も多い牌を選んでください。",
    "defense": "リーチ者の河を見て、その相手にロンされない牌（現物）を1つ切ってください。",
}
TILES = tuple(f"{number}{suit}" for suit, limit in zip("mpsz", (9, 9, 9, 7))
              for number in range(1, limit + 1))
TILE_ORDER = {tile: index for index, tile in enumerate(TILES)}


@lru_cache(maxsize=1)
def load_questions() -> dict:
    data = json.loads(Path(__file__).with_name("coach_questions.json").read_text(encoding="utf-8"))
    return {question["id"]: question for question in data}


def _efficiency(hand: list[str], visible: Counter, discard: str) -> tuple[int, int]:
    remaining = hand.copy()
    remaining.remove(discard)
    shanten = calculate_shanten(remaining)
    acceptance = sum(
        4 - visible[tile]
        for tile in TILES
        if visible[tile] < 4 and calculate_shanten_14(remaining + [tile]) < shanten
    )
    return shanten, acceptance


def analyze_question(question: dict) -> tuple[dict, tuple[str, ...]]:
    hand = question["hand"].split()
    options = sorted(set(hand), key=TILE_ORDER.__getitem__)
    if question["theme"] == "defense":
        river = question["rivers"][question["riichi"]].split()
        metrics = {tile: tile in river for tile in options}
        return metrics, tuple(tile for tile in options if metrics[tile])

    visible = Counter(hand + question["dora"].split())
    for river in question["rivers"]:
        visible.update(river.split())
    metrics = {tile: _efficiency(hand, visible, tile) for tile in options}
    best = min(metrics.values(), key=lambda outcome: (outcome[0], -outcome[1]))
    return metrics, tuple(tile for tile in options if metrics[tile] == best)
