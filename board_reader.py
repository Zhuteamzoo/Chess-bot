"""
board_reader.py
---------------
Reads your pygame chess window (positioned to match chess.com layout)
and returns the current board state using OpenCV template matching.

Usage:
    from board_reader import BoardReader
    reader = BoardReader()
    board = reader.read_board()   # returns dict like {'e1': 'wK', ...}
    fen   = reader.board_to_fen(board)
"""

import cv2
import numpy as np
from PIL import ImageGrab
import os

# ── Board constants (measured from your chess.com-aligned window) ────────────
BOARD_LEFT   = 333
BOARD_TOP    = 229
SQUARE_SIZE  = 150
THRESHOLD    = 0.6   # match confidence cutoff — below this = empty square

# ── Piece labels ─────────────────────────────────────────────────────────────
ALL_PIECES = ['wK','wQ','wR','wB','wN','wP',
              'bK','bQ','bR','bB','bN','bP']

FILES = 'abcdefgh'


class BoardReader:
    def __init__(self, templates_dir: str = "templates", board_region: tuple = None,
                 square_coords: list = None, square_size: int = None):
        """
        templates_dir: folder containing wK.png, wQ.png ... bP.png
        board_region: (left, top, width, height) for board crop — uses defaults if None
        square_coords: list of (x, y, width, height) for each square — uses defaults if None
        square_size: pixel size of each square — derived from board_region if omitted
        """
        if not os.path.isabs(templates_dir):
            templates_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), templates_dir)
        self.templates_dir = templates_dir
        
        # Use provided coordinates or fall back to defaults
        if board_region:
            self.board_left, self.board_top, board_w, board_h = board_region
            self.square_size = square_size or (board_w // 8)
        else:
            self.board_left = BOARD_LEFT
            self.board_top = BOARD_TOP
            self.square_size = square_size or SQUARE_SIZE

        self.square_coords = square_coords  # Can be used for custom layouts
        
        self.templates = self._load_templates()

    # ── Setup ────────────────────────────────────────────────────────────────

    def _load_templates(self) -> dict:
        templates = {}
        for piece in ALL_PIECES:
            path = os.path.join(self.templates_dir, f"{piece}.png")
            if not os.path.exists(path):
                raise FileNotFoundError(
                    f"Template not found: {path}\n"
                    f"Run template extraction first."
                )
            tmpl = cv2.imread(path)
            h, w = tmpl.shape[:2]
            if h != self.square_size or w != self.square_size:
                tmpl = cv2.resize(tmpl, (self.square_size, self.square_size))
            templates[piece] = tmpl
        print(f"[BoardReader] Loaded {len(templates)} piece templates from '{self.templates_dir}'")
        return templates

    # ── Screenshot ───────────────────────────────────────────────────────────

    def take_screenshot(self) -> np.ndarray:
        """Grab the full screen and return as a BGR numpy array (OpenCV format)."""
        pil_img = ImageGrab.grab()
        return cv2.cvtColor(np.array(pil_img), cv2.COLOR_RGB2BGR)

    # ── Single square detection ───────────────────────────────────────────────

    def detect_square(self, screenshot: np.ndarray, col: int, row: int):
        """
        col: 0=a-file ... 7=h-file
        row: 0=rank 8  ... 7=rank 1
        Returns (piece_str, score) e.g. ('wK', 0.98) or (None, 0.12)
        """
        x = self.board_left + col * self.square_size
        y = self.board_top  + row * self.square_size
        crop = screenshot[y : y + self.square_size, x : x + self.square_size]

        best_piece = None
        best_score = -1.0

        for piece, tmpl in self.templates.items():
            result = cv2.matchTemplate(crop, tmpl, cv2.TM_CCOEFF_NORMED)
            score = float(result[0][0])
            if score > best_score:
                best_score = score
                best_piece = piece

        if best_score >= THRESHOLD:
            return best_piece, best_score
        return None, best_score

    # ── Full board read ───────────────────────────────────────────────────────

    def read_board(self, screenshot: np.ndarray = None) -> dict:
        """
        Reads all 64 squares.
        Returns a dict mapping square name → piece string, e.g.:
            {'e1': 'wK', 'e8': 'bK', 'a2': 'wP', ...}
        Empty squares are omitted.
        """
        if screenshot is None:
            screenshot = self.take_screenshot()

        board = {}
        for row in range(8):
            for col in range(8):
                piece, score = self.detect_square(screenshot, col, row)
                if piece:
                    square = f"{FILES[col]}{8 - row}"
                    board[square] = piece

        return board

    # ── FEN conversion ────────────────────────────────────────────────────────

    def board_to_fen(self, board: dict, active: str = 'w') -> str:
        fen_map = {
            'wK':'K','wQ':'Q','wR':'R','wB':'B','wN':'N','wP':'P',
            'bK':'k','bQ':'q','bR':'r','bB':'b','bN':'n','bP':'p',
        }

        rows = []
        for rank in range(8, 0, -1):
            empty = 0
            row_str = ''
            for file in FILES:
                piece = board.get(f"{file}{rank}")
                if piece:
                    if empty:
                        row_str += str(empty)
                        empty = 0
                    row_str += fen_map[piece]
                else:
                    empty += 1
            if empty:
                row_str += str(empty)
            rows.append(row_str)

        position = '/'.join(rows)

        # Determine castling rights based on king/rook home-square presence
        castling = ''
        if board.get('e1') == 'wK' and board.get('h1') == 'wR':
            castling += 'K'
        if board.get('e1') == 'wK' and board.get('a1') == 'wR':
            castling += 'Q'
        if board.get('e8') == 'bK' and board.get('h8') == 'bR':
            castling += 'k'
        if board.get('e8') == 'bK' and board.get('a8') == 'bR':
            castling += 'q'
        if not castling:
            castling = '-'

        fen = f"{position} {active} {castling} - 0 1"
        return fen

    # ── Debug helpers ─────────────────────────────────────────────────────────

    def print_board(self, board: dict):
        """Pretty-print the detected board to console."""
        print("  a  b  c  d  e  f  g  h")
        for rank in range(8, 0, -1):
            row = f"{rank} "
            for file in FILES:
                piece = board.get(f"{file}{rank}", '..')
                row += f"{piece} " if piece != '..' else ".. "
            print(row)
        print()

    def save_debug_image(self, screenshot: np.ndarray, board: dict,
                         output_path: str = "debug_board.png"):
        """Save screenshot with detected pieces labelled on each square."""
        debug = screenshot.copy()
        font = cv2.FONT_HERSHEY_SIMPLEX

        for row in range(8):
            for col in range(8):
                x = self.board_left + col * self.square_size
                y = self.board_top  + row * self.square_size
                square = f"{FILES[col]}{8 - row}"
                piece  = board.get(square)

                # Draw square border
                color = (0, 255, 0) if piece else (100, 100, 100)
                cv2.rectangle(debug, (x, y),
                              (x + self.square_size, y + self.square_size), color, 2)

                # Label piece
                if piece:
                    cv2.putText(debug, piece,
                                (x + 10, y + self.square_size // 2),
                                font, 0.9, (0, 255, 0), 2)

        cv2.imwrite(output_path, debug)
        print(f"[BoardReader] Debug image saved → {output_path}")


# ── Quick test ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys

    reader = BoardReader(templates_dir="templates")

    # If a screenshot path is passed, use that instead of a live grab
    if len(sys.argv) > 1:
        img_path = sys.argv[1]
        screenshot = cv2.imread(img_path)
        print(f"[Test] Using image: {img_path}")
    else:
        print("[Test] Taking live screenshot in 3 seconds — switch to your game window!")
        import time
        time.sleep(3)
        screenshot = reader.take_screenshot()

    board = reader.read_board(screenshot)
    reader.print_board(board)

    fen = reader.board_to_fen(board)
    print(f"FEN: {fen}")

    reader.save_debug_image(screenshot, board, "debug_board.png")