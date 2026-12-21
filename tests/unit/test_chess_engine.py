"""Unit tests for the python-chess game state and engine wrappers."""

import shutil
from types import SimpleNamespace

import pytest
import chess

from src.core.errors import IllegalMoveError
from src.core.types import Color
from src.chess_engine import ChessEngine, FakeEngine, StockfishEngine
from src.chess_engine.game_state import GameState
from src.chess_engine.move_validator import parse_uci


def test_normal_move_and_expected_occupancy():
    state = GameState()
    assert state.turn() == Color.WHITE
    assert "e2e4" in state.legal_moves()

    move = state.push("e2e4")
    assert move.uci == "e2e4"
    assert move.piece == "P"
    assert move.color == Color.WHITE
    assert move.is_capture is False
    assert state.turn() == Color.BLACK

    expected = state.expected_occupancy()
    assert expected.occupancy["e2"] is None
    assert expected.occupancy["e4"] == Color.WHITE
    assert expected.pieces["e4"] == "P"


def test_capture():
    state = GameState("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
    move = state.push("e4d5")
    assert move.is_capture is True
    assert move.captured_square == "d5"
    assert move.captured_piece == "p"


@pytest.mark.parametrize("fen,uci,rook_move", [
    ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1", ("h1", "f1")),
    ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1c1", ("a1", "d1")),
    ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8g8", ("h8", "f8")),
    ("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1", "e8c8", ("a8", "d8")),
])
def test_castling(fen, uci, rook_move):
    state = GameState(fen)
    move = state.to_chess_move(uci)
    assert move.is_castling is True
    assert move.rook_move == rook_move


def test_en_passant():
    state = GameState("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    move = state.push("e5d6")
    assert move.is_en_passant is True
    assert move.is_capture is True
    assert move.captured_square == "d5"
    assert move.captured_piece == "p"


@pytest.mark.parametrize("fen,uci,piece,capture", [
    ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8q", "Q", False),
    ("1r5k/P7/8/8/8/8/8/4K3 w - - 0 1", "a7b8n", "N", True),
])
def test_promotion(fen, uci, piece, capture):
    state = GameState(fen)
    move = state.push(uci)
    assert move.promotion == piece
    assert move.is_capture is capture


def test_checkmate_and_stalemate():
    checkmate = GameState("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1")
    assert checkmate.is_game_over() is True
    assert checkmate.result() == "1-0"

    stalemate = GameState("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
    assert stalemate.is_game_over() is True
    assert stalemate.result() == "1/2-1/2"


def test_invalid_uci_raises_illegal_move_error():
    state = GameState()
    with pytest.raises(IllegalMoveError):
        state.to_chess_move("e2e5")
    with pytest.raises(IllegalMoveError):
        state.push("not-a-move")


def test_fake_engine_uses_scripted_moves_then_first_legal_fallback():
    state = GameState()
    engine = FakeEngine(["e2e4", "e2e5"])

    assert engine.best_move(state.fen(), 0.1) == "e2e4"
    # The scripted move is illegal after e2e4, so use python-chess's first legal move.
    state.push("e2e4")
    expected = next(iter(state._board.legal_moves)).uci()
    assert engine.best_move(state.fen(), 0.1) == expected
    assert engine.best_move(state.fen(), 0.1) == expected
    engine.close()


def test_fake_engine_rejects_finished_position_and_bad_time_limit():
    engine = FakeEngine()
    with pytest.raises(IllegalMoveError):
        engine.best_move("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", 1)
    with pytest.raises(ValueError):
        engine.best_move(chess.STARTING_FEN, 0)


def test_chess_engine_is_abstract():
    with pytest.raises(TypeError):
        ChessEngine()


def test_stockfish_engine_configures_options_and_returns_legal_move(monkeypatch):
    calls = {}

    class StubEngine:
        def configure(self, options):
            calls["options"] = options

        def play(self, board, limit):
            calls["time"] = limit.time
            return SimpleNamespace(move=chess.Move.from_uci("e2e4"))

        def quit(self):
            calls["quit"] = True

    def popen_uci(path, timeout):
        calls["path"] = path
        calls["timeout"] = timeout
        return StubEngine()

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", popen_uci)
    engine = StockfishEngine(
        stockfish_path="stockfish-test",
        skill_level=7,
        threads=1,
        hash_mb=64,
        timeout_s=2,
    )
    assert engine.best_move(chess.STARTING_FEN, 0.25) == "e2e4"
    assert calls["options"] == {"Skill Level": 7, "Threads": 1, "Hash": 64}
    assert calls["time"] == 0.25
    assert calls["timeout"] == 2
    engine.close()
    assert calls["quit"] is True


def test_stockfish_engine_falls_back_after_startup_failure(monkeypatch):
    def fail_start(*args, **kwargs):
        raise TimeoutError("engine startup timed out")

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", fail_start)
    engine = StockfishEngine(fallback_engine=FakeEngine(["d2d4"]))
    assert engine.best_move(chess.STARTING_FEN, 0.1) == "d2d4"
    engine.close()


def test_stockfish_engine_falls_back_after_search_timeout(monkeypatch):
    class TimedOutEngine:
        def configure(self, options):
            pass

        def play(self, board, limit):
            raise TimeoutError("search timed out")

        def quit(self):
            pass

    monkeypatch.setattr(
        chess.engine.SimpleEngine,
        "popen_uci",
        lambda *args, **kwargs: TimedOutEngine(),
    )
    engine = StockfishEngine(fallback_engine=FakeEngine(["g1f3"]))
    assert engine.best_move(chess.STARTING_FEN, 0.1) == "g1f3"
    engine.close()


def test_stockfish_engine_can_disable_crash_fallback(monkeypatch):
    def fail_start(*args, **kwargs):
        raise RuntimeError("engine crashed")

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", fail_start)
    engine = StockfishEngine(fallback_on_error=False)
    try:
        with pytest.raises(RuntimeError, match="engine crashed"):
            engine.best_move(chess.STARTING_FEN, 0.1)
    finally:
        engine.close()


@pytest.mark.skipif(shutil.which("stockfish") is None, reason="Stockfish executable is not on PATH")
def test_stockfish_live_engine_returns_legal_move():
    engine = StockfishEngine(stockfish_path=shutil.which("stockfish"), timeout_s=5)
    try:
        move = engine.best_move(chess.STARTING_FEN, 0.1)
        assert parse_uci(chess.Board(chess.STARTING_FEN), move).uci() == move
    finally:
        engine.close()
