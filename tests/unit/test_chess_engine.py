"""Unit tests for the python-chess GameState wrapper and move helpers."""

import pytest
import chess

from src.core.errors import IllegalMoveError
from src.core.types import Color
from src.chess_engine.game_state import GameState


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
