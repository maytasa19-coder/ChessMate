"""Image-to-BoardState public entry point and command-line interface."""
import argparse
import json
from pathlib import Path
import cv2
from src.core.errors import VisionError
from .board_detector import detect_board, warp_board
from .calibration import calibrate_empty_board
from .piece_classifier import OccupancyColorClassifier

def recognize_board(frame, empty_reference, corners=None, reference_corners=None,
                    white_at_bottom=True, classifier=None, size=640):
    geometry=detect_board(frame,corners,size,white_at_bottom)
    board=warp_board(frame,geometry,size)
    reference=calibrate_empty_board(empty_reference,reference_corners,white_at_bottom,size)
    classifier=classifier if classifier is not None else OccupancyColorClassifier()
    return classifier.classify(board,reference)

def state_to_dict(state):
    return {"occupancy":{sq:color.value if color is not None else None
                         for sq,color in state.occupancy.items()},
            "pieces":state.pieces,"confidence":state.confidence}

def _load(path):
    image=cv2.imread(str(path))
    if image is None:
        raise VisionError(f"Could not read image: {path}")
    return image

def main():
    parser=argparse.ArgumentParser(description="Recognize chessboard occupancy and colors")
    parser.add_argument("image")
    parser.add_argument("--empty",required=True,help="Photo of empty board")
    parser.add_argument("--corners",nargs=8,type=float,metavar="N",help="Four outer corner x/y pairs in pixels")
    parser.add_argument("--reference-corners",nargs=8,type=float,metavar="N")
    parser.add_argument("--black-bottom",action="store_true")
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    def pairs(values):
        return list(zip(values[::2],values[1::2])) if values else None
    try:
        state=recognize_board(_load(args.image),_load(args.empty),pairs(args.corners),
                              pairs(args.reference_corners),not args.black_bottom)
        output=json.dumps(state_to_dict(state),indent=2)
        if args.output:
            args.output.write_text(output+"\n",encoding="utf-8")
        print(output)
    except VisionError as exc:
        parser.exit(2,f"Vision error: {exc}\n")

if __name__=="__main__":
    main()
