"""
chess_ai.py
-----------
Reads your pygame chess board via OpenCV, feeds the position to Stockfish,
and returns a humanized move (strong but not engine-perfect).

Requirements:
    pip install stockfish
    stockfish.exe in the same folder as this script

Usage:
    python chess_ai.py          # live screenshot mode
    python chess_ai.py loop     # keeps running after each move
"""

import time
import random
import os
import sys

from stockfish import Stockfish
from board_reader import BoardReader

# ── Config ────────────────────────────────────────────────────────────────────

# Path to stockfish executable — assumed to be next to this script
SCRIPT_DIR     = os.path.dirname(os.path.abspath(__file__))
STOCKFISH_PATH = os.path.join(SCRIPT_DIR, "stockfish.exe")

# How deep Stockfish thinks (higher = stronger, slower)
# 15 = roughly 1800-2000 Elo strength before humanizer kicks in
STOCKFISH_DEPTH = 15

# How many candidate moves to fetch from Stockfish
TOP_MOVES = 5

# Thinking time: always between 3 and 10 seconds (feels human)
THINK_MIN = 3.0
THINK_MAX = 10.0

# Chance (0.0-1.0) of playing an inaccuracy/miss instead of a strong move
INACCURACY_CHANCE = 0.15


# ── Humanizer ─────────────────────────────────────────────────────────────────

def human_think(position_complexity: float = 0.5) -> float:
    """
    Returns a thinking time in seconds.
    position_complexity: 0.0 (simple) to 1.0 (complex)
    More complex positions → lean toward longer think time.
    """
    # Base range 3-10s, weighted toward longer for complex positions
    low  = THINK_MIN + position_complexity * 2.0   # 3s to 5s
    high = THINK_MIN + position_complexity * (THINK_MAX - THINK_MIN)  # 3s to 10s
    think_time = random.triangular(low, high, low + (high - low) * 0.4)
    return round(min(max(think_time, THINK_MIN), THINK_MAX), 2)


def estimate_complexity(top_moves: list) -> float:
    """
    Estimate position complexity 0-1 based on how close the top moves' scores are.
    If all top moves have similar scores → complex/unclear position → think longer.
    If best move is clearly much better → simple position → think shorter.
    """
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
    # Small spread (moves close in value) = complex
    # Large spread (one move clearly best) = simple
    complexity = max(0.0, min(1.0, 1.0 - (spread / 200.0)))
    return complexity


def pick_move(top_moves: list, is_inaccuracy: bool) -> dict:
    """
    Pick which move to play from the top candidates.

    Normal play  → weighted random from moves 2-4 (avoids the #1 engine move)
    Inaccuracy   → pick move 4 or 5 (noticeably weaker but not a blunder)
    """
    n = len(top_moves)

    if is_inaccuracy and n >= 4:
        # Pick from the bottom of the candidate list (move 4 or 5)
        pool = top_moves[3:min(5, n)]
        return random.choice(pool)

    if n >= 4:
        # Normal: pick from moves 2, 3, 4 with weights
        # Move 2 picked more often than 3, 3 more than 4
        pool    = top_moves[1:4]
        weights = [0.55, 0.30, 0.15][:len(pool)]
        return random.choices(pool, weights=weights, k=1)[0]

    if n >= 2:
        # Fewer candidates available — pick move 2
        return top_moves[1]

    # Only one move — play it
    return top_moves[0]


# ── Main AI class ─────────────────────────────────────────────────────────────

class ChessAI:
    def __init__(self, play_as: str = "w"):
        """
        play_as: 'w' for white, 'b' for black
        """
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
                "Minimum Thinking Time": 100,
            }
        )
        print(f"[ChessAI] Stockfish loaded ✓  (depth={STOCKFISH_DEPTH})")

    # ── Core move generation ──────────────────────────────────────────────────

    def get_move(self, fen: str) -> str | None:
        """
        Given a FEN string, return a humanized move in UCI format (e.g. 'e2e4').
        Returns None if no legal moves found.
        """
        if not self.sf.is_fen_valid(fen):
            print(f"[ChessAI] Invalid FEN: {fen}")
            return None

        self.sf.set_fen_position(fen)
        top_moves = self.sf.get_top_moves(TOP_MOVES)

        if not top_moves:
            print("[ChessAI] No legal moves found — game over?")
            return None

        # Estimate how complex the position is
        complexity = estimate_complexity(top_moves)

        # Decide if this move will be an inaccuracy
        is_inaccuracy = random.random() < INACCURACY_CHANCE

        # Pick the move
        chosen = pick_move(top_moves, is_inaccuracy)
        move   = chosen["Move"]

        # Calculate thinking time
        think_time = human_think(complexity)

        # ── Display info ──────────────────────────────────────────────────────
        print(f"\n{'─'*50}")
        print(f"  Position complexity : {complexity:.2f}")
        print(f"  Thinking for        : {think_time}s")
        print(f"  Inaccuracy mode     : {'YES ⚠' if is_inaccuracy else 'no'}")
        print(f"  Top candidates      :")
        for i, m in enumerate(top_moves):
            marker = " ◄ PLAYING" if m["Move"] == move else ""
            cp   = m.get("Centipawn", "—")
            mate = m.get("Mate")
            score_str = f"M{mate}" if mate else f"{cp} cp"
            print(f"    #{i+1}  {m['Move']}  ({score_str}){marker}")
        print(f"{'─'*50}")

        # Fake thinking delay
        self._thinking_animation(think_time)

        return move

    def _thinking_animation(self, seconds: float):
        """Show a simple dots animation while 'thinking'."""
        print(f"  Thinking", end="", flush=True)
        elapsed = 0.0
        interval = 0.5
        while elapsed < seconds:
            time.sleep(interval)
            print(".", end="", flush=True)
            elapsed += interval
        print(f"  done! ({seconds}s)")

    # ── Full read-and-suggest loop ─────────────────────────────────────────────

    def read_and_suggest(self) -> str | None:
        """
        Takes a screenshot, reads the board, returns the suggested move.
        """
        print("\n[ChessAI] Taking screenshot and reading board...")
        screenshot = self.reader.take_screenshot()
        board      = self.reader.read_board(screenshot)

        if not board:
            print("[ChessAI] Board appears empty — is the window visible?")
            return None

        self.reader.print_board(board)
        fen = self.reader.board_to_fen(board, active=self.play_as)
        print(f"  FEN: {fen}")

        move = self.get_move(fen)

        if move:
            # Convert UCI to readable format
            from_sq = move[:2]
            to_sq   = move[2:4]
            promo   = f" (promote to {move[4].upper()})" if len(move) == 5 else ""
            print(f"\n  ✅  PLAY:  {from_sq.upper()} → {to_sq.upper()}{promo}\n")

        return move

    def run_loop(self):
        """
        Keeps asking for moves until you quit.
        Press Enter after you've made your move to trigger the next read.
        """
        print("\n[ChessAI] Loop mode started.")
        print("  After making your move on the board, press Enter to get the next suggestion.")
        print("  Type 'q' and Enter to quit.\n")

        move_number = 1
        while True:
            user = input(f"  [Move {move_number}] Press Enter to read board (or 'q' to quit): ").strip()
            if user.lower() == 'q':
                print("[ChessAI] Goodbye!")
                break

            move = self.read_and_suggest()
            if move:
                move_number += 1


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # Ask which color you're playing
    color = input("Are you playing white or black? (w/b): ").strip().lower()
    if color not in ('w', 'b'):
        color = 'w'
        print("Defaulting to white.")

    ai = ChessAI(play_as=color)

    if len(sys.argv) > 1 and sys.argv[1] == "loop":
        ai.run_loop()
    else:
        print("\n[ChessAI] Single move mode — reading board in 3 seconds.")
        print("Switch to your game window now!\n")
        time.sleep(3)
        ai.read_and_suggest()
