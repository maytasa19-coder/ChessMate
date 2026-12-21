"""Helpers for validating and describing legal python-chess moves."""

from __future__ import annotations

import chess

from src.core.errors import IllegalMoveError
from src.core.types import ChessMove, Color


def parse_uci(board: chess.Board, uci: str) -> chess.Move:
    """Parse *uci* and require that it represents a legal move in *board*."""
    if not isinstance(uci, str) or not uci:
        raise IllegalMoveError(f"Invalid UCI move: {uci!r}")
    try:
        move = chess.Move.from_uci(uci.strip())
    except (ValueError, TypeError) as exc:
        raise IllegalMoveError(f"Invalid UCI move: {uci!r}") from exc
    if move not in board.legal_moves:
        raise IllegalMoveError(f"Illegal move {uci!r} in position {board.fen()}")
    return move


def validate_move(board: chess.Board, uci: str) -> chess.Move:
    """Alias for :func:`parse_uci`, useful in validation-oriented callers."""
    return parse_uci(board, uci)


def is_legal_uci(board: chess.Board, uci: str) -> bool:
    """Return whether *uci* is syntactically valid and legal in *board*."""
    try:
        return parse_uci(board, uci) in board.legal_moves
    except IllegalMoveError:
        return False


def to_chess_move(board: chess.Board, uci: str) -> ChessMove:
    """Convert a legal UCI move into the project's frozen ChessMove contract."""
    move = parse_uci(board, uci)
    piece = board.piece_at(move.from_square)
    if piece is None:
        raise IllegalMoveError(f"No piece at move source {chess.square_name(move.from_square)}")

    is_en_passant = board.is_en_passant(move)
    captured_square = move.to_square
    captured_piece: str | None = None

    if is_en_passant:
        captured_square = chess.square(chess.square_file(move.to_square), chess.square_rank(move.from_square))
        captured = board.piece_at(captured_square)
        captured_piece = captured.symbol() if captured is not None else ("p" if piece.color == chess.WHITE else "P")
    elif board.is_capture(move):
        captured = board.piece_at(move.to_square)
        captured_piece = captured.symbol() if captured is not None else None

    is_castling = board.is_castling(move)
    rook_move: tuple[str, str] | None = None
    if is_castling:
        rank = 0 if piece.color == chess.WHITE else 7
        if chess.square_file(move.to_square) == 6:
            rook_move = (chess.square_name(chess.square(7, rank)), chess.square_name(chess.square(5, rank)))
        else:
            rook_move = (chess.square_name(chess.square(0, rank)), chess.square_name(chess.square(3, rank)))

    promotion = chess.piece_symbol(move.promotion).upper() if move.promotion is not None else None

    return ChessMove(
        uci=move.uci(),
        from_square=chess.square_name(move.from_square),
        to_square=chess.square_name(move.to_square),
        piece=piece.symbol().upper(),
        color=Color.WHITE if piece.color == chess.WHITE else Color.BLACK,
        is_capture=board.is_capture(move),
        captured_square=(chess.square_name(captured_square) if is_en_passant or captured_piece is not None else None),
        captured_piece=captured_piece,
        is_castling=is_castling,
        rook_move=rook_move,
        is_en_passant=is_en_passant,
        promotion=promotion,
    )


def validate_uci(board: chess.Board, uci: str) -> chess.Move:
    """Name-explicit alias for validating a UCI move."""
    return parse_uci(board, uci)


def build_chess_move(board: chess.Board, uci: str) -> ChessMove:
    """Name-explicit alias for converting a UCI move to ChessMove."""
    return to_chess_move(board, uci)


__all__ = [
    "parse_uci",
    "validate_move",
    "validate_uci",
    "is_legal_uci",
    "to_chess_move",
    "build_chess_move",
]
