"""Build one blind candidate pool with phase-specific nominations."""

from pathlib import Path
import runpy
import chess.engine

here = Path(__file__).resolve().parent
if not __debug__:
    raise RuntimeError("Assertions required")
info = chess.engine.INFO_SCORE | chess.engine.INFO_PV | chess.engine.INFO_BASIC
b = board
assert b.is_valid() and not b.chess960 and not b.outcome(claim_draw=True)
legal = sorted(m.uci() for m in b.legal_moves)
mate = [u for u in legal if b.san(b.parse_uci(u)).endswith("#")]
roots = {}
for label, size, cap in (("short", 4, 4096), ("wide", 8, 65536), ("deep", 1, 131072)):
    lines = engine.analyse(
        b, chess.engine.Limit(nodes=cap), multipv=min(size, len(legal)), game=object(), info=info
    )
    ordered = sorted(
        (-line["score"].pov(b.turn).score(mate_score=1000000), line["pv"][0].uci())
        for line in lines
    )
    roots[label] = dict(
        moves=[u for _, u in ordered],
        cp=[-cp for cp, _ in ordered],
        nodes=max(v["nodes"] for v in lines),
        cap=cap,
    )
    assert roots[label]["cap"] == cap and set(roots[label]["moves"]) <= set(legal)
short, wide, deep = [roots[k]["moves"][0] for k in ("short", "wide", "deep")]
broad = list(
    dict.fromkeys(
        mate + [deep, wide, short] + roots["wide"]["moves"] + roots["short"]["moves"] + legal
    )
)[:8]
old = broad[:4]
stage = "end" if b.occupied.bit_count() <= 10 else "middle"
proposal = runpy.run_path(
    str(here / (stage + ".py")),
    init_globals=dict(board=b.copy(stack=True), roots=roots, old_pool=list(old), broad=list(broad)),
)["result"]
narrow, free = proposal["narrow"], proposal["open"]
assert narrow is None or narrow in broad and narrow not in old
assert free is None or free in legal and free not in old
# Endgames screen at the two endpoint budgets before evaluating the interior paths.
terms = ("4096", "8192", "5461", "6827")
reserved = narrow if stage == "end" else None
if stage == "end":
    pool = old + ([reserved] if reserved else [])
else:
    pool = old[:3] + [free] if free else old
assert len(pool) == len(set(pool)) and set(pool) <= set(legal)
