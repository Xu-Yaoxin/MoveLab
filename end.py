"""Endgame alternatives from pawn races, king geometry and legal responses."""

import chess

b = board.copy(stack=True)
side = b.turn
other = not side
legal = sorted(m.uci() for m in b.legal_moves)
assert set(old_pool) <= set(broad) <= set(legal)
rank = {u: i for i, u in enumerate(dict.fromkeys(broad + legal))}
deep_cp = roots["deep"]["cp"][0]
before = b.piece_map()
passed = {}
for color in (side, other):
    step = 8 if color else -8
    passed[color] = {}
    for p in b.pieces(chess.PAWN, color):
        route = list(range(p + step, 64 if color else -1, step))
        if not any(
            abs(chess.square_file(q) - chess.square_file(p)) <= 1 and (q // 8 - p // 8) * step > 0
            for q in b.pieces(chess.PAWN, not color)
        ):
            passed[color][p] = route
king = b.king(side)
facts = {}
priority = []
# Establish a fixed categorical order. Chess facts are never combined as weighted scores.
rules = [
    "mate",
    "promote",
    "stop_passer",
    "race",
    "create_passer",
    "escort",
    "intercept",
    "claim_draw_behind",
    "check",
    "capture",
    "opposition",
    "king_approach",
    "passed_push",
    "king_centre",
]
for u in legal:
    move = chess.Move.from_uci(u)
    src, dst = move.from_square, move.to_square
    piece = before[src].piece_type
    taken = chess.PAWN if b.is_en_passant(move) else b.piece_type_at(dst)
    victim = dst + (-8 if side else 8) if b.is_en_passant(move) else dst
    b.push(move)
    end = b.outcome(claim_draw=True)
    repeat = b.is_repetition(2)
    check = b.is_check()
    mate = b.is_checkmate()
    replies = list(b.legal_moves) if not end else []
    refutations = []
    for reply in replies:
        if reply.promotion:
            refutations.append([reply.uci(), "promotion"])
        if b.is_capture(reply):
            target = b.piece_type_at(reply.to_square) or chess.PAWN
            if reply.to_square == dst or b.is_en_passant(reply):
                if not taken or (
                    target > taken and (target, taken) != (chess.BISHOP, chess.KNIGHT)
                ):
                    refutations.append([reply.uci(), "recapture"])
            elif target in (chess.QUEEN, chess.ROOK) and not b.is_attacked_by(
                side, reply.to_square
            ):
                if not taken or target > taken:
                    refutations.append([reply.uci(), "loose_major"])
        if b.gives_check(reply):
            b.push(reply)
            if b.is_checkmate():
                refutations.append([reply.uci(), "mate"])
            b.pop()
    tags = []
    stopped = []
    escorted = []
    approached = []
    intercepted = []
    new = []
    moving = []
    own_king = b.king(side)
    enemy_king = b.king(other)
    for p, route in passed[other].items():
        if victim == p or (dst == route[0] and b.piece_at(dst)):
            stopped.append(chess.square_name(p))
        elif piece == chess.KING:
            if chess.square_distance(own_king, route[0]) < chess.square_distance(king, route[0]):
                approached.append(chess.square_name(p))
            if any(
                chess.square_distance(own_king, q) <= i < chess.square_distance(king, q)
                for i, q in enumerate(route, 1)
            ):
                intercepted.append(chess.square_name(p))
    for p in b.pieces(chess.PAWN, side):
        step = 8 if side else -8
        if any(
            abs(q % 8 - p % 8) <= 1 and (q // 8 - p // 8) * step > 0
            for q in b.pieces(chess.PAWN, other)
        ):
            continue
        origin = src if p == dst else p
        if origin not in passed[side]:
            new.append(chess.square_name(p))
        route = list(range(p + step, 64 if side else -1, step))
        if piece == chess.KING and chess.square_distance(
            own_king, route[0]
        ) < chess.square_distance(king, route[0]):
            if chess.square_distance(own_king, route[0]) == 1:
                escorted.append(chess.square_name(p))
            elif dst not in route:
                approached.append(chess.square_name(p))
        if p == dst:
            moving = route
    if mate:
        tags.append("mate")
    elif end:
        if end.winner is None and deep_cp < 0:
            tags.append("claim_draw_behind")
    else:
        if move.promotion:
            tags.append("promote")
        if stopped:
            tags.append("stop_passer")
        if moving and all(not b.piece_at(q) for q in moving):
            if chess.square_distance(enemy_king, moving[-1]) > len(moving):
                tags.append("race")
        if new:
            tags.append("create_passer")
        if escorted:
            tags.append("escort")
        if intercepted:
            tags.append("intercept")
        if check:
            tags.append("check")
        if taken:
            tags.append("capture")
        if (
            piece == chess.KING
            and chess.square_distance(dst, enemy_king) == 2
            and (dst % 8 == enemy_king % 8 or dst // 8 == enemy_king // 8)
        ):
            if not b.piece_at((dst + enemy_king) // 2):
                tags.append("opposition")
        if approached:
            tags.append("king_approach")
        if moving:
            tags.append("passed_push")
        if piece == chess.KING:
            centre = (chess.D4, chess.E4, chess.D5, chess.E5)
            if min(chess.square_distance(dst, q) for q in centre) < min(
                chess.square_distance(src, q) for q in centre
            ):
                tags.append("king_centre")
    facts[u] = dict(
        tags=tags,
        stopped=stopped,
        escorted=escorted,
        intercepted=intercepted,
        approached=approached,
        created=new,
        route=[chess.square_name(q) for q in moving],
        check=check,
        replies=len(replies),
        refutations=refutations,
        repeat=repeat,
        terminal=end.termination.name.lower() if end else None,
        eligible=False,
        priority=None,
    )
    b.pop()
covered = {tag for u in old_pool for tag in facts[u]["tags"]}
for u, f in facts.items():
    if u in old_pool or not f["tags"] or f["refutations"]:
        continue
    novel = [t for t in f["tags"] if t not in covered]
    # Preserve forced wins and promotions. Otherwise prefer an unrepresented mechanism.
    primary = f["tags"][0]
    key = (
        primary not in ("mate", "promote"),
        not novel,
        rules.index(primary),
        f["replies"] if f["check"] else 0,
        rank[u],
    )
    f.update(eligible=True, novel=novel, priority=list(key))
    priority.append((key, u))
order = [u for _, u in sorted(priority)]
result = dict(
    narrow=next((u for u in order if u in broad), None),
    open=next(iter(order), None),
    facts=facts,
    order=order,
    rules=rules,
    deep_cp=deep_cp,
)
