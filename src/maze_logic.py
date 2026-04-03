"""
Maze mode game logic.

Zero Flet dependencies. Receives the existing Trie and full_dict from
WordiculumGame at construction time — no double-loading of the word list.
"""
import random
from collections import deque

from config import (
    MAZE_GRID_WIDTH, MAZE_GRID_HEIGHT, MAZE_MAX_WORD_LENGTH,
    MAZE_MEDAL_GOLD, MAZE_MEDAL_SILVER, MAZE_MEDAL_BRONZE,
    MAZE_MEDAL_DONE, MAZE_MEDAL_FINISHED,
)
from ui_helpers import get_adjacent_positions


class MazeGame:
    """
    Manages all state and logic for a single Maze mode game.

    Grid coordinates: (row, col) where row 0 is the top row,
    col 0 is the leftmost column.
    Grid dimensions: MAZE_GRID_HEIGHT rows x MAZE_GRID_WIDTH columns.
    """

    # The 16 standard Boggle dice faces (same as WordiculumGame)
    DICE = [
        "AAEEGN", "ELRTTY", "AOOTTW", "ABBJOO",
        "EHRTVW", "CIMOTU", "DISTTY", "EIOSST",
        "DELRVY", "ACHOPS", "HIMNQU", "EEINSU",
        "EEGHNW", "AFFKPS", "HLNNRZ", "DEILRX",
    ]

    def __init__(self, trie, full_dict):
        """
        Args:
            trie: The Trie instance from WordiculumGame (game._trie)
            full_dict: The set of valid words from WordiculumGame (game.full_dict)
        """
        self.trie = trie
        self.full_dict = full_dict
        self.grid: list[list[str]] = []
        self.current_tile: tuple | None = None
        self.exit_tile: tuple | None = None
        self.start_tile: tuple | None = None
        self.turns_taken: int = 0
        self.optimal_turns: int | None = None
        self._move_cache: dict = {}

    def generate_grid(self):
        """
        Fill self.grid with 72 letters by cycling the 16 Boggle dice 4.5 times.
        Shuffles dice once, then picks a random face from dice[i % 16] for each tile.
        Clears the move cache (new grid invalidates all cached moves).
        """
        dice = self.DICE[:]
        random.shuffle(dice)
        self.grid = []
        for row in range(MAZE_GRID_HEIGHT):
            grid_row = []
            for col in range(MAZE_GRID_WIDTH):
                i = row * MAZE_GRID_WIDTH + col
                die_faces = dice[i % 16]
                letter = random.choice(die_faces).lower().replace("q", "*")
                grid_row.append(letter)
            self.grid.append(grid_row)
        self._move_cache = {}
        self.turns_taken = 0
        self.optimal_turns = None

    def _get_edge_tiles(self) -> list[tuple]:
        """
        Return all perimeter tiles of the MAZE_GRID_HEIGHT x MAZE_GRID_WIDTH grid.
        Top row, bottom row, left column (excl. corners), right column (excl. corners).
        """
        tiles = []
        for col in range(MAZE_GRID_WIDTH):
            tiles.append((0, col))
            tiles.append((MAZE_GRID_HEIGHT - 1, col))
        for row in range(1, MAZE_GRID_HEIGHT - 1):
            tiles.append((row, 0))
            tiles.append((row, MAZE_GRID_WIDTH - 1))
        return tiles

    def place_start_exit(self):
        """
        Choose two distinct random edge tiles for start and exit.
        Sets self.start_tile, self.exit_tile, and self.current_tile.
        Does NOT verify reachability - call bfs_reachable() afterwards.
        """
        edge_tiles = self._get_edge_tiles()
        random.shuffle(edge_tiles)
        self.start_tile = edge_tiles[0]
        self.exit_tile = edge_tiles[1]
        self.current_tile = self.start_tile
