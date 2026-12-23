"""Create synthetic input for a pipeline smoke test. No engine or game archive is used."""
import argparse
import json
from pathlib import Path
import random

import chess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("records", type=Path, help="New file for synthetic JSONL records")
args = parser.parse_args()
rng = random.Random(6901)
starts = (chess.STARTING_FEN, "4k3/1pp3p1/8/8/8/8/1PP3P1/4K3 w - - 0 1")
with args.records.open("x", encoding="utf-8") as dest:
    for i, part in enumerate(["fit"] * 12 + ["cal"] * 4 + ["dev"] * 4):
        initial = starts[i % 2]
        pos = chess.Board(initial)
        prefix = []
        for _ in range(4 + i % 5):
            action = rng.choice(sorted(pos.legal_moves, key=chess.Move.uci))
            prefix.append(action.uci())
            pos.push(action)
        fen = pos.fen()
        move = rng.choice(sorted(pos.legal_moves, key=chess.Move.uci))
        pos.push(move)
        # Use legal moves with synthetic scores and soft labels for a plumbing check.
        strength = (i % 5) - 2
        counts = [6 + strength, 4, 6 - strength]
        steps = []
        while len(steps) < 60 and not pos.outcome(claim_draw=True):
            action = rng.choice(sorted(pos.legal_moves, key=chess.Move.uci))
            capture = pos.is_capture(action)
            eligible = min(3, pos.legal_moves.count())
            pos.push(action)
            outcome = pos.outcome(claim_draw=True)
            steps.append(dict(uci=action.uci(), rank=1, eligible=eligible,
                              cp=40 * strength + rng.randint(-60, 60),
                              capture=capture, check=pos.is_check(), repeat=pos.is_repetition(2),
                              outcome=outcome.result() if outcome else None))
        record = dict(id=f"toy-{i:02}", part=part, initial_fen=initial, prefix=prefix,
                      fen=fen, move=move.uci(), counts=counts, steps=steps)
        dest.write(json.dumps(record, separators=(",", ":")) + "\n")
print(f"[SAVED] {args.records} synthetic sources=20")
