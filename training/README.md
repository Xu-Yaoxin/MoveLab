# Refit the win, draw and loss models

The recommender uses the weights in [model.json](../model.json). Training is optional. These scripts start from games with labelled continuation counts and a recorded principal line. The historical game archive, traces and training records are excluded from this release.

## Run the synthetic example

Run these commands from the repository root in a Python 3.11 virtual environment. The example generates 20 games with legal moves, synthetic scores and invented labels. It checks file formats, fitting, calibration and metric generation without Stockfish. Its metrics have no chess interpretation.

```sh
python -m pip install -r training/requirements.txt
mkdir -p runs
run=$(mktemp -d runs/wdl.XXXXXXXX)
python training/toy.py "$run/records.jsonl"
python training/prepare.py "$run/records.jsonl" "$run/inputs.jsonl"
python training/train.py "$run/inputs.jsonl" "$run/fit"
```

The new directory contains `model.json` and `metrics.json`. Each script refuses to overwrite its target. The recommender checks the bundled weights and feature code against their recorded hashes. A local refit leaves the released recommender unchanged.

## Prepare real data

Supply one JSON object per line. Each source game belongs to a single split. Use the synthetic records above to inspect the exact schema.

| Field | Meaning |
| --- | --- |
| `id`, `part` | Unique source identifier and one of `fit`, `cal`, `dev`. |
| `initial_fen`, `prefix`, `fen` | Starting FEN, array of UCI moves and the resulting decision FEN in python-chess format. |
| `move` | The original legal move at the decision point, in UCI notation. |
| `counts` | Integer wins, draws and losses in that order, for the player who made the move. Use 16 completed continuations after that move. |
| `steps` | The deterministic principal line after the move. Record 60 plies or stop at a terminal position. Use an empty list for a move that ends the game immediately. |

Each step records `uci`, the first-ranked reply (`rank` equal to 1), the number of eligible replies (`eligible`, from 1 to 3), and the integer score `cp` from the original player's perspective. Set `capture`, `check` and `repeat` to booleans. Check and second-occurrence repetition refer to the position after the reply. Set `outcome` to null until termination, then use the white-perspective game result. The feature extractor expects trusted step metadata. It does not repeat the engine searches.

## Training contract

The published weights used 12,000 fitting, 2,000 calibration and 2,000 development games from the [Lichess January 2013 archive](https://database.lichess.org/). Historical labels came from randomized Stockfish 17.1 continuations at 4,096 nodes per ply. The continuation policy retained up to three replies within 60 centipawns of the best score, with relative weights 97, 2 and 1 in rank order.

[prepare.py](prepare.py) applies the same [feature extractor](../features.py) to the first 20, 40 and 60 plies of each recorded line. [train.py](train.py) fits a six-feature board baseline and a 41-feature trajectory model. Both use multinomial logistic regression with L2 regularization, C of 4 and the L-BFGS solver. Each outcome receives its observed frequency divided by three as its weight per snapshot. Rule-determined predictions bypass fitting. Temperature is chosen by calibration log loss over 0.70 through 1.40 in increments of 0.01. The exported weights already include this adjustment.

The report gives Brier score, log loss, top-class calibration error and class-specific error by depth and split. The development metrics describe predicted probabilities for a given move. Measuring the effect of selecting a move requires separate paired continuations.

The historical processed inputs are needed to reproduce the exact weights. Their SHA-256 is recorded under `training` in the bundled model. The synthetic example exercises the same fitting routine with different inputs.
