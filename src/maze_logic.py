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
        self.solution_path: list = []   # list of (word, [tile, ...]) for the optimal route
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
        Choose start and exit tiles from two different edges of the grid.
        Guarantees start and exit are never on the same or adjacent edge,
        so they're always well separated.
        Sets self.start_tile, self.exit_tile, and self.current_tile.
        Does NOT verify reachability - call bfs_reachable() afterwards.
        """
        edges = {
            "top":    [(0, c) for c in range(MAZE_GRID_WIDTH)],
            "bottom": [(MAZE_GRID_HEIGHT - 1, c) for c in range(MAZE_GRID_WIDTH)],
            "left":   [(r, 0) for r in range(MAZE_GRID_HEIGHT)],
            "right":  [(r, MAZE_GRID_WIDTH - 1) for r in range(MAZE_GRID_HEIGHT)],
        }
        edge_names = list(edges.keys())
        random.shuffle(edge_names)
        start_edge, exit_edge = edge_names[0], edge_names[1]
        self.start_tile = random.choice(edges[start_edge])
        self.exit_tile = random.choice(edges[exit_edge])
        self.current_tile = self.start_tile

    def get_moves_from(self, tile: tuple) -> list[tuple]:
        """
        Return all valid word-moves starting from `tile`.
        Each move is (word, end_tile, path) where:
          - word: the string spelled by the path
          - end_tile: (row, col) of the last tile in the path
          - path: list of (row, col) tuples

        Results are deduplicated by (start_tile, end_tile, word):
        multiple adjacency routes spelling the same word to the same end tile
        are collapsed to one entry.

        Results are cached - subsequent calls for the same tile are free.
        """
        if tile in self._move_cache:
            return self._move_cache[tile]

        row, col = tile
        letter = self.grid[row][col]

        # Fast-fail: if first letter not in trie, no words can start here
        if letter not in self.trie.root.children:
            self._move_cache[tile] = []
            return []

        seen: dict[tuple, tuple] = {}  # (start, end, word) -> (word, end_tile, path)
        visited = [[False] * MAZE_GRID_WIDTH for _ in range(MAZE_GRID_HEIGHT)]
        visited[row][col] = True

        self._dfs_moves(
            row, col,
            tile,
            self.trie.root.children[letter],
            [tile],
            visited,
            seen,
        )

        moves = list(seen.values())
        self._move_cache[tile] = moves
        return moves

    def _dfs_moves(self, row: int, col: int, start_tile: tuple,
                   trie_node, path: list, visited: list, seen: dict):
        """
        Recursive DFS for move generation.
        - trie_node: current node in the trie (already advanced past current letter)
        - path: list of (row, col) visited so far (includes start tile)
        - seen: dedup dict keyed on (start_tile, end_tile, word)
        """
        # Record a valid move if current path spells a complete word (length >= 2)
        if trie_node.end_of_word and len(path) >= 2:
            word = "".join(self.grid[r][c] for r, c in path)
            end_tile = path[-1]
            key = (start_tile, end_tile, word)
            if key not in seen:
                seen[key] = (word, end_tile, list(path))

        # Hard cap: don't explore beyond MAZE_MAX_WORD_LENGTH tiles
        if len(path) >= MAZE_MAX_WORD_LENGTH:
            return

        # Explore adjacent tiles
        for (nr, nc), _ in get_adjacent_positions(
            row, col,
            grid_size=MAZE_GRID_WIDTH,
            grid_height=MAZE_GRID_HEIGHT,
        ):
            if visited[nr][nc]:
                continue
            next_letter = self.grid[nr][nc]
            if next_letter not in trie_node.children:
                continue  # trie prefix pruning
            visited[nr][nc] = True
            path.append((nr, nc))
            self._dfs_moves(nr, nc, start_tile, trie_node.children[next_letter],
                            path, visited, seen)
            path.pop()
            visited[nr][nc] = False

    def bfs_reachable(self, start: tuple, exit_tile: tuple) -> bool:
        """
        Fast early-exit BFS. Returns True the moment exit_tile is reachable
        from start via any sequence of valid word-moves. Does not compute depth.
        Builds the move cache for all tiles it visits (reused by bfs_optimal).
        """
        visited = {start}
        queue = deque([start])
        while queue:
            tile = queue.popleft()
            for _word, end_tile, _path in self.get_moves_from(tile):
                if end_tile == exit_tile:
                    return True
                if end_tile not in visited:
                    visited.add(end_tile)
                    queue.append(end_tile)
        return False

    def bfs_optimal(self, start: tuple, exit_tile: tuple) -> int | None:
        """
        Full BFS over tile states. Returns the minimum number of word-moves
        needed to reach exit_tile from start, and stores the optimal route in
        self.solution_path as a list of (word, tile_list) tuples.

        Reuses the _move_cache built during bfs_reachable.
        """
        # came_from[tile] = (prev_tile, word, tile_path) or None for start
        came_from = {start: None}
        queue = deque([(start, 0)])
        while queue:
            tile, depth = queue.popleft()
            for word, end_tile, tile_path in self.get_moves_from(tile):
                if end_tile not in came_from:
                    came_from[end_tile] = (tile, word, tile_path)
                    if end_tile == exit_tile:
                        # Reconstruct and store solution path
                        path = []
                        t = end_tile
                        while came_from[t] is not None:
                            prev_t, w, tp = came_from[t]
                            path.append((w, tp))
                            t = prev_t
                        path.reverse()
                        self.solution_path = path
                        self.optimal_turns = depth + 1
                        return depth + 1
                    queue.append((end_tile, depth + 1))
        self.solution_path = []
        return None

    def validate_move(self, path: list) -> tuple[bool, str]:
        """
        Validate a player-submitted path.

        Checks (in order):
          1. path[0] == current_tile
          2. path length >= 2
          3. Each consecutive tile pair is adjacent
          4. The spelled word exists in full_dict

        Returns (True, word) on success, (False, "") on failure.
        Does NOT increment turns_taken.
        """
        if not path or path[0] != self.current_tile:
            return False, ""
        if len(path) < 2:
            return False, ""

        # Adjacency check
        for i in range(len(path) - 1):
            r1, c1 = path[i]
            r2, c2 = path[i + 1]
            neighbors = {
                pos for pos, _ in get_adjacent_positions(
                    r1, c1,
                    grid_size=MAZE_GRID_WIDTH,
                    grid_height=MAZE_GRID_HEIGHT,
                )
            }
            if (r2, c2) not in neighbors:
                return False, ""

        # Dictionary check
        word = "".join(self.grid[r][c] for r, c in path)
        if word not in self.full_dict:
            return False, word

        return True, word

    def is_win(self) -> bool:
        """Return True if the player is currently on the exit tile."""
        return self.current_tile == self.exit_tile

    def get_medal(self, turns_over: int) -> str:
        """
        Return the medal label for a completed game.
        turns_over = turns_taken - optimal_turns  (always >= 0)
        """
        if turns_over == 0:
            return "Perfect"
        elif turns_over <= MAZE_MEDAL_GOLD:
            return "Gold"
        elif turns_over <= MAZE_MEDAL_SILVER:
            return "Silver"
        elif turns_over <= MAZE_MEDAL_BRONZE:
            return "Bronze"
        elif turns_over <= MAZE_MEDAL_DONE:
            return "Well done"
        elif turns_over <= MAZE_MEDAL_FINISHED:
            return "At least you finished"
        else:
            return "Wow, did you get dizzy?"
