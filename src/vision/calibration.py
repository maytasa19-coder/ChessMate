"""Create an empty-board reference in canonical orientation."""
from .board_detector import detect_board, warp_board

def calibrate_empty_board(frame, corners=None, white_at_bottom=True, size=640):
    geometry=detect_board(frame,corners,size,white_at_bottom)
    return warp_board(frame,geometry,size)
