"""Turn one labelled principal line per game into 20, 40 and 60 ply snapshots."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryFile

import chess

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("records", type=Path, help="Source games with continuation counts")
parser.add_argument("inputs", type=Path, help="New JSONL file for training")
args = parser.parse_args()
if args.inputs.exists():
    parser.error("Choose a new filename for the extracted snapshots.")
source = Path(__file__).resolve().parents[1] / "features.py"
compiled = compile(source.read_bytes(), str(source), "exec")
seen = set()
with args.records.open(encoding="utf-8") as stream, TemporaryFile() as tmp:
    for i, line in enumerate(stream, 1):
        row = json.loads(line)
        if row["id"] in seen or row["part"] not in ("fit", "cal", "dev"):
            raise ValueError(f"Repeated game or unknown split on line {i}")
        seen.add(row["id"])
        board = chess.Board(row["initial_fen"])
        for uci in row["prefix"]:
            if not board.push_uci(uci):
                raise ValueError(f"Null move on line {i}")
        if not board.is_valid() or board.fen() != row["fen"] or board.outcome(claim_draw=True):
            raise ValueError(f"Invalid decision position or history on line {i}")
        if len(row["steps"]) > 60:
            raise ValueError("Provide at most 60 visible plies")
        for depth in (20, 40, 60):
            ctx = dict(board=board, move=row["move"], steps=row["steps"][:depth])
            exec(compiled, ctx)
            result = {k: ctx[k] for k in ("rule", "end", "n", "base_features", "features")}
            if ctx["exact"] and row["counts"] != [int(16 * v) for v in ctx["rule"]]:
                raise ValueError(f"Counts disagree with a deterministic outcome on line {i}")
            record = dict(id=row["id"], part=row["part"], depth=depth, counts=row["counts"], **result)
            tmp.write((json.dumps(record, separators=(",", ":"), allow_nan=False) + "\n").encode())
    if not seen:
        raise ValueError("Empty input")
    tmp.seek(0)
    with args.inputs.open("xb") as dest:
        while chunk := tmp.read(1024 * 1024):
            dest.write(chunk)
print(f"[SAVED] {args.inputs} sources={len(seen)} snapshots={3 * len(seen)}")
