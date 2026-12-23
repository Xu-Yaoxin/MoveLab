# MoveLab · V69

**Single Move Analysis in Chess with Learned Value Prediction and Automated Validation**

MoveLab asks what would happen if a player changed just one move. It recommends a legal move from the history available at the decision point, then estimates the effect of that choice by playing out both branches under matched conditions.

This repository is the **V69 research snapshot**. It includes the command-line recommender, frozen model, training scripts, paired evaluator and tests. It runs locally on CPU. The full research archive, historical experiments and external engine binaries are excluded.

## Quick start

Use Python 3.11 and a [Stockfish 17.1 executable](https://github.com/official-stockfish/Stockfish/releases/tag/sf_17.1) built for your machine. Extract the engine and set `MOVELAB_ENGINE` to the executable file. You can omit the export if `stockfish` on your PATH already refers to that version.

```sh
git clone --branch v69 https://github.com/Xu-Yaoxin/MoveLab.git
cd MoveLab
python3.11 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
export MOVELAB_ENGINE="/absolute/path/to/stockfish"

mkdir -p out
python recommend.py < examples/position.jsonl > out/decision.jsonl
python -c 'import json; r=json.load(open("out/decision.jsonl")); print(r["choice"], r["san"], r["wdl"])'
```

The first example is a constructed mate in one. White moves the queen from g6 to g7. The expected output is `g6g7 Qg7# [1.0, 0.0, 0.0]`.

### Compare against a recorded move

Save the recommendation first. Supply the original move to the evaluator separately, in UCI notation. This keeps the original move out of candidate generation and scoring.

```sh
python evaluate.py --position examples/position.jsonl \
  --recommendation out/decision.jsonl --original g6f7 \
  --games 8 --seed 100 > out/paired.json
python -c 'import json; r=json.load(open("out/paired.json")); print([(k,v["original_wdl"],v["recommended_wdl"]) for k,v in r["budgets"].items()])'
```

In this example `g6f7` produces stalemate, while `g6g7` delivers checkmate. Each budget reports `DDDDDDDD` and `WWWWWWWW`. Both moves end the game immediately. This checks how the evaluator scores draws and wins.

For a nonterminal example, the next command pair compares the recommendation after `1. e4 e5 2. Nf3 Nc6 3. Bb5 a6` with the exchange `4. Bxc6`. Two seeds are enough to demonstrate the workflow. A single position with a few seeds cannot establish a reliable improvement.

```sh
python recommend.py < examples/history.jsonl > out/opening.jsonl
python evaluate.py --position examples/history.jsonl \
  --recommendation out/opening.jsonl --original b5c6 \
  --games 2 --seed 100 > out/opening-pairs.json
```

## Inputs and outputs

The recommender reads one JSON object per line and writes one JSON record per line. The evaluator takes exactly one position and its saved recommendation. Keep assertions enabled.

| Input mode | Example | History available |
| --- | --- | --- |
| UCI moves | `{"prefix":["e2e4","e7e5"]}` | From the starting position or an optional `initial_fen` |
| PGN | `{"pgn":"1. e4 e5 2. Nf3 *","ply":2}` | First two half-moves in this example. Omit `ply` to use the complete main line. |
| FEN | `{"fen":"7k/8/5KQ1/8/8/8/8/8 w - - 0 1"}` | Board state only. Earlier repetitions cannot be recovered. |

Use standard chess positions where a decision remains. The input validator rejects terminal positions, illegal histories and additional fields such as original moves, identifiers or evaluation seeds. In PGN mode the full notation is checked for validity and only the prefix through the chosen ply is evaluated.

- **Decision** — `choice` is UCI, `san` is standard algebraic notation and `wdl` contains predicted win, draw and loss probabilities from the original mover's perspective.
- **Evidence** — `pool`, `finalists`, `items` and `history` record candidates, explored paths and reasons to stop searching. A skipped path has no prediction. The output supports the top choice only.
- **Cost** — `requested` is the search allowance used, capped at 2,166,784 nodes per recommendation. `nodes` is Stockfish's reported count and can slightly exceed the request.
- **Identity** — `history_sha256` binds the input to its starting board and ordered moves. The evaluator checks this alongside the FEN. Both programs record the engine executable's SHA-256.
- **Paired outcomes** — each entry under `budgets` includes both W/D/L sequences, net wins, percentage-point difference, relative change, moves and query traces. Relative change is null when the original move records zero wins. A draw stays in the denominator.

Without a recorded move or an independently stated intention, use the recommendation alone. A game record's historical result cannot substitute for repeated play from that position.

## How the decision is made

1. [Reconstruct the game](position.py) and collect legal candidates from [three root searches](search.py). Immediate checkmates take priority.
2. In the [middlegame](middle.py), consider a tactical alternative for the fourth slot. With ten or fewer pieces, the [endgame rules](end.py) can reserve a candidate based on pawn races, king geometry or defensive resources.
3. Explore at most 20 half-moves per path under four probe budgets of 4,096, 5,461, 6,827 and 8,192 nodes. A [41-feature model](features.py) uses the visible trajectory to [predict win, draw and loss](predict.py). The bundled [weights](model.json) also contain the six-feature board baseline used in training.
4. [Select one move](recommend.py). Middlegames use mean win probability. In endgames, a challenger must remain ahead when each path is left out in turn. Search stops early when even an optimistic bound cannot change the decision.
5. [Evaluate independently](evaluate.py). Restart both branches from the decision point. After each first move, two equally configured Stockfish 17.1 processes take over White and Black. The evaluation budgets are 5,120 and 7,168 nodes per half-move. The same recommendation is used at both budgets.

Each continuation samples from up to three replies within 60 centipawns of the best, with relative weights 97, 2 and 1. The branches use matched randomness by seed, relative ply and side. Matching first moves reuse a single continuation. Claimable draws are taken. An unfinished continuation at the 2,000-ply limit stops evaluation without a score.

## Training and verification

See the [training guide](training/README.md) for the input schema, synthetic example, fitting procedure and calibration metrics. The historical training labels used 16 continuations per original move at 4,096 nodes per ply. The model was fitted on 12,000 games and calibrated on another 2,000, with 2,000 for development, from the [January 2013 Lichess archive](https://database.lichess.org/).

```sh
python tests/test_recommend.py
python tests/test_evaluate.py
```

The tests exercise legal moves, promotion, castling, en passant, draw claims, PGN truncation, mismatched histories, both player colors, paired scoring and replay. The code checks the bundled model and feature hashes. Keep their original line endings. Stockfish binaries can produce different traces across builds and architectures.

### Scope of the recorded results

On 256 development positions from March 2013, the original move won 1,621 of 4,096 paired outcomes (39.58%) and the selected move won 1,785 (43.58%). These positions contributed to method selection. The absolute difference was **4.00 percentage points**. On this set, V69 retained the unpruned decision and its probabilities while using **12.60% fewer search nodes**.

Before release, the packaged recommender reproduced the archived V69 decisions, probabilities and search traces on all 256 positions using the original Apple Silicon engine build. The archived records are outside this code release. The comparison measures engine continuations under the stated settings. Superiority over direct search and gains for human players remain open questions.

## Citation

Use the [V69 snapshot](https://github.com/Xu-Yaoxin/MoveLab/tree/v69) for a stable reference. Include the commit identifier when citing an exact checkout.

Xu-Yaoxin. 2026. *MoveLab: Single Move Analysis in Chess with Learned Value Prediction and Automated Validation*. Version V69. Computer software. https://github.com/Xu-Yaoxin/MoveLab/tree/v69

[python-chess](https://github.com/niklasf/python-chess) provides chess rules and UCI communication. [Stockfish](https://github.com/official-stockfish/Stockfish) runs as a separate engine. Both dependencies retain their respective licenses.
