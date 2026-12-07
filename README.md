# MahjongSimulator

**A self-learning riichi mahjong AI — built to become a coach that teaches beginners *why*, not just *what*.**

Riichi mahjong is famously hard to learn by feel. There is no single "right" discard you can memorize: the best move changes with your hand, the discards on the table, the score situation, and who has declared riichi. Strong mahjong AI already exists, but it only hands you the answer. This project has a different goal:

> An AI that learns from millions of self-play games, always picks the optimal discard — and explains the theory behind it in plain language, so a beginner who studies with it actually gets better.

This repository is the engine room of that coach: a full mahjong engine, a headless self-play simulator, a decision-analysis pipeline that extracts *good* and *bad* decisions with concrete reasons, and a conservative learning loop that only adopts AI tuning after it survives validation on unseen data.

日本語の説明は下部にあります。

## What exists today

- **Full 4-player riichi mahjong engine** (`game_logic.py`) — shanten calculation, tile efficiency (ukeire), dora, safety evaluation against each opponent, and situational corrections. Handles pon / chi / kan, riichi, tsumo and ron.
- **Playable app + learning dashboard** (`app.py`, Streamlit) — a game UI with tile images, plus a high-speed AI learning dashboard: game speed, games played, late-game tenpai rate, deal-in rate, result and placement graphs, diagnostics, tuning proposals, and JSON export.
- **Headless self-play simulation** (`simulation.py`) — reproducible fixed-seed games, plus continuous runs that keep adding random-seed hanchan while switched on. Rendering and sleeps are kept out of the fast path.
- **Decision logging** (`game_log.py`) — every game is recorded as JSONL with its run id, seed, the exact AI weights used, hands, discards, scores, dora indicators, the situation category, the chosen tile, and the top alternative candidates. Logs are read in a streaming fashion, never loaded whole into memory.
- **Situation classification** (`decision_context.py`) — each decision is categorized by game phase (early / middle / late) × riichi pressure (none / one / multiple) × distance to tenpai × score position (leading / close / trailing), so learning and explanations can be per-situation instead of one-size-fits-all.
- **Learning with adoption gates** (`learning.py`) — compares candidates against the current AI on matched hanchan seeds, with a separate held-out set. Average placement and score must improve without worsening last-place, deal-in, or late-game tenpai rates. The dashboard keeps manual approval; the scheduled run uses the [same gate to publish weights automatically](#auto-learning).
- **A real dataset** — about **3.9 GB of self-play game logs** have been accumulated locally. They are not in this repository (GitHub file-size limits); the code regenerates them.

## Why the explanations are the point

The analysis pipeline already produces explanations in the form a teacher needs: for a given decision it can show the concrete hand, the discards on the table, the tile that was chosen, the alternative that should have been chosen, and the reason — grouped by the situation the player was in. Turning those analyzed decisions into beginner-friendly lessons is the product this simulator exists to feed.

## Hanchan A/B

After generating a situational weight proposal in the learning dashboard, run **同一seedの半荘A/Bを実行**. The headless model plays closed-hand East–South games (no calls or honba payments). The candidate and current AI share each match seed, starting dealer and opponents. The focused seat's starting wind is balanced across pairs, and each game carries scores across rounds.

Four pairs per split are enough to check the flow, not to adopt a candidate. Adoption requires at least 24 pairs per split, a mean placement gain of at least 0.05, a positive lower bound of the paired 95% interval, a higher mean score, and no regression on the listed guardrails. Choose the final sample size and a fresh benchmark seed before inspecting held-out results. Export the result JSON for both splits' seeds, seats, weights, estimates, and code fingerprint; re-running with the same inputs reproduces the comparison. The original independent-round evaluator remains available for smoke tests only.

## Quick start

Requirements: Python 3.11+ (developed on 3.13).

```sh
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Run the tests:

```sh
python -m unittest discover -v
```

## Auto learning

[Mahjong Auto Learning](https://github.com/ador-jp/MahjongSimulator/actions/workflows/mahjong-auto-learning.yml) runs daily (02:17 JST, subject to GitHub scheduling) or on **Run workflow** from the default branch. This public repository uses free standard GitHub-hosted runners; no Streamlit server or paid VM is needed. GitHub can disable a public repository's schedule after 60 days with no repository activity; re-enable it in Actions if needed. To pause learning, disable this workflow in Actions.

- Each run logs 12 synthetic self-play hanchan with the current published weights and builds a candidate from those games. Full self-play logs and paired evaluations are kept as Actions artifacts for 14 days.
- The candidate is only adopted if it passes the same hanchan gate as the dashboard, with 24 matched pairs per split and a fresh unseen split. If every candidate fails, the published weights stay unchanged.
- The next run compares a newly adopted model against its predecessor on fresh seeds. It rolls back if both splits confirm worse placement or score, or if the same guardrail worsens by at least 2 percentage points in both. The daily decision and model versions are recorded in the `ai-learning-state` branch's history; the job does not change `main`.

To play with the published model once the first run has published it, use this instead of the standard Streamlit startup. It fetches the latest model on each launch. Manually adopting weights or resetting to defaults in the dashboard creates a local override that persists across restarts; remove `.venv/mahjong-model/manual.json` to resume using the published model.

```sh
mkdir -p .venv/mahjong-model &&
  curl --fail --silent --show-error --location \
    https://raw.githubusercontent.com/ador-jp/MahjongSimulator/ai-learning-state/ai_weights.json \
    --output .venv/mahjong-model/published.json &&
  MAHJONG_BASE_WEIGHTS_FILE="$PWD/.venv/mahjong-model/published.json" \
  MAHJONG_WEIGHTS_FILE="$PWD/.venv/mahjong-model/manual.json" streamlit run app.py
```

This measures improvement against the previous model under the closed-hand simulator rules, not against real players. It does not guarantee that the AI always improves.

## 何切るコーチ

アプリを開くと練習画面が表示されます。牌効率・リーチへの守備の各10問から選び、卓の手牌をクリック・タップ、またはキーボードで選択します。回答後に根拠と同等の別解が表示され、最後に間違えた問題だけを復習できます。元の対局と学習レポートは、サイドバーの「対局・AI学習」にあります。

教材は門前の自己対局から切り出した局面です。牌効率は最小シャンテンと見えている牌を除いた受け入れ枚数で、守備は特定のリーチ者に対する現物で採点します。対局結果やAIの重みは教材の答えに使いません。練習結果はそのセッション内だけで保持します。

## Project layout

| File | Role |
| --- | --- |
| `game_logic.py` | Mahjong rules and discard evaluation (shanten, efficiency, safety, situational corrections) |
| `simulation.py` | Fixed-seed and continuous headless self-play |
| `game_log.py` | JSONL game records, aggregation, diagnostics, tuning proposals, audit history |
| `decision_context.py` | Classifies a decision into a learnable situation category |
| `learning.py` | Good/bad decision extraction, per-situation weight candidates, A/B + unseen-seed validation gates |
| `auto_learning.py` | Bounded self-play, gated adoption, and post-adoption rollback for the scheduled workflow |
| `ai_weights.py` | AI evaluation weights and JSON persistence (`ai_weights.json`) |
| `app.py` | Streamlit game UI and AI learning dashboard |
| `analyze_logs.py` | Standalone log analysis |
| `test_game_logic.py` / `test_simulation.py` | Regression tests (discard evaluation; recording, score conservation, analysis/adoption flow) |
| `images/` | Tile images used by the UI |
| `tile_hover_component/` | Streamlit component for tile hover details |

## Design principles

- **Reproducibility first** — the same seed and the same weights always replay the same game.
- **Score conservation** — at the end of every hand, the four scores plus uncollected riichi sticks total exactly 100,000 points. The tests enforce it.
- **No unmeasured "improvements"** — a tuning change is never claimed to help until it passes both the same-seed A/B comparison and the unseen-seed validation.
- **No unconditional weight changes** — both dashboard approval and scheduled adoption require the hanchan gate and leave an audit record.
- **Stable log format** — the JSONL record format and public functions are kept backward compatible so old logs stay analyzable.

## Roadmap

- Review the starter questions with experienced players and measure the coaching flow on unplayed questions.
- Publish the coach as a web app and add review of a player's own decisions.
- Scale self-play and per-situation tuning, with the same validation gates, and publish the results.

## 日本語

麻雀は「感覚」で覚えるのが難しいゲームです。手牌、河、点数状況、リーチの有無で最適な打牌が変わるため、丸暗記では上達しません。強い麻雀AIはすでに存在しますが、返してくれるのは「答え」だけです。このプロジェクトの目的は違います。

**自己対局で学習し、常に最適な打牌を選び、その理由を理論として分かりやすく解説してくれるAI。** それを教材に学べば、初心者でも上手くなれる——その「先生」を作るための土台が、このリポジトリです。

現在の構成:

- 4人打ちリーチ麻雀の完全な対局エンジン（シャンテン、受け入れ、ドラ、安全度、状況補正、鳴き・リーチ・ツモ・ロン対応）
- Streamlit製の対局画面と、高速AI学習ダッシュボード（速度、局数、終盤聴牌率、放銃局率、結果・順位グラフ、診断、調整案）
- seed固定で再現可能な対局と、ランダムseedで継続するヘッドレス自己対局シミュレーション
- 判断の記録:手牌・河・点数・ドラ・局面カテゴリ・選択牌・上位候補をJSONLに保存（ローカルには約3.9GBの対局ログが蓄積。容量の都合でリポジトリには含みません）
- 局面分類:序盤/中盤/終盤 × リーチ圧 × テンパイまでの距離 × 点数位置
- 検証ゲート付き学習: 東南戦・門前の半荘A/Bで、調整用と未使用seedを分けて検証。画面での採用は手動のままです。[定期運転](#auto-learning)ではアプリを開かず毎日自己対局し、検証を通った重みだけを別ブランチに公開。翌回の再検証で悪化が確認された場合は前の重みに戻します

起動方法とテストは上部の Quick start を参照してください。

## Status

Personal research project, under active development. The simulator, analysis, gated learning loop, and 20-question beginner coach are available locally.
