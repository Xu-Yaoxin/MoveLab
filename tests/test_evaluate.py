"""Standalone paired-continuation checks. Run with python tests/test_evaluate.py."""

import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import chess


if not __debug__:
    raise SystemExit("Run tests without -O.")

base = Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    position = Path(directory) / "input.jsonl"
    lock = Path(directory) / "decision.jsonl"
    command = [
        sys.executable,
        "-B",
        str(base / "evaluate.py"),
        "--position",
        str(position),
        "--recommendation",
        str(lock),
        "--games",
        "2",
        "--seed",
        "100",
        "--original",
    ]
    for board, mate, draw, check in (
        (chess.Board("7k/8/5KQ1/8/8/8/8/8 w - - 0 1"), "g6g7", "g6f7", "g6h6"),
        (chess.Board("7K/8/5kq1/8/8/8/8/8 b - - 0 1"), "g6g7", "g6f7", "g6h6"),
    ):
        position.write_text(json.dumps({"fen": board.fen()}), encoding="utf-8")
        raw = json.dumps([board.fen(), []], separators=(",", ":")).encode()
        record = {
            "model": "V69",
            "choice": mate,
            "fen": board.fen(),
            "history_sha256": hashlib.sha256(raw).hexdigest(),
        }
        lock.write_text(json.dumps(record), encoding="utf-8")
        for original in (draw, mate, check):
            result = json.loads(subprocess.check_output(command + [original]))
            assert result["mover"] == ("white" if board.turn else "black")
            assert set(result["budgets"]) == {"5120", "7168"}
            for block in result["budgets"].values():
                assert block["recommended_wdl"] == "WW"
                assert len(block["games"]) == (2 if original == mate else 4)
                if original == draw:
                    assert block["original_wdl"] == "DD"
                    assert block["delta_pp"] == 100 and block["relative_pct"] is None
                if original == mate:
                    assert block["delta_wins"] == 0 and not block["queries"]
                if original == check:
                    assert block["queries"]
                assert {g["seed"] for g in block["games"]} == {100, 101}
                for game in block["games"]:
                    replay = board.copy()
                    replay.push_uci(game["action"])
                    for index, rank, uci in zip(
                        game["path"], game["ranks"], game["moves_uci"], strict=True
                    ):
                        query = block["queries"][index]
                        assert 1 <= rank <= query["eligible"]
                        assert query["candidates"][rank - 1][0] == uci
                        replay.push_uci(uci)
                    end = replay.outcome(claim_draw=True)
                    assert end is not None and game["result"] == end.result()
                    assert game["termination"] == end.termination.name.lower()
                    assert game["final_fen"] == replay.fen()

    # Returning to the same board via a knight shuffle produces a different history.
    board = chess.Board()
    prefix = ["g1f3", "g8f6", "f3g1", "f6g8"]
    for uci in prefix:
        board.push_uci(uci)
    position.write_text(json.dumps({"prefix": prefix}), encoding="utf-8")
    bare = json.dumps([board.fen(), []], separators=(",", ":")).encode()
    record.update(fen=board.fen(), choice="e2e4", history_sha256=hashlib.sha256(bare).hexdigest())
    lock.write_text(json.dumps(record), encoding="utf-8")
    rejected = subprocess.run(command + ["e2e4"], capture_output=True)
    assert rejected.returncode != 0 and b"history does not match" in rejected.stderr

print("Paired continuation checks passed.")
