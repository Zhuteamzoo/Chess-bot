"""Save a screenshot with the current board-coordinate grid drawn on top."""
import importlib
import os
import time

import cv2

import chessy_ai_V2

OUTPUT_PATH = os.path.join(chessy_ai_V2.SCRIPT_DIR, "board_grid_debug.png")
FILES = "abcdefgh"


def get_coords():
    """Always reload chessy_ai_V2 so unsaved-editor runs still need a save first."""
    importlib.reload(chessy_ai_V2)
    return chessy_ai_V2.BOARD_LEFT, chessy_ai_V2.BOARD_TOP, chessy_ai_V2.SQUARE_SIZE


def main():
    board_left, board_top, square_size = get_coords()

    print("Taking screenshot in 3 seconds — make sure chess.com is visible...")
    print(f"Using coords: left={board_left}, top={board_top}, square_size={square_size}")
    time.sleep(3)

    from board_reader import BoardReader

    screenshot = BoardReader().take_screenshot()
    h, w = screenshot.shape[:2]
    debug = screenshot.copy()

    for row in range(8):
        for col in range(8):
            x = board_left + col * square_size
            y = board_top + row * square_size
            cv2.rectangle(
                debug,
                (x, y),
                (x + square_size, y + square_size),
                (0, 255, 0),
                2,
            )
            square = f"{FILES[col]}{8 - row}"
            cv2.putText(
                debug,
                square,
                (x + 4, y + 20),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (0, 255, 0),
                1,
            )

    x2 = board_left + 8 * square_size
    y2 = board_top + 8 * square_size
    cv2.rectangle(debug, (board_left, board_top), (x2, y2), (0, 0, 255), 3)

    label = f"left={board_left}  top={board_top}  size={square_size}  screen={w}x{h}"
    cv2.rectangle(debug, (10, 10), (10 + 8 * len(label), 40), (0, 0, 0), -1)
    cv2.putText(debug, label, (15, 35), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)

    if board_left + 8 * square_size > w or board_top + 8 * square_size > h:
        warn = "WARNING: grid extends off-screen!"
        cv2.putText(debug, warn, (15, 65), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)

    cv2.imwrite(OUTPUT_PATH, debug)
    print(f"Saved -> {OUTPUT_PATH}")
    print("Note: only board_grid_debug.png is updated (not board_grid_on_reference.png).")
    print("Close and reopen the PNG if the preview looks stale.")


if __name__ == "__main__":
    main()
