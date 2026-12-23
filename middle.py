"""Blind middlegame nominations. Inputs are a board and precomputed root lists."""

import chess

# Ordinal classes only. No exchange scores or sums of feature weights.
tier = {
    None: 0,
    chess.PAWN: 1,
    chess.BISHOP: 2,
    chess.KNIGHT: 2,
    chess.ROOK: 3,
    chess.QUEEN: 4,
    chess.KING: 5,
}
legal = {m.uci(): m for m in board.legal_moves}
assert set(old_pool) <= set(broad) <= set(legal)
side = board.turn
facts = {}
root_order = list(
    dict.fromkeys(
        [*broad, *roots.get("wide", {}).get("moves", []), *roots.get("short", {}).get("moves", [])]
    )
)
before = {}
mate_before = []
# Reference threats after passing are only defined outside check.
for token in [None, *sorted(legal)]:
    pos = board.copy(stack=True)
    if token is None:
        if pos.is_check():
            continue
        pos.push(chess.Move.null())
    else:
        move = legal[token]
        mover = board.piece_type_at(move.from_square)
        taken = chess.PAWN if board.is_en_passant(move) else board.piece_type_at(move.to_square)
        pos.push(move)
    replies = list(pos.legal_moves)
    at_risk = {}
    mates = []
    for reply in replies:
        takes = pos.is_capture(reply)
        if not takes and not pos.gives_check(reply):
            continue
        dest = reply.to_square
        victim = dest + (-8 if pos.turn else 8) if pos.is_en_passant(reply) else dest
        cost = tier[pos.piece_type_at(reply.from_square)]
        pos.push(reply)
        if pos.is_checkmate():
            mates.append(reply.uci())
        if takes:
            recapture = next(pos.generate_legal_captures(to_mask=chess.BB_SQUARES[dest]), None)
        pos.pop()
        if takes:
            target = tier[pos.piece_type_at(victim)]
            if not recapture or cost < target:
                at_risk.setdefault(victim, []).append(reply.uci())
    if token is None:
        before = at_risk
        mate_before = mates
        continue
    # Track the original identity if a threatened unit itself moves.
    saved = []
    for sq in sorted(before):
        current = move.to_square if sq == move.from_square else sq
        if board.is_castling(move) and board.piece_type_at(sq) == chess.ROOK:
            if sq == chess.square(
                7 if board.is_kingside_castling(move) else 0, chess.square_rank(move.from_square)
            ):
                current = chess.square(
                    5 if board.is_kingside_castling(move) else 3,
                    chess.square_rank(move.from_square),
                )
        if current not in at_risk:
            saved.append(sq)
    # Reject moves giving an immediate mate or a fresh adverse local exchange.
    exposed = []
    for sq in sorted(at_risk):
        if sq not in before and tier[pos.piece_type_at(sq)] > tier[taken]:
            exposed.append(sq)
    checks = pos.is_check()
    mate = checks and not replies
    attack = []
    drive = []
    # Only test hypothetical follow-up captures when passing is legal as a diagram.
    if not checks and replies:
        view = pos.copy(stack=False)
        view.push(chess.Move.null())
        for follow in view.generate_legal_captures(from_mask=chess.BB_SQUARES[move.to_square]):
            target = follow.to_square
            victim = tier[view.piece_type_at(target)]
            if victim <= 1:
                continue
            if view.piece_type_at(move.to_square) == chess.PAWN:
                drive.append(target)
            attacker = tier[view.piece_type_at(move.to_square)]
            view.push(follow)
            if attacker < victim or not any(
                view.generate_legal_captures(to_mask=chess.BB_SQUARES[target])
            ):
                attack.append(target)
            view.pop()
    attack = sorted(set(attack))
    drive = sorted(set(drive))
    saved_tier = max((tier[board.piece_type_at(s)] for s in saved), default=0)
    target_tier = max((tier[pos.piece_type_at(s)] for s in attack), default=0)
    reasons = []
    if mate:
        reasons.append("mate")
    if mate_before and not mates:
        reasons.append("removes_mate_in_one")
    if move.promotion:
        reasons.append("promotion")
    if len(attack) > 1:
        reasons.append("fork")
    if drive:
        reasons.append("pawn_chase")
    if taken and tier[taken] > tier[mover]:
        reasons.append("takes_higher_class")
    if saved_tier >= tier[chess.KNIGHT]:
        reasons.append("rescues_piece")
    if attack:
        reasons.append("attacks_piece")
    if checks:
        reasons.append("check")
    if board.is_castling(move):
        reasons.append("castling")
    if board.is_check():
        reasons.append("evasion")
    if taken and move.to_square not in at_risk and tier[taken] >= tier[mover]:
        reasons.append("exchange")
    if mover == chess.ROOK and chess.square_file(move.from_square) != chess.square_file(
        move.to_square
    ):
        file = chess.BB_FILES[chess.square_file(move.to_square)]
        if not file & pos.pawns:
            reasons.append("rook_to_open_file")
    if not taken and not checks and saved_tier == tier[chess.PAWN]:
        reasons.append("saves_pawn")
    reasons_order = [
        "mate",
        "removes_mate_in_one",
        "promotion",
        "fork",
        "pawn_chase",
        "takes_higher_class",
        "rescues_piece",
        "attacks_piece",
        "check",
        "castling",
        "evasion",
        "exchange",
        "rook_to_open_file",
        "saves_pawn",
    ]
    reason = reasons[0] if reasons else None
    veto = (
        "allows_mate"
        if mates
        else "fresh_exposure" if exposed else "stalemate" if not replies and not checks else None
    )
    if not mate and not veto and pos.outcome(claim_draw=True) is not None:
        veto = "draw_available"
    if mate:
        veto = None
    rank = root_order.index(token) if token in root_order else len(root_order)
    key = [
        reasons_order.index(reason) if reason else len(reasons_order),
        -target_tier,
        -saved_tier,
        -tier[taken],
        -tier[move.promotion],
        len(replies) if checks else 0,
        rank,
        token,
    ]
    facts[token] = dict(
        reason=reason,
        reasons=reasons,
        veto=veto,
        priority=key,
        targets=[chess.square_name(s) for s in attack],
        pawn_chase=[chess.square_name(s) for s in drive],
        rescued=[chess.square_name(s) for s in saved],
        exposed=[chess.square_name(s) for s in exposed],
        adverse={chess.square_name(s): at_risk[s] for s in sorted(at_risk)},
        mate_replies=mates,
        legal_replies=len(replies),
        root_rank=rank + 1 if token in root_order else None,
    )
order = sorted(
    (u for u in facts if u not in old_pool and facts[u]["reason"] and not facts[u]["veto"]),
    key=lambda u: facts[u]["priority"],
)
result = dict(
    narrow=next((u for u in order if u in broad), None),
    open=order[0] if order else None,
    order=order,
    facts=facts,
    mate_before=mate_before,
    attacked_before={chess.square_name(s): before[s] for s in sorted(before)},
)
