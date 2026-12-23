"""Check V69 decisions, rule handling, and separation of history from later play."""
from pathlib import Path
import json
import math
import subprocess
import sys

import chess

if not __debug__:
    raise SystemExit("Run tests without -O.")
root = Path(__file__).resolve().parents[1]
cmd = [sys.executable, "-IBu", str(root / "recommend.py")]
valid = {
    "single": {"fen": "7k/8/5K2/8/8/8/8/7R b - - 0 1"},
    "mate": json.loads((root / "examples/position.jsonl").read_bytes()),
    "promotion": {"fen": "8/7P/8/8/8/6K1/p7/4k3 w - - 0 1"},
    "castling": {"fen": "r3k2r/pp3ppp/8/8/8/8/PP3PPP/R3K2R w KQkq - 0 1"},
    "en_passant": {"prefix": "e2e4 a7a6 e4e5 d7d5".split()},
    "repetition": {"prefix": "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6".split()},
    "prefix": json.loads((root / "examples/history.jsonl").read_bytes()),
    "pgn": {"pgn": "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 *", "ply": 6},
}
payload = "".join(json.dumps(entry) + "\n" for entry in valid.values()).encode()
raw = subprocess.check_output(cmd, input=payload, timeout=240)
outputs = dict(zip(valid, map(json.loads, raw.splitlines()), strict=True))
for key, row in outputs.items():
    board = chess.Board(row["fen"])
    move = board.parse_uci(row["choice"])
    assert row["model"] == "V69" and move in board.legal_moves
    assert board.san(move) == row["san"] and row["choice"] in row["finalists"]
    assert row["complete_history"] == ("fen" not in valid[key])
    assert len(row["wdl"]) == 3 and all(0 <= p <= 1 for p in row["wdl"])
    assert math.isclose(sum(row["wdl"]), 1.0)
    assert 0 < row["requested"] <= 2_166_784 and row["nodes"] > 0
    assert len(row["order"]) <= 16 and len(row["items"][row["choice"]]) == 4
    if key == "single":
        assert board.legal_moves.count() == 1
    if key == "mate":
        assert row["san"] == "Qg7#" and row["wdl"] == [1.0, 0.0, 0.0]
    if key == "promotion":
        assert sum(bool(action.promotion) for action in board.legal_moves) == 4
    if key == "castling":
        assert any(board.is_castling(action) for action in board.legal_moves)
    if key == "en_passant":
        assert board.has_legal_en_passant()
assert outputs["prefix"] == outputs["pgn"]
rejected = [
    {"prefix": [], "original": "e2e4"},
    {"prefix": [], "seed": 1},
    {"prefix": [], "id": "x"},
    {"prefix": ["e2e5"]},
    {"prefix": "g1f3 g8f6 f3g1 f6g8 g1f3 g8f6 f3g1".split()},
    {"fen": "7k/6Q1/5K2/8/8/8/8/8 b - - 0 1"},
    {"pgn": "1. e9 *"},
    {"prefix": [], "fen": chess.STARTING_FEN},
]
for request in rejected:
    run = subprocess.run(cmd, input=json.dumps(request).encode(), capture_output=True, timeout=30)
    assert run.returncode and not run.stdout, request
print(f"V69 passed {len(valid)} position checks and rejected {len(rejected)} invalid inputs.")
