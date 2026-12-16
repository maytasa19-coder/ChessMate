import cv2
import numpy as np
import pytest
from src.core.types import Color
from src.core.errors import VisionError
from src.vision.board_detector import detect_board, warp_board
from src.vision.grid_mapper import square_crops
from src.vision.recognize import recognize_board, state_to_dict

@pytest.fixture
def images():
    empty=np.zeros((640,640,3),np.uint8)
    for r in range(8):
        for c in range(8):
            empty[r*80:(r+1)*80,c*80:(c+1)*80]=170 if (r+c)%2==0 else 85
    occupied=empty.copy()
    cv2.circle(occupied,(40,600),24,(245,245,245),-1)
    cv2.circle(occupied,(600,40),24,(15,15,15),-1)
    return empty,occupied

CORNERS=[(0,0),(639,0),(639,639),(0,639)]

def test_grid_names(images):
    crops=square_crops(images[0])
    assert len(crops)==64
    assert list(crops)[0]=="a8"
    assert list(crops)[-1]=="h1"

def test_explicit_corners(images):
    g=detect_board(images[0],CORNERS)
    assert len(g.square_centers_px)==64
    assert warp_board(images[0],g).shape==(640,640,3)

def test_recognize_all_squares(images):
    empty,occupied=images
    state=recognize_board(occupied,empty,CORNERS,CORNERS)
    assert len(state.occupancy)==64
    assert state.occupancy["a1"]==Color.WHITE
    assert state.occupancy["h8"]==Color.BLACK
    assert sum(v is not None for v in state.occupancy.values())==2
    assert state_to_dict(state)["occupancy"]["a1"]=="white"
    assert state.pieces is None

def test_black_bottom(images):
    empty,occupied=images
    state=recognize_board(occupied,empty,CORNERS,CORNERS,False)
    assert state.occupancy["h8"]==Color.WHITE
    assert state.occupancy["a1"]==Color.BLACK

def test_invalid_image():
    with pytest.raises(VisionError):
        detect_board(None)

def test_bad_corners(images):
    with pytest.raises(VisionError):
        detect_board(images[0],[(1,1)]*4)

def test_automatic_empty_board(images):
    canvas=np.full((740,740,3),35,np.uint8)
    canvas[50:690,50:690]=images[0]
    g=detect_board(canvas)
    assert g.square_centers_px["a8"]==pytest.approx((89.5,89.5),abs=8)

def test_perspective(images):
    empty,occupied=images
    corners=np.float32([[100,60],[650,110],[700,700],[60,650]])
    h=cv2.getPerspectiveTransform(np.float32(CORNERS),corners)
    a=cv2.warpPerspective(empty,h,(800,800))
    b=cv2.warpPerspective(occupied,h,(800,800))
    state=recognize_board(b,a,corners,corners)
    assert state.occupancy["a1"]==Color.WHITE
    assert state.occupancy["h8"]==Color.BLACK
    assert sum(v is not None for v in state.occupancy.values())==2
