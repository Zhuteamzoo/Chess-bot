"""
chessy_ai_V2.py
---------------
Reads your chess.com board via OpenCV, feeds the position to Stockfish,
and returns a humanized move (strong but not engine-perfect).

Requirements:
    pip install stockfish pyautogui
    stockfish.exe in the same folder as this script

Usage:
    python chessy_ai_V2.py
"""

import threading
import time
import random
import os
import sys
import tkinter as tk
from tkinter import ttk

import pyautogui
from stockfish import Stockfish
from board_reader import BoardReader

# ── Config ────────────────────────────────────────────────────────────────────

SCRIPT_DIR     = os.path.dirname(os.path.abspath(__file__))
STOCKFISH_PATH = os.path.join(SCRIPT_DIR, "stockfish.exe")

# Chess.com board position (measured from your screen layout)
#Analysis Layout
#BOARD_LEFT   = 436
#BOARD_TOP    = 230
#SQUARE_SIZE  = 150

#Friendly match
#BOARD_LEFT   = 333
#BOARD_TOP    = 229
#SQUARE_SIZE  = 150

BOARD_LEFT   = 333
BOARD_TOP    = 229
SQUARE_SIZE  = 150
BOARD_REGION = (BOARD_LEFT, BOARD_TOP, SQUARE_SIZE * 8, SQUARE_SIZE * 8)

STOCKFISH_DEPTH = 15
TOP_MOVES = 10
INACCURACY_CHANCE = 0.15

POLL_INTERVAL = 0.5          # seconds between board checks
STABILIZE_DELAY = 0.2        # wait for board animation after a change


# ── Humanizer ─────────────────────────────────────────────────────────────────

def estimate_complexity(top_moves: list) -> float:
    if len(top_moves) < 2:
        return 0.3

    scores = []
    for m in top_moves:
        cp = m.get("Centipawn")
        mate = m.get("Mate")
        if mate is not None:
            scores.append(10000 if mate > 0 else -10000)
        elif cp is not None:
            scores.append(cp)

    if len(scores) < 2:
        return 0.3

    spread = abs(scores[0] - scores[-1])
    complexity = max(0.0, min(1.0, 1.0 - (spread / 200.0)))
    return complexity


def pick_move(top_moves: list, is_inaccuracy: bool) -> dict:
    n = len(top_moves)

    if is_inaccuracy and n >= 4:
        pool = top_moves[3:min(5, n)]
        return random.choice(pool)

    if n >= 4:
        pool    = top_moves[1:4]
        weights = [0.55, 0.30, 0.15][:len(pool)]
        return random.choices(pool, weights=weights, k=1)[0]

    if n >= 2:
        return top_moves[1]

    return top_moves[0]


def square_center(square: str) -> tuple[int, int]:
    """Return screen (x, y) pixel center for a square like 'e2'."""
    col = ord(square[0]) - ord("a")
    row = 8 - int(square[1])
    x = BOARD_LEFT + col * SQUARE_SIZE + SQUARE_SIZE // 2
    y = BOARD_TOP + row * SQUARE_SIZE + SQUARE_SIZE // 2
    return x, y


def format_move_score(move_info: dict) -> str:
    cp = move_info.get("Centipawn")
    mate = move_info.get("Mate")
    if mate is not None:
        return f"M{mate}"
    if cp is not None:
        return f"{cp} cp"
    return "-"


def execute_move_on_board(move: str):
    """Left-click source square, then left-click destination square."""
    from_sq = move[:2]
    to_sq   = move[2:4]
    fx, fy = square_center(from_sq)
    tx, ty = square_center(to_sq)

    # Left-click on source square
    pyautogui.moveTo(fx, fy)
    pyautogui.click()
    time.sleep(0.1)

    # Left-click on destination square
    pyautogui.moveTo(tx, ty, duration=0.15)
    pyautogui.click()

    # Handle promotion if needed
    if len(move) == 5:
        time.sleep(0.3)
        pyautogui.click(tx, ty)

# ── Main AI class ─────────────────────────────────────────────────────────────

class ChessAI:
    def __init__(self, play_as: str = "w"):
        self.play_as = play_as
        self.reader  = BoardReader(
            templates_dir=os.path.join(SCRIPT_DIR, "templates")
        )
        self._init_stockfish()

    def _init_stockfish(self):
        if not os.path.exists(STOCKFISH_PATH):
            raise FileNotFoundError(
                f"stockfish.exe not found at: {STOCKFISH_PATH}\n"
                f"Download from https://stockfishchess.org/download/ "
                f"and place stockfish.exe in your Chess bot folder."
            )
        self.sf = Stockfish(
            path=STOCKFISH_PATH,
            depth=STOCKFISH_DEPTH,
            parameters={
                "Threads": 2,
                "Minimum Thinking Time": 0,
            }
        )
        self.current_phase = "Unknown"
        self.current_depth = STOCKFISH_DEPTH
        print(f"[ChessAI] Stockfish loaded (depth={STOCKFISH_DEPTH})")

    def _count_pieces_from_fen(self, fen: str) -> int:
        placement = fen.split(" ")[0]
        return sum(int(ch) if ch.isdigit() else 1 for ch in placement if ch != "/")

    def get_game_phase_from_fen(self, fen: str) -> tuple[str, int, int]:
        pieces = self._count_pieces_from_fen(fen)
        if 28 <= pieces <= 32:
            return "Opening", 5, pieces
        if 14 <= pieces < 28:
            return "Middle game", 10, pieces
        return "End game", 15, pieces

    def _set_stockfish_depth(self, depth: int) -> None:
        if getattr(self, "sf", None):
            self.sf.set_depth(depth)
        self.current_depth = depth

    def analyze_position(self, fen: str) -> dict | None:
        """
        Run Stockfish + humanizer on a FEN.
        Returns dict with move, top_moves, chosen, complexity, is_inaccuracy.
        """
        if not self.sf.is_fen_valid(fen):
            print(f"[ChessAI] Invalid FEN: {fen}")
            return None

        phase, depth, piece_count = self.get_game_phase_from_fen(fen)
        self.current_phase = phase
        self._set_stockfish_depth(depth)

        self.sf.set_fen_position(fen)
        top_moves = self.sf.get_top_moves(TOP_MOVES)

        print(f"  Game phase: {phase} (pieces={piece_count}, depth={depth})")

        if not top_moves:
            print("[ChessAI] No legal moves found — game over?")
            return None

        move = top_moves[0]["Move"]

        print(f"\n{'-' * 50}")
        print(f"  Best move: {move}")
        print(f"  Top candidates      :")
        for i, m in enumerate(top_moves):
            marker = " <- PLAYING" if i == 0 else ""
            print(f"    #{i + 1}  {m['Move']}  ({format_move_score(m)}){marker}")
        print(f"{'-' * 50}")

        return {
            "move": move,
            "top_moves": top_moves,
            "phase": phase,
            "depth": depth,
        }

    def get_move(self, fen: str) -> str | None:
        result = self.analyze_position(fen)
        return result["move"] if result else None

    def _read_board(self) -> dict | None:
        screenshot = self.reader.take_screenshot()
        board = self.reader.read_board(screenshot)
        return board if board else None

    def read_and_suggest(self) -> str | None:
        print("\n[ChessAI] Taking screenshot and reading board...")
        board = self._read_board()

        if not board:
            print("[ChessAI] Board appears empty — is the window visible?")
            return None

        self.reader.print_board(board)
        fen = self.reader.board_to_fen(board, active=self.play_as)
        print(f"  FEN: {fen}")

        move = self.get_move(fen)

        if move:
            from_sq = move[:2]
            to_sq   = move[2:4]
            promo   = f" (promote to {move[4].upper()})" if len(move) == 5 else ""
            print(f"\n  PLAY:  {from_sq.upper()} -> {to_sq.upper()}{promo}\n")

        return move

    def _read_board_stable(self) -> dict | None:
        """Read board after a change and wait briefly for animations to settle."""
        time.sleep(STABILIZE_DELAY)
        current = self._read_board()
        if current:
            return current

        for _ in range(3):
            time.sleep(POLL_INTERVAL / 2)
            current = self._read_board()
            if current:
                return current
        return None

    def _apply_move_to_board(self, board: dict, move: str) -> dict:
        result = board.copy()
        from_sq = move[:2]
        to_sq = move[2:4]
        piece = result.pop(from_sq, None)

        if not piece:
            return result

        # Handle promotion
        if len(move) == 5:
            promo = move[4].upper()
            color = piece[0]
            piece = f"{color}{promo}"

        result[to_sq] = piece

        # Handle castling rook move
        if piece[1] == 'K' and from_sq in ('e1', 'e8'):
            if to_sq == 'g1':
                rook_from, rook_to = 'h1', 'f1'
            elif to_sq == 'c1':
                rook_from, rook_to = 'a1', 'd1'
            elif to_sq == 'g8':
                rook_from, rook_to = 'h8', 'f8'
            elif to_sq == 'c8':
                rook_from, rook_to = 'a8', 'd8'
            else:
                rook_from = rook_to = None

            if rook_from and rook_from in board:
                rook_piece = result.pop(rook_from, None)
                if rook_piece:
                    result[rook_to] = rook_piece

        return result

    def _board_difference_count(self, board_a: dict, board_b: dict) -> int:
        keys = set(board_a) | set(board_b)
        return sum(1 for key in keys if board_a.get(key) != board_b.get(key))

    def _board_has_yellow_highlight(self, board_crop: object) -> bool:
        import numpy as np

        b = board_crop[:, :, 0].astype(np.int16)
        g = board_crop[:, :, 1].astype(np.int16)
        r = board_crop[:, :, 2].astype(np.int16)

        mask = (
            (b < 110) &
            (g > 160) &
            (r > 160) &
            ((g - b) > 50) &
            ((r - b) > 50)
        )
        return int(np.count_nonzero(mask)) > 1500

    def _wait_for_board_change(self, previous_board: dict, stop_event: threading.Event) -> dict | None:
        """
        Wait for board pixels to change significantly, indicating a move.
        Returns the new board state when change is detected.
        """
        y1 = BOARD_TOP
        y2 = BOARD_TOP + SQUARE_SIZE * 8
        x1 = BOARD_LEFT
        x2 = BOARD_LEFT + SQUARE_SIZE * 8

        baseline_pixels = self.reader.take_screenshot()[y1:y2, x1:x2]
        import numpy as np

        area = baseline_pixels.shape[0] * baseline_pixels.shape[1]

        # Poll continuously until the board diverges strongly from the first screenshot.
        while not stop_event.is_set():
            time.sleep(0.01)
            curr_pixels = self.reader.take_screenshot()[y1:y2, x1:x2]

            if self._board_has_yellow_highlight(curr_pixels):
                current = self._read_board()
                if current and current != previous_board:
                    return current
                continue

            diff = np.abs(curr_pixels.astype(int) - baseline_pixels.astype(int))
            per_pixel = diff.max(axis=2)
            changed = int(np.count_nonzero(per_pixel > 10))
            ratio = changed / area

            if ratio > 0.001:
                current = self._read_board()
                if current and current != previous_board:
                    return current

        return None

    # ── Lightweight background watcher (used only while waiting for opponent) ──
    def _start_opponent_watcher(self, baseline_board: dict, stop_event: threading.Event) -> threading.Event:
        """Start a background thread that watches the board region and sets
        an event when a change (opponent move) is detected. Returns the event.
        The detected board will be stored in `self._watch_result`.
        """
        y1 = BOARD_TOP
        y2 = BOARD_TOP + SQUARE_SIZE * 8
        x1 = BOARD_LEFT
        x2 = BOARD_LEFT + SQUARE_SIZE * 8

        baseline_pixels = self.reader.take_screenshot()[y1:y2, x1:x2]
        import numpy as np

        area = baseline_pixels.shape[0] * baseline_pixels.shape[1]

        watch_event = threading.Event()

        def _watcher():
            try:
                while not stop_event.is_set() and not watch_event.is_set():
                    time.sleep(0.01)
                    curr_pixels = self.reader.take_screenshot()[y1:y2, x1:x2]
                    if self._board_has_yellow_highlight(curr_pixels):
                        current = self._read_board()
                        if current and current != baseline_board:
                            self._watch_result = current
                            watch_event.set()
                            return
                        continue

                    diff = np.abs(curr_pixels.astype(int) - baseline_pixels.astype(int))
                    per_pixel = diff.max(axis=2)
                    changed = int(np.count_nonzero(per_pixel > 10))
                    ratio = changed / area
                    if ratio > 0.001:
                        current = self._read_board()
                        if current and current != baseline_board:
                            self._watch_result = current
                            watch_event.set()
                            return
            except Exception:
                # Fail silently; main loop will fallback to full watcher
                pass

        th = threading.Thread(target=_watcher, daemon=True)
        th.start()

        # Keep reference so we can stop/join later
        self._watch_thread = th
        self._watch_event = watch_event
        self._watch_result = None
        return watch_event

    def _stop_opponent_watcher(self):
        """Signal the watcher to stop and join its thread briefly."""
        ev = getattr(self, "_watch_event", None)
        th = getattr(self, "_watch_thread", None)
        if ev:
            ev.set()
        if th and th.is_alive():
            th.join(timeout=0.2)
        self._watch_event = None
        self._watch_thread = None

    def run_auto_loop(self, callbacks=None, stop_event: threading.Event | None = None):
        """
        Auto game loop. Optional callbacks dict:
            on_turn(text), on_analysis(result), on_status(text), on_move_played(move)
        """
        if stop_event is None:
            stop_event = threading.Event()

        cb = callbacks or {}

        def notify(key, *args):
            fn = cb.get(key)
            if fn:
                fn(*args)

        notify("on_turn", "Your turn")
        notify("on_status", "Assuming it is your turn. Reading board...")
        time.sleep(0.5)

        move_number = 1
        
        while not stop_event.is_set():
            notify("on_status", f"Move {move_number}: analyzing position...")
            board = self._read_board()
            if not board:
                notify("on_status", "Board not visible — retrying...")
                time.sleep(2)
                continue

            self.reader.print_board(board)
            fen = self.reader.board_to_fen(board, active=self.play_as)
            print(f"  FEN: {fen}")

            result = self.analyze_position(fen)
            if not result:
                notify("on_status", "No legal moves — game over?")
                break

            move = result["move"]
            notify("on_analysis", result)

            from_sq = move[:2]
            to_sq   = move[2:4]
            promo   = f" (promote to {move[4].upper()})" if len(move) == 5 else ""
            print(f"\n  PLAY:  {from_sq.upper()} -> {to_sq.upper()}{promo}\n")

            notify("on_status", f"Playing {from_sq.upper()} -> {to_sq.upper()}...")
            time.sleep(0.08)
            execute_move_on_board(move)
            notify("on_move_played", move)

            # Instantly update GUI to opponent's turn the moment left-click completes
            notify("on_turn", "Waiting for opponent")
            notify("on_status", "Waiting for opponent's move...")

            # Wait for OUR move to register on the board
            board_after_our_move = self._wait_for_board_change(board, stop_event)
            if not board_after_our_move or stop_event.is_set():
                break

            # If the board already differs from the expected board after our move,
            # then the opponent may have moved before the watcher could start.
            expected_after_our_move = self._apply_move_to_board(board, move)
            diff_count = self._board_difference_count(board_after_our_move, expected_after_our_move)

            if diff_count > 3:
                opponent_board = board_after_our_move
            else:
                # Wait for OPPONENT's move to register on the board.
                # Start a lightweight background watcher so detection can happen
                # even while other parts of the loop are busy.
                watch_ev = self._start_opponent_watcher(board_after_our_move, stop_event)

                opponent_board = None
                try:
                    # Wait repeatedly with a short timeout so we can respond to stop_event
                    while not watch_ev.wait(timeout=0.05):
                        if stop_event.is_set():
                            break

                    opponent_board = getattr(self, "_watch_result", None)
                finally:
                    self._stop_opponent_watcher()

                # If watcher failed to detect (rare), fall back to the full-board watcher
                if not opponent_board and not stop_event.is_set():
                    opponent_board = self._wait_for_board_change(board_after_our_move, stop_event)

            if not opponent_board or stop_event.is_set():
                break

            notify("on_turn", "Your turn")
            move_number += 1

        notify("on_status", "Stopped.")


# ── GUI ───────────────────────────────────────────────────────────────────────

class ChessAIGui:
    def __init__(self):
        self.root = tk.Tk()
        self.root.attributes('-topmost', True)
        self.root.title("Chess AI")
        self.root.geometry("520x520")
        self.root.resizable(False, False)

        self.ai: ChessAI | None = None
        self.stop_event = threading.Event()
        self.game_thread: threading.Thread | None = None

        self._build_ui()

    def _build_ui(self):
        pad = {"padx": 8, "pady": 4}
        color_frame = ttk.LabelFrame(self.root, text="Your color (this game)")
        color_frame.pack(fill="x", **pad)

        self.color_var = tk.StringVar(value="w")
        self.white_radio = ttk.Radiobutton(color_frame, text="White", variable=self.color_var, value="w")
        self.white_radio.pack(side="left", padx=12)
        self.black_radio = ttk.Radiobutton(color_frame, text="Black", variable=self.color_var, value="b")
        self.black_radio.pack(side="left", padx=12)

        btn_frame = ttk.Frame(self.root)
        btn_frame.pack(fill="x", **pad)
        self.start_btn = ttk.Button(btn_frame, text="Start", command=self._start_game)
        self.start_btn.pack(side="left", expand=True, fill="x", padx=(0, 4))
        self.stop_btn = ttk.Button(btn_frame, text="Stop", command=self._stop_game, state="disabled")
        self.stop_btn.pack(side="left", expand=True, fill="x")

        self.turn_label = ttk.Label(self.root, text="Turn: —", font=("Segoe UI", 10, "bold"))
        self.turn_label.pack(anchor="w", **pad)

        main_frame = ttk.Frame(self.root)
        main_frame.pack(fill="both", expand=True, **pad)
        main_frame.columnconfigure(0, weight=1)
        main_frame.columnconfigure(1, weight=0)

        moves_frame = ttk.LabelFrame(main_frame, text="Top 10 moves")
        moves_frame.grid(row=0, column=0, sticky="nsew")
        moves_frame.columnconfigure(0, weight=1)
        moves_frame.columnconfigure(1, weight=1)

        left_header = ttk.Label(moves_frame, text="1-5", font=("Segoe UI", 9, "bold"))
        right_header = ttk.Label(moves_frame, text="6-10", font=("Segoe UI", 9, "bold"))
        left_header.grid(row=0, column=0, sticky="w", padx=4, pady=(4, 2))
        right_header.grid(row=0, column=1, sticky="w", padx=4, pady=(4, 2))

        self.move_labels: list[tk.Label] = []
        for i in range(TOP_MOVES):
            lbl = tk.Label(
                moves_frame,
                text=f"{i + 1}. —",
                anchor="w",
                font=("Consolas", 9),
                bg="#f0f0f0",
                padx=6,
                pady=3,
            )
            row = (i % 5) + 1
            col = 0 if i < 5 else 1
            lbl.grid(row=row, column=col, sticky="ew", padx=4, pady=1)
            self.move_labels.append(lbl)

        info_frame = ttk.LabelFrame(main_frame, text="Stockfish info")
        info_frame.grid(row=0, column=1, sticky="n", padx=(8, 0), pady=0)
        info_frame.columnconfigure(0, weight=1)

        self.phase_label = ttk.Label(info_frame, text="Phase: —", font=("Segoe UI", 10, "bold"))
        self.phase_label.pack(anchor="w", padx=8, pady=(8, 4))
        self.depth_label = ttk.Label(info_frame, text="Stockfish depth: —", font=("Segoe UI", 10, "bold"))
        self.depth_label.pack(anchor="w", padx=8, pady=(0, 8))

        self.status_label = ttk.Label(self.root, text="Pick a color and press Start.", wraplength=500)
        self.status_label.pack(anchor="w", **pad)

    def _ui(self, fn):
        self.root.after(0, fn)

    def _set_turn(self, text: str):
        self.turn_label.config(text=f"Turn: {text}")
        self.root.update_idletasks()

    def _set_status(self, text: str):
        self.status_label.config(text=text)
        self.root.update_idletasks()

    def _show_analysis(self, result: dict):
        if not result or "top_moves" not in result or "move" not in result:
            return
        self.phase_label.config(text=f"Phase: {result.get('phase', '—')}")
        self.depth_label.config(text=f"Stockfish depth: {result.get('depth', '—')}")
        chosen_move = result["move"]
        for i, lbl in enumerate(self.move_labels):
            if i < len(result["top_moves"]):
                m = result["top_moves"][i]
                uci = m["Move"]
                readable = f"{uci[:2].upper()} -> {uci[2:4].upper()}"
                score = format_move_score(m)
                text = f"{i + 1}. {readable}  ({score})"
                bg = "#90EE90" if i == 0 else "#f0f0f0"
            else:
                text = f"{i + 1}. —"
                bg = "#f0f0f0"
            lbl.config(text=text, bg=bg)


    def _start_game(self):
        if self.game_thread and self.game_thread.is_alive():
            return

        self.stop_event.clear()
        color = self.color_var.get()
        color_name = "White" if color == "w" else "Black"

        try:
            self.ai = ChessAI(play_as=color)
        except FileNotFoundError as e:
            self._set_status(str(e))
            return

        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.white_radio.config(state="disabled")
        self.black_radio.config(state="disabled")
        self._set_turn("Starting...")
        self._set_status(f"Playing as {color_name}. Switch to chess.com.")

        callbacks = {
            "on_turn": lambda t: self.root.after(0, self._set_turn, t),
            "on_status": lambda t: self.root.after(0, self._set_status, t),
            "on_analysis": lambda r: self.root.after(0, self._show_analysis, r),
            "on_move_played": lambda m: self.root.after(0, self._set_status, f"Played {m[:2].upper()} -> {m[2:4].upper()}"),
        }

        self.game_thread = threading.Thread(
            target=self.ai.run_auto_loop,
            args=(callbacks, self.stop_event),
            daemon=True,
        )
        self.game_thread.start()

    def _stop_game(self):
        self.stop_event.set()
        self.start_btn.config(state="normal")
        self.stop_btn.config(state="disabled")
        self.white_radio.config(state="normal")
        self.black_radio.config(state="normal")
        self._set_status("Stopping...")
        self._set_turn("Stopped")

    def run(self):
        self.root.mainloop()


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("w", "b", "white", "black"):
        arg = sys.argv[1].lower()
        color = "w" if arg in ("w", "white") else "b"
        ai = ChessAI(play_as=color)
        ai.run_auto_loop()
    else:
        ChessAIGui().run()