# Vision test images

Place an empty-board reference named `empty.jpg` and a matching photo with pieces named `position.jpg` here. Use the same board, lighting and camera angle. The full board must be visible and the white side should face the bottom of the image, unless using `--black-bottom`.

Run from the project root:

```powershell
python -m pip install -r requirements.txt
python -m pytest tests/unit/test_vision.py -v
python -m src.vision.recognize tests/test_images/position.jpg --empty tests/test_images/empty.jpg --output board_state.json
```

If automatic detection fails, add `--corners x1 y1 x2 y2 x3 y3 x4 y4` and `--reference-corners x1 y1 x2 y2 x3 y3 x4 y4` with actual image pixel coordinates of the outer playable board corners (top-left, top-right, bottom-right, bottom-left).

The output contains all 64 squares, each white, black or null, plus heuristic confidence. Piece identity is not implemented: pieces is null. Real images require threshold calibration. Synthetic tests do not prove physical-board accuracy.
