"""python-chess backed game-state wrapper for ChessMate."""

from __future__ import annotations

import chess

from src.core.errors import IllegalMoveError
from src.core.types import BoardState, ChessMove, Color

from .move_validator import parse_uci, to_chess_move


class GameState:
    """Small, side-effect-safe wrapper around :class:`chess.Board`."""

    def __init__(self, fen: str | None = None, board: chess.Board | None = None) -> None:
        if board is not None and fen is not None:
            raise ValueError("Provide either board or fen, not both")
        if board is not None:
            if not isinstance(board, chess.Board):
                raise TypeError("board must be a chess.Board")
            self._board = board.copy(stack=True)
        else:
            try:
                self._board = chess.Board(fen) if fen is not None else chess.Board()
            except (ValueError, TypeError) as exc:
                raise IllegalMoveError(f"Invalid FEN: {fen!r}") from exc

    @property
    def board(self) -> chess.Board:
        """Return the underlying python-chess board."""
        return self._board

    def fen(self) -> str:
        return self._board.fen()

    def turn(self) -> Color:
        return Color.WHITE if self._board.turn == chess.WHITE else Color.BLACK

    def legal_moves(self) -> list[str]:
        return [move.uci() for move in self._board.legal_moves]

    def to_chess_move(self, uci: str) -> ChessMove:
        return to_chess_move(self._board, uci)

    def push(self, uci: str | chess.Move) -> ChessMove:
        if isinstance(uci, chess.Move):
            move = uci
            if move not in self._board.legal_moves:
                raise IllegalMoveError(f"Illegal move {move.uci()!r} in position {self.fen()}")
            result = to_chess_move(self._board, move.uci())
        else:
            move = parse_uci(self._board, uci)
            result = to_chess_move(self._board, uci)
        self._board.push(move)
        return result

    def is_game_over(self) -> bool:
        return self._board.is_game_over()

    def result(self) -> str:
        return self._board.result()

    def expected_occupancy(self) -> BoardState:
        occupancy: dict[str, Color | None] = {}
        pieces: dict[str, str] = {}
        confidence: dict[str, float] = {}

        for square in chess.SQUARES:
            name = chess.square_name(square)
            piece = self._board.piece_at(square)
            if piece is None:
                occupancy[name] = None
                continue
            occupancy[name] = Color.WHITE if piece.color == chess.WHITE else Color.BLACK
            pieces[name] = piece.symbol()
            confidence[name] = 1.0

        return BoardState(occupancy=occupancy, pieces=pieces, confidence=confidence)

    def copy(self) -> "GameState":
        return GameState(board=self._board)


__all__ = ["GameState"]
