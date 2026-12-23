"""Construct one legal standard position. Never forward PGN metadata to the search."""

import io
import re

import chess.pgn

modes = request.keys() & {"prefix", "fen", "pgn"}
if len(modes) != 1:
    raise ValueError("Supply exactly one of prefix, fen, pgn.")
mode = modes.pop()
allowed = {"prefix": {"initial_fen"}, "pgn": {"ply"}, "fen": set()}
if request.keys() - {mode} - allowed[mode]:
    raise ValueError("Unsupported field for this blind input mode.")
if mode == "pgn":
    if not isinstance(request["pgn"], str) or not request["pgn"].strip():
        raise ValueError("Expected a nonempty PGN string.")
    text = request["pgn"].lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    # python-chess skips unrecognised movetext. Reject leftover tokens, e.g. '1. e9'.
    moves_text = []
    tags = set()
    for line in text.splitlines():
        if line.startswith("%"):
            continue
        if line.startswith("[") and not moves_text:
            header = chess.pgn.TAG_REGEX.fullmatch(line)
            if not header or header[1] in tags:
                raise ValueError("Invalid or duplicate PGN header.")
            tags.add(header[1])
        elif moves_text or (line.strip() and not line.startswith(";")):
            moves_text.append(line)
    cleaned = re.sub(r";[^\n]*|\{[^}]*\}", " ", "\n".join(moves_text))
    moves_by_line = [0]
    for match in chess.pgn.MOVETEXT_REGEX.finditer(cleaned):
        token = match[0]
        if token == "(":
            if not moves_by_line[-1]:
                raise ValueError("Variation needs a preceding move.")
            moves_by_line.append(0)
        elif token == ")":
            if len(moves_by_line) == 1 or not moves_by_line.pop():
                raise ValueError("Unmatched or empty variation.")
        elif match[1]:
            if token in {"--", "0000", "Z0", "@@@@"}:
                raise ValueError("Null moves are forbidden in standard PGN.")
            moves_by_line[-1] += 1
        if token in {"*", "1-0", "0-1", "1/2-1/2"} and (
            len(moves_by_line) > 1 or cleaned[match.end() :].strip()
        ):
            raise ValueError("A PGN result must end the game.")
    leftover = chess.pgn.MOVETEXT_REGEX.sub(" ", cleaned)
    if (
        re.sub(r"[0-9]+\.+|\.{3}|[+#\s]", "", leftover)
        or "{" in cleaned
        or "}" in cleaned
        or len(moves_by_line) != 1
        or not (moves_by_line[0] or "FEN" in tags or cleaned.strip() == "*")
    ):
        raise ValueError("Unrecognised or malformed PGN movetext.")
    stream = io.StringIO(text)
    game = chess.pgn.read_game(stream)
    if game is None or game.errors or chess.pgn.read_game(stream) is not None:
        raise ValueError("Expected exactly one valid PGN game.")
    setup = game.headers.get("SetUp")
    if setup not in (None, "0", "1") or (setup is not None and (setup == "1") != ("FEN" in tags)):
        raise ValueError("Conflicting or missing SetUp/FEN tags.")
    board = game.board()
    initial = game.headers.get("FEN", chess.STARTING_FEN)
    moves = list(game.mainline_moves())
    if len(moves) != moves_by_line[0] or not all(moves):
        raise ValueError("Inconsistent main line or null move.")
    ply = request.get("ply", len(moves))
    if type(ply) is not int or not 0 <= ply <= len(moves):
        raise ValueError("Invalid PGN ply.")
    prefix = [move.uci() for move in moves[:ply]]
else:
    initial = request.get("initial_fen", request.get("fen", chess.STARTING_FEN))
    prefix = request.get("prefix", [])
    if not isinstance(initial, str) or not isinstance(prefix, list):
        raise ValueError("Expected a FEN string and a UCI move list.")
    board = chess.Board(initial)

fields = initial.split()
if (
    type(board) is not chess.Board
    or board.chess960
    or not board.is_valid()
    or len(fields) != 6
    or not fields[-2].isdigit()
    or not fields[-1].isdigit()
    or (board.ep_square is not None and board.halfmove_clock != 0)
    or not 1 <= int(fields[-1]) < (1 << 30) - 2048
    or not re.fullmatch(r"-|K?Q?k?q?", fields[2])
    or "~" in fields[0]
):
    raise ValueError("Expected a valid six-field standard chess position.")
for uci in prefix:
    if not isinstance(uci, str) or board.is_game_over():
        raise ValueError("Expected legal UCI history without moves after game over.")
    move = board.parse_uci(uci)
    if not move or move.uci() != uci:
        raise ValueError("Null moves or non-canonical UCI moves are not allowed.")
    board.push(move)
if board.outcome(claim_draw=True) is not None:
    raise ValueError("Terminal decision position under the calibrated draw policy.")
complete = mode != "fen" and board.root().fen() == chess.STARTING_FEN
