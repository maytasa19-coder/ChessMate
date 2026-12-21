"""Chess move-selection interfaces and engine implementations."""

from __future__ import annotations

from abc import ABC, abstractmethod
import math
import os
from typing import Iterable

import chess
import chess.engine

from src.core.errors import IllegalMoveError
from .move_validator import parse_uci


class ChessEngine(ABC):
    """Interface for components that choose a legal move from a FEN position."""

    @abstractmethod
    def best_move(self, fen: str, time_limit_s: float) -> str:
        """Return the best move as a legal UCI string."""

    @abstractmethod
    def close(self) -> None:
        """Release any resources owned by the engine."""


def _position_and_limit(fen: str, time_limit_s: float) -> tuple[chess.Board, float]:
    try:
        board = chess.Board(fen)
    except (ValueError, TypeError) as exc:
        raise IllegalMoveError(f"Invalid FEN: {fen!r}") from exc
    if (isinstance(time_limit_s, bool) or not isinstance(time_limit_s, (int, float))
            or not math.isfinite(time_limit_s) or time_limit_s <= 0):
        raise ValueError("time_limit_s must be a positive finite number")
    if board.is_game_over():
        raise IllegalMoveError("Cannot select a move for a finished game")
    return board, float(time_limit_s)


class FakeEngine(ChessEngine):
    """Deterministic scripted engine that falls back to the first legal move."""

    def __init__(self, scripted_moves: Iterable[str] | None = None) -> None:
        self._scripted_moves = list(scripted_moves or ())
        self._closed = False

    def best_move(self, fen: str, time_limit_s: float) -> str:
        board, _ = _position_and_limit(fen, time_limit_s)
        if self._closed:
            raise RuntimeError("Engine is closed")

        if self._scripted_moves:
            scripted = self._scripted_moves.pop(0)
            try:
                return parse_uci(board, scripted).uci()
            except IllegalMoveError:
                pass

        try:
            return next(iter(board.legal_moves)).uci()
        except StopIteration as exc:
            raise IllegalMoveError("Position has no legal moves") from exc

    def close(self) -> None:
        self._closed = True


class StockfishEngine(ChessEngine):
    """UCI Stockfish adapter with bounded searches and a configurable fallback.

    The Stockfish process is started on first use, so callers may construct the
    adapter even when Stockfish is temporarily unavailable. When enabled,
    ``fallback_engine`` is used after a startup, timeout, or engine-process
    failure. The default fallback is a deterministic :class:`FakeEngine`.
    """

    def __init__(
        self,
        stockfish_path: str | os.PathLike[str] = "stockfish",
        skill_level: int = 10,
        threads: int = 1,
        hash_mb: int = 128,
        timeout_s: float = 10.0,
        fallback_engine: ChessEngine | None = None,
        fallback_on_error: bool = True,
    ) -> None:
        if type(skill_level) is not int or not 0 <= skill_level <= 20:
            raise ValueError("skill_level must be an integer from 0 to 20")
        if type(threads) is not int or threads < 1:
            raise ValueError("threads must be a positive integer")
        if type(hash_mb) is not int or hash_mb < 1:
            raise ValueError("hash_mb must be a positive integer")
        if (isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float))
                or not math.isfinite(timeout_s) or timeout_s <= 0):
            raise ValueError("timeout_s must be a positive finite number")
        if not isinstance(fallback_on_error, bool):
            raise TypeError("fallback_on_error must be a bool")
        if fallback_engine is not None and not isinstance(fallback_engine, ChessEngine):
            raise TypeError("fallback_engine must implement ChessEngine")

        self.stockfish_path = os.fspath(stockfish_path)
        self.skill_level = skill_level
        self.threads = threads
        self.hash_mb = hash_mb
        self.timeout_s = float(timeout_s)
        self.fallback_on_error = fallback_on_error
        self._fallback_engine = fallback_engine if fallback_engine is not None else FakeEngine()
        self._engine: chess.engine.SimpleEngine | None = None
        self._closed = False

    def _start(self) -> chess.engine.SimpleEngine:
        if self._engine is None:
            self._engine = chess.engine.SimpleEngine.popen_uci(
                self.stockfish_path,
                timeout=self.timeout_s,
            )
            self._engine.configure({
                "Skill Level": self.skill_level,
                "Threads": self.threads,
                "Hash": self.hash_mb,
            })
        return self._engine

    def best_move(self, fen: str, time_limit_s: float) -> str:
        board, limit_s = _position_and_limit(fen, time_limit_s)
        if self._closed:
            raise RuntimeError("Engine is closed")

        try:
            engine = self._start()
            result = engine.play(board, chess.engine.Limit(time=limit_s))
            if result.move is None or result.move not in board.legal_moves:
                raise IllegalMoveError("Stockfish returned no legal move")
            return result.move.uci()
        except Exception:
            if not self.fallback_on_error:
                raise
            self._discard_engine()
            fallback_move = self._fallback_engine.best_move(fen, limit_s)
            return parse_uci(board, fallback_move).uci()

    def _discard_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is not None:
            try:
                engine.quit()
            except Exception:
                pass

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._discard_engine()
        self._fallback_engine.close()


__all__ = ["ChessEngine", "FakeEngine", "StockfishEngine"]
