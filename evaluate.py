"""Evaluate a locked V69 move against a recorded move on matching continuation seeds."""

import argparse
import hashlib
import json
import runpy
from contextlib import ExitStack
from pathlib import Path

import chess.engine


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--position", type=Path, required=True, help="One input position in JSONL")
parser.add_argument("--recommendation", type=Path, required=True, help="One saved V69 JSONL record")
parser.add_argument("--original", required=True, help="Original move in UCI notation")
parser.add_argument("--games", type=int, default=8, help="Paired seeds per budget (default 8)")
parser.add_argument("--seed", type=int, default=100, help="First seed (default 100)")
args = parser.parse_args()
if args.games <= 0 or args.seed < 0:
    parser.error("Expected --games > 0 and --seed >= 0.")

base = Path(__file__).resolve().parent
try:
    request = json.loads(args.position.read_bytes())
    frozen = json.loads(args.recommendation.read_bytes())
    if not isinstance(request, dict) or not isinstance(frozen, dict):
        raise ValueError("Each file must contain one JSON object.")
    if set(request) - {"initial_fen", "prefix", "pgn", "ply", "fen"}:
        raise ValueError("Expected only position or history fields.")
    state = runpy.run_path(str(base / "position.py"), init_globals={"request": request})
    board = state["board"]
    history = [board.root().fen(), [m.uci() for m in board.move_stack]]
    fingerprint = hashlib.sha256(json.dumps(history, separators=(",", ":")).encode()).hexdigest()
    if frozen.get("model") != "V69" or frozen.get("fen") != board.fen():
        raise ValueError("Expected a V69 recommendation for this exact position.")
    if frozen.get("history_sha256") != fingerprint:
        raise ValueError("Recommendation history does not match the position history.")
    choice = frozen.get("choice")
    legal = {m.uci() for m in board.legal_moves}
    if args.original not in legal or not isinstance(choice, str) or choice not in legal:
        raise ValueError("Both moves must be legal canonical UCI moves.")
except (OSError, ValueError) as error:
    parser.error(str(error))

profile = runpy.run_path(str(base / "engine.py"))
weights = [0.97, 0.02, 0.01]
options = {"Threads": 1, "Hash": 8, "Skill Level": 20, "UCI_LimitStrength": False}
actions = list(dict.fromkeys([args.original, choice]))
report = {
    "model": "V69",
    "fen": board.fen(),
    "history_sha256": fingerprint,
    "complete_history": state["complete"],
    "mover": "white" if board.turn else "black",
    "original": args.original,
    "choice": choice,
    "seed_start": args.seed,
    "games_per_action_per_budget": args.games,
    "engine_sha256": profile["engine_sha256"],
    "policy": {
        "weights": weights,
        "max_drop_cp": 60,
        "claim_draw": True,
        "max_plies": 2000,
        "multipv": 3,
        "options": options,
    },
    "budgets": {},
}
with ExitStack() as stack:
    engines = {}
    for color in (chess.WHITE, chess.BLACK):
        engine = stack.enter_context(
            chess.engine.SimpleEngine.popen_uci(str(profile["binary"]), timeout=30)
        )
        if engine.id.get("name") != "Stockfish 17.1":
            raise RuntimeError("Continuation requires Stockfish 17.1.")
        engine.configure(options)
        engines[color] = engine

    for budget in (5120, 7168):
        games, queries, lookup = [], [], {}
        outcomes = {action: "" for action in actions}
        for seed in range(args.seed, args.seed + args.games):
            for action in actions:
                pos = board.copy(stack=True)
                pos.push_uci(action)
                end = pos.outcome(claim_draw=True)
                path, ranks, moves = [], [], []
                edge = (-1, action)
                while end is None:
                    if len(path) >= 2000:
                        raise RuntimeError(
                            f"Unresolved {budget}/{action}/{seed}. No scores emitted."
                        )
                    # The edge identifies a full move prefix, never just a FEN.
                    if edge not in lookup:
                        width = min(3, pos.legal_moves.count())
                        lines = engines[pos.turn].analyse(
                            pos,
                            chess.engine.Limit(nodes=budget),
                            multipv=width,
                            game=object(),
                            info=chess.engine.INFO_BASIC
                            | chess.engine.INFO_SCORE
                            | chess.engine.INFO_PV,
                        )
                        if len(lines) != width:
                            raise RuntimeError("Missing MultiPV lines.")
                        scores = {}
                        for line in lines:
                            move = line["pv"][0]
                            cp = line["score"].pov(pos.turn).score(mate_score=1_000_000)
                            if move not in pos.legal_moves or cp is None:
                                raise RuntimeError("Invalid engine reply.")
                            scores.setdefault(move.uci(), cp)
                        ordered = [
                            [uci, -neg] for neg, uci in sorted((-cp, u) for u, cp in scores.items())
                        ]
                        eligible = sum(ordered[0][1] - cp <= 60 for uci, cp in ordered)
                        lookup[edge] = len(queries)
                        queries.append(
                            {
                                "candidates": ordered,
                                "eligible": eligible,
                                "nodes": max(line["nodes"] for line in lines),
                                "depth": max(line["depth"] for line in lines),
                            }
                        )

                    index = lookup[edge]
                    query = queries[index]
                    side = "white" if pos.turn else "black"
                    # Both branches share the draw at a given seed, relative ply and color.
                    token = f"{seed}|{len(path)}|{side}".encode("ascii")
                    draw = int.from_bytes(hashlib.sha256(token).digest()[:8], "big") / 2**64
                    active = weights[: query["eligible"]]
                    cumulative = 0.0
                    for rank, weight in enumerate(active, 1):
                        cumulative += weight / sum(active)
                        if draw < cumulative:
                            break
                    uci = query["candidates"][rank - 1][0]
                    path.append(index)
                    ranks.append(rank)
                    moves.append(uci)
                    edge = (index, uci)
                    pos.push_uci(uci)
                    end = pos.outcome(claim_draw=True)

                outcomes[action] += (
                    "D" if end.winner is None else "W" if board.turn == end.winner else "L"
                )
                games.append(
                    {
                        "seed": seed,
                        "action": action,
                        "path": path,
                        "ranks": ranks,
                        "moves_uci": moves,
                        "result": end.result(),
                        "termination": end.termination.name.lower(),
                        "final_fen": pos.fen(),
                    }
                )

        original, recommended = outcomes[args.original], outcomes[choice]
        baseline_wins = original.count("W")
        delta = recommended.count("W") - baseline_wins
        report["budgets"][str(budget)] = {
            "original_wdl": original,
            "recommended_wdl": recommended,
            "delta_wins": delta,
            "delta_pp": 100 * delta / args.games,
            "relative_pct": 100 * delta / baseline_wins if baseline_wins else None,
            "games": games,
            "queries": queries,
        }
    for engine in engines.values():
        engine.quit()

print(json.dumps(report, separators=(",", ":"), allow_nan=False))
