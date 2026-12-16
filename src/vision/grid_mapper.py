"""Map rectified board pixels to algebraic squares."""
from .preprocess import validate_frame

def square_crops(board, inset=.15):
    board = validate_frame(board)
    h,w = board.shape[:2]
    if h!=w or h%8 or not 0<=inset<.5:
        raise ValueError("Expected square board divisible by 8 and valid inset")
    cell=h//8
    pad=int(cell*inset)
    return {f"{chr(97+c)}{8-r}":board[r*cell+pad:(r+1)*cell-pad,c*cell+pad:(c+1)*cell-pad]
            for r in range(8) for c in range(8)}
