"""MoveLab V69. Select one move using bounded search and a frozen WDL predictor."""

from pathlib import Path
import json
import sys
import runpy
from hashlib import sha256
import chess.engine

if not __debug__ or sys.argv[1:]:
    raise SystemExit("Usage: recommend.py < positions.jsonl")
here = Path(__file__).resolve().parent
profile = runpy.run_path(str(here / "engine.py"))
with chess.engine.SimpleEngine.popen_uci(str(profile["binary"]), timeout=90) as engine:
    if not engine.id.get("name", "").startswith("Stockfish 17.1"):
        raise SystemExit("MoveLab V69 requires Stockfish 17.1.")
    engine.configure({"Threads": 1, "Hash": 8, "Skill Level": 20, "UCI_LimitStrength": False})
    for raw in sys.stdin.buffer:
        req = json.loads(raw)
        if not isinstance(req, dict) or set(req) - {"initial_fen", "prefix", "pgn", "ply", "fen"}:
            sys.exit("Blind mode accepts only a position or its history.")
        state = runpy.run_path(str(here / "position.py"), init_globals=dict(request=req))
        b = state["board"]
        init = dict(board=b, engine=engine)
        seed = runpy.run_path(str(here / "search.py"), init_globals=init)
        roots, proposal, old, mate, terms, info = [
            seed[k] for k in ("roots", "proposal", "old", "mate", "terms", "info")
        ]
        ending = seed["stage"] == "end"
        reserved, pool = seed["reserved"], seed["pool"]
        items = {u: {} for u in pool}
        admission = {}
        finalists = list(pool)
        requested = sum(r["cap"] for r in roots.values())
        nodes = sum(r["nodes"] for r in roots.values())
        incumbent = None
        history = []
        order = []
        for phase in ("screen", "final") if reserved else ("final",):
            for u in finalists:
                cert = None
                for level in terms[:2] if phase == "screen" else ("4096", "5461", "6827", "8192"):
                    if level in items[u]:
                        continue
                    # A skipped path can add at most one to the sum of win probabilities.
                    if incumbent:
                        observed = {key: x["wdl"][0] for key, x in items[u].items()}
                        optimistic = {k: observed.get(k, 1.0) for k in terms}
                        leader = {k: items[incumbent][k]["wdl"][0] for k in terms}
                        if incumbent in mate and u not in mate:
                            cert = dict(reason="mate")
                        elif (incumbent in mate) == (u in mate):
                            if ending:
                                bounds = {
                                    skip: sum(optimistic[k] - leader[k] for k in terms if k != skip)
                                    / 3
                                    for skip in terms
                                }
                                if min(bounds.values()) <= 0.0:
                                    cert = dict(reason="leave_one_out", upper=bounds)
                            else:
                                upper = sum(optimistic.values()) / 4
                                target = sum(leader.values()) / 4
                                if upper <= target:
                                    cert = dict(reason="mean", upper=upper, target=target)
                        if cert:
                            cert["unseen"] = [k for k in terms if k not in observed]
                            break
                    k = int(level)
                    order.append([u, level])
                    pos = b.copy(stack=True)
                    pos.push_uci(u)
                    end = pos.outcome(claim_draw=True)
                    steps = []
                    while not end and len(steps) < 20:
                        lines = engine.analyse(
                            pos,
                            chess.engine.Limit(nodes=k),
                            multipv=min(3, pos.legal_moves.count()),
                            game=object(),
                            info=info,
                        )
                        scores = {}
                        for line in lines:
                            scores.setdefault(
                                line["pv"][0].uci(),
                                line["score"].pov(pos.turn).score(mate_score=1000000),
                            )
                        seq = sorted([list(v) for v in scores.items()], key=lambda p: (-p[1], p[0]))
                        play, cp = seq[0]
                        value = cp if pos.turn == b.turn else -cp
                        m = pos.parse_uci(play)
                        capture = pos.is_capture(m)
                        pos.push(m)
                        end = pos.outcome(claim_draw=True)
                        steps.append(
                            dict(
                                uci=play,
                                cp=value,
                                rank=1,
                                replies=seq,
                                eligible=sum(cp - v <= 60 for _, v in seq),
                                nodes=max(r["nodes"] for r in lines),
                                gap_cp=cp - seq[1][1] if len(seq) > 1 else None,
                                capture=capture,
                                check=pos.is_check(),
                                repeat=pos.is_repetition(2),
                                outcome=end.result() if end else None,
                                termination=end.termination.name.lower() if end else None,
                            )
                        )
                    pred = runpy.run_path(
                        str(here / "predict.py"), init_globals=dict(board=b, move=u, steps=steps)
                    )["result"]
                    assert all(0 <= v <= 1 for v in pred["wdl"])
                    items[u][level] = dict(steps=steps, wdl=pred["wdl"], explain=pred["explain"])
                    nodes += sum(s["nodes"] for s in steps)
                    requested += k * len(steps)
                if phase == "screen":
                    admission[u] = sum(items[u][k]["wdl"][0] for k in terms[:2]) / 2
                    continue
                if cert:
                    history.append(dict(candidate=u, leader=incumbent, accept=False, proof=cert))
                    continue
                assert set(items[u]) == set(terms)
                if incumbent is None or (u in mate) != (incumbent in mate):
                    accept = incumbent is None or u in mate
                    rule = dict(reason="first_or_mate")
                elif ending:
                    # The challenger must still win after removing any one path.
                    drops = {
                        j: sum(
                            items[u][k]["wdl"][0] - items[incumbent][k]["wdl"][0]
                            for k in terms
                            if k != j
                        )
                        / 3
                        for j in terms
                    }
                    accept = min(drops.values()) > 0
                    rule = dict(reason="full_leave_one_out", diff=drops)
                else:
                    a, c = [sum(items[v][k]["wdl"][0] for k in terms) / 4 for v in (u, incumbent)]
                    accept = a > c
                    rule = dict(reason="full_mean", candidate=a, leader=c)
                history.append(dict(candidate=u, leader=incumbent, accept=accept, proof=rule))
                if accept:
                    incumbent = u
            if phase == "screen":
                admitted = sorted(old, key=lambda v: (v not in mate, -admission[v]))[:2] + [
                    reserved
                ]
                finalists = [v for v in pool if v in admitted]
        assert incumbent in finalists and (not mate or incumbent in mate)
        assert requested <= 2166784 and len(order) <= 16
        wdl = [sum(items[incumbent][k]["wdl"][j] for k in terms) / 4 for j in range(3)]
        identity = json.dumps(
            [b.root().fen(), [m.uci() for m in b.move_stack]], separators=(",", ":")
        ).encode()
        result = dict(
            history_sha256=sha256(identity).hexdigest(),
            engine_sha256=profile["engine_sha256"],
            model="V69",
            fen=b.fen(),
            stage=seed["stage"],
            complete_history=state["complete"],
            choice=incumbent,
            san=b.san(b.parse_uci(incumbent)),
            wdl=wdl,
            roots=roots,
            pool=pool,
            admission=admission,
            finalists=finalists,
            proposal=proposal,
            items=items,
            history=history,
            order=order,
            nodes=nodes,
            requested=requested,
        )
        print(json.dumps(result, separators=(",", ":"), allow_nan=False), flush=True)
    engine.quit()
