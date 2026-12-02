"""Streamlitの何切る練習画面。"""

import base64
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

from coach import PROMPTS, SEATS, THEMES, TILE_ORDER, analyze_question, load_questions
from game_logic import tile_to_label

_table = components.declare_component("coach_table", path=str(Path(__file__).with_name("coach_table")))


def _start(deck: list[int]) -> None:
    st.session_state.coach_run = {
        "attempt": st.session_state.get("coach_run", {}).get("attempt", 0) + 1,
        "deck": deck,
        "answers": [],
        "picked": None,
    }


def _feedback(question, picked, recommended, metrics, image_url):
    if picked in recommended:
        st.success("妥当な打牌です。")
    else:
        st.warning("この問題では、別の牌を切るほうが条件に合います。")

    def facts(tile):
        if question["theme"] == "defense":
            return "リーチ者の河にある現物" if metrics[tile] else "リーチ者の河にない牌"
        shanten, acceptance = metrics[tile]
        distance = "テンパイ" if shanten == 0 else f"{shanten}シャンテン"
        return f"{distance} / 受け入れ {acceptance}枚"

    reference = picked if picked in recommended else recommended[0]
    chosen_card, recommended_card = st.columns(2)
    for card, heading, tile in (
        (chosen_card, "あなたの選択", picked),
        (recommended_card, "推奨牌" if len(recommended) == 1 else "推奨牌の一例", reference),
    ):
        with card:
            st.write(f"**{heading}：{tile_to_label(tile)}**")
            st.image(base64.b64decode(image_url(tile).split(",")[1]), width=35)
            st.caption(facts(tile))

    other_answers = [tile_to_label(tile) for tile in recommended if tile != reference]
    if other_answers:
        st.caption("同じ条件を満たす別解：" + "、".join(other_answers))

    if question["theme"] == "defense":
        seat = SEATS[question["riichi"]]
        st.write(
            f"{seat}は自分の河にある牌ではロンできません。"
            "この相手以外への安全や、現物以外の牌の危険度までは判定していません。"
        )
    else:
        shanten, acceptance = metrics[reference]
        if metrics[picked][0] > shanten:
            st.write("推奨牌なら、テンパイまでに必要な入れ替えが少なくなります。")
        else:
            st.write(f"シャンテン数が同じなら、手が一歩進む牌が多い打牌を選びます。この局面では最大{acceptance}枚です。")
        st.caption("受け入れは手牌・河・ドラ表示に見えている牌を除いた推定です。ドラの価値や守備はこの問題の採点に含みません。")


def _summary(run, questions):
    answers = run["answers"]
    missed = [number for number, correct in answers if not correct]
    st.subheader(f"練習結果：{len(answers) - len(missed)} / {len(answers)}問")
    results = []
    for theme, label in THEMES.items():
        outcomes = [correct for number, correct in answers if questions[number]["theme"] == theme]
        if outcomes:
            st.write(f"**{label}**：{sum(outcomes)} / {len(outcomes)}問")
            results.append((label, sum(outcomes) / len(outcomes)))
    if missed:
        weakest = min(rate for _, rate in results)
        st.write("復習テーマ：" + "、".join(label for label, rate in results if rate == weakest))
        st.caption("復習候補：" + "、".join(f"問題 {number}" for number in missed))
        st.button("間違えた問題を復習", type="primary", on_click=_start, args=(missed,))


def _save_theme() -> None:
    st.session_state.coach_theme = st.session_state._coach_theme


def render(image_url) -> None:
    questions = load_questions()
    st.title("何切るコーチ")
    st.caption("牌を切る理由がわかる、門前のリーチ麻雀練習。")

    st.session_state.setdefault("_coach_theme", st.session_state.get("coach_theme", "all"))
    selected_theme = st.selectbox(
        "練習テーマ", ["all", *THEMES], format_func=lambda key: THEMES.get(key, "全20問"),
        key="_coach_theme", on_change=_save_theme,
    )
    deck = [number for number, question in questions.items()
            if selected_theme == "all" or question["theme"] == selected_theme]
    running = st.session_state.get("coach_run")
    st.button("練習を始める" if running is None else "選んだテーマでやり直す",
              on_click=_start, args=(deck,))
    if running is None:
        st.info("牌効率では受け入れを、守備ではリーチ者の現物を見つけます。打牌後に根拠を確認できます。")
        return

    deck = running["deck"]
    position = len(running["answers"])
    if position == len(deck):
        _summary(running, questions)
        return

    number = deck[position]
    question = questions[number]
    metrics, recommended = analyze_question(question)
    picked = running["picked"]
    st.progress(position / len(deck), text=f"{position + 1} / {len(deck)}問目 · {THEMES[question['theme']]}")
    st.subheader(f"問題 {number}：{PROMPTS[question['theme']]}")

    def asset(tile):
        return {"id": tile, "label": tile_to_label(tile), "src": image_url(tile)}

    def assets(tiles):
        return [asset(tile) for tile in tiles.split()]

    round_wind = "東" if question["round"] <= 4 else "南"
    discarded = _table(
        round=f"{round_wind}{(question['round'] - 1) % 4 + 1}局",
        remaining=question["wall"],
        dora=assets(question["dora"]),
        seats=[
            {"label": seat, "score": question["scores"][index],
             "river": assets(question["rivers"][index]), "riichi": index == question["riichi"]}
            for index, seat in enumerate(SEATS)
        ],
        hand=[asset(tile) for tile in sorted(question["hand"].split(), key=TILE_ORDER.__getitem__)],
        picked=picked,
        recommended=recommended if picked else [],
        key=f"coach_table_{running['attempt']}_{position}",
    )
    if picked is None and discarded in metrics:
        running["picked"] = discarded
        st.rerun()
    if picked:
        _feedback(question, picked, recommended, metrics, image_url)

        def next_question():
            running["answers"].append((number, picked in recommended))
            running["picked"] = None

        st.button("結果を見る" if position + 1 == len(deck) else "次の問題",
                  type="primary", on_click=next_question)
