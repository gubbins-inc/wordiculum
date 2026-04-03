# Maze Mode — Design & Architecture Document

## Concept

A new game mode layered on top of the existing Wordiculum infrastructure. Instead of finding all words in a grid, the player navigates a maze by spelling words. Movement is the objective. Scoring is based on efficiency.

---

## Grid

- **12 columns × 6 rows = 72 tiles**
- Full 1920px width, no right panel, no stats panel
- Tiles approximately 150px wide × 130px tall (larger than Classic mode)
- Adjacency rules identical to existing (8-directional)

---

## Core Mechanics

### Movement
- Player starts on a **start tile** (highlighted)
- Player must reach the **exit tile** (highlighted differently)
- To move: trace a path starting on your current tile, tap submit
- You land on the **last tile** of the path
- The word must:
  - Begin with the letter on your current tile
  - Follow valid adjacency (each tile adjacent to the previous)
  - Be a valid word in the dictionary (strict trie lookup — no auto-plural, no alternate path resolution, no any of the Boggle permissiveness)
- Win condition: land exactly on the exit tile

### Turns
- Every submission = one turn (valid or not)
- Invalid word: turn wasted, player does not move
- Valid word: player moves to last tile of path
- No turn limit — play forever if needed

### Start & Exit Placement
- Both always on edge tiles (perimeter of 12×6 grid)
- Placed randomly
- If BFS from start cannot reach exit via valid word paths → reposition start/exit until solvable
- Do NOT regenerate the whole grid — just reposition the markers

---

## Pre-Game Analysis (BFS)

Before handing the grid to the player, the code must:

1. **Build a move graph**: for every tile, find all valid words that start with that tile's letter and trace a valid adjacency path. Record `(word, start_tile, end_tile, path)`.
2. **BFS from start tile**: traverse the move graph. If exit tile is reachable → grid is valid.
3. **Optimal turn count**: BFS depth to reach exit = minimum possible turns. Store this.
4. If exit unreachable → reposition start/exit and retry BFS (do not regenerate grid).

The optimal turn count is the baseline for medal calculation.

---

## Scoring / Medals

All medals are relative to the code-calculated optimal turn count.

| Result | Turns over optimal |
|--------|--------------------|
| Perfect | 0 (exact optimal) |
| Gold | +1 to +3 |
| Silver | +4 to +5 |
| Bronze | +6 to +10 |
| Well done | +11 to +19 |
| At least you finished | +20 to +29 |
| Wow, did you get dizzy? | +30 or more |

Optimal turn count is displayed to the player during play (acts as "par").

---

## UI

### What's present
- Header: mode name + quit button
- Full-width 12×6 grid (dominates screen)
- Current tile: visually highlighted (player position)
- Exit tile: visually highlighted (different colour from current)
- Turn counter: turns taken vs. par (e.g. "Turns: 7 / Par: 4")
- Word input row: tapped path displayed as letters, submit/cancel buttons
- Snackbar: handles all feedback messages

### What's absent
- No right panel
- No stats/info panel
- No found words list
- No word history
- No hints
- No score bubbles
- No progress bar
- No dice numbers (can be suppressed via tile render branch)

### Invalid word feedback
Snackbar message only. Turn counter increments. No movement.

### Win screen
Show: turns taken, optimal turns, medal awarded. Options: Play Again (new grid), or quit.

---

## Replay / Progression

- Procedurally generated grids (no curated levels)
- Play Again generates a fresh 12×6 grid with new start/exit
- No persistent leaderboard planned at this stage

---

## Architecture

### New file: `maze_logic.py`
- `MazeGame` class
  - Grid generation (12×6, reuse letter distribution logic)
  - Player position state (`current_tile`, `exit_tile`, `start_tile`)
  - Turn counter (`turns_taken`, `optimal_turns`)
  - `build_move_graph(grid, trie)` — for each tile, all valid word-moves and their landing tiles
  - `bfs_solve(move_graph, start, exit)` — reachability + optimal depth
  - `validate_move(path, grid, trie)` — strict: valid word + valid adjacency, nothing else
  - `is_win(current_tile)` — checks if player is on exit tile

### Changes to existing files

**`ui_helpers.py`** (minimal):
- Add `grid_height` parameter to `get_adjacent_positions()` to support non-square grids

**`config.py`** (additive only):
```python
MAZE_GRID_WIDTH = 12
MAZE_GRID_HEIGHT = 6
MAZE_MEDAL_GOLD = 3      # turns over optimal
MAZE_MEDAL_SILVER = 5
MAZE_MEDAL_BRONZE = 10
MAZE_MEDAL_DONE = 19
MAZE_MEDAL_FINISHED = 29
```

**`main.py`** (parallel, not replacement):
- New maze UI layout function (full-width, no panels)
- New maze grid renderer (`update_maze_grid()`)
- New maze tile creator (`create_maze_tile()`) — player marker, exit marker, path highlight
- New maze word submit handler (`check_maze_move()`)
- New maze new-game function (`new_maze_game()`)
- `playstyle == 3` branch in mode switching and new_game()

### What is NOT touched
- `WordiculumGame` — untouched
- `check_word()` — untouched
- `update_grid()` / `create_letter_tile()` — untouched
- `on_resize()` / `set_container_widths()` — untouched
- All existing game logic, scoring, found-words tracking — untouched

The existing game is fully insulated. Maze mode runs on a parallel track.

---

## Open Questions (resolved)

| Question | Answer |
|----------|--------|
| Win condition | Word must END on exit tile |
| Start/exit position | Random edge tiles |
| If grid unsolvable | Reposition markers, not regenerate grid |
| Invalid word cost | 1 turn, no movement |
| Turn limit | None |
| Hints | None |
| Word history | None |
| Auto-plural | Disabled |
| Alt path resolution | Disabled |
| Timer | None |

---

## Implementation Order (suggested)

1. `ui_helpers.py` — add `grid_height` param (tiny, safe, needed by everything)
2. `config.py` — add maze constants
3. `maze_logic.py` — `MazeGame`, `build_move_graph()`, `bfs_solve()`, `validate_move()`
4. `main.py` — maze tile renderer + maze grid renderer
5. `main.py` — `new_maze_game()` + mode switching branch
6. `main.py` — `check_maze_move()` + win screen
7. Manual test on desktop, then Deck
