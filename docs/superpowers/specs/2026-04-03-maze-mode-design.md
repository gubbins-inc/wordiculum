# Maze Mode — Implementation Design

**Date:** 2026-04-03  
**Status:** Approved (revised after Codex review)  
**Approach:** Pure parallel track (Option A) — zero changes to existing game logic or layout code

---

## Overview

Maze mode is a new game mode layered on top of the existing Wordiculum infrastructure. The player navigates a 12×6 letter grid by spelling valid words. Each word traces a path; the player lands on the last tile of that path. The goal is to reach the exit tile in as few turns as possible.

---

## Architecture

### New file: `src/maze_logic.py`

Contains the `MazeGame` class. No Flet imports. Pure game logic.

```
MazeGame
  __init__(trie, full_dict)       receives game._trie + game.full_dict — no double-load
  grid: list[list[str]]           12 columns × 6 rows
  current_tile: (row, col)
  exit_tile: (row, col)
  start_tile: (row, col)
  turns_taken: int
  optimal_turns: int | None       None until background BFS completes

  generate_grid()                 cycles 16 Boggle dice 4.5× for 72 letters
  place_start_exit()              random edge tiles
  get_moves_from(tile)            lazy: DFS from one tile, cached; returns deduplicated moves
  bfs_reachable(start, exit)      fast early-exit BFS — stops when exit found, returns True/False
  bfs_optimal(start, exit)        full BFS — returns minimum turn count (runs in background)
  validate_move(path)             adjacency + trie prefix pruning + full_dict terminal check
  is_win()                        current_tile == exit_tile
  get_medal(turns_over_par)       returns medal label string
```

### Existing files — changes

| File | Change | Risk |
|------|--------|------|
| `ui_helpers.py` | `get_adjacent_positions(x, y, grid_size=4)` → add `grid_height=None`; if `None` falls back to `grid_size` | Zero — fully backward-compatible |
| `config.py` | Add 7 `MAZE_*` constants; add `4: "Maze"` to `MODE_NAMES` | Zero — additive only |
| `main.py` | New maze functions + pagelet; one `elif "Maze"` branch in `radiogroup_changed`; one `if maze_pagelet.visible` guard at top of `on_keyboard` | Minimal — no existing function bodies modified |

### New functions in `main.py` (additive only)

- `create_maze_tile()` — renders a single maze tile (player, exit, path-selected, plain, cursor states)
- `update_maze_grid()` — renders 12×6 grid into `maze_grid_view`
- `new_maze_game()` — async; generates grid, runs reachability BFS, starts game, fires background par calculation
- `check_maze_move()` — validates path, moves player, increments turn counter, checks win
- `show_maze_win()` — displays medal + turns/par + Play Again / Quit
- `handle_maze_keyboard()` — all controller/keyboard logic for maze mode
- `open_maze_pagelet()` / `close_maze_pagelet()` — show/hide the pagelet

---

## `maze_pagelet` UI Layout

Full-screen `ft.Container` added to `page.overlay`, same pattern as `scores_pagelet`.

```
ft.Container (full page size)
  ft.Column
    ├── Header Row
    │     ├── "Maze Mode" title (left)
    │     └── [Quit] button (right)
    ├── Turn counter: "Turns: 3  |  Best: 5"  (centered, prominent)
    │   (shows "Best: —" until background BFS completes)
    ├── maze_grid_view  (12×6, full width)
    └── Input row
          ├── Current path displayed as letters
          ├── [Cancel/Undo] button
          └── [Submit] button
```

No right panel, no stats box, no found-words list, no progress bar, no score bubbles.

**Tile sizing:** `tile_width = true_page_width / 12`. Height derived proportionally (tiles are wider than tall). Calculated at render time.

---

## Tile Visual States

| State | Visual |
|-------|--------|
| Plain | Circular tile, letter shown, no dice number |
| `current_tile` (player position) | Blue highlight |
| `exit_tile` | Green highlight |
| In current path (selected) | Same selected highlight as classic |
| Controller cursor | Same cursor ring as classic |

---

## Game Entry Point

Maze is a 4th Radio option in the existing playstyle dialog (`"Maze"`). `radiogroup_changed` gets one new `elif` branch:

```python
elif e.control.value == "Maze":
    open_maze_pagelet()
```

This does **not** call `new_game()` and does **not** modify `game.settings.playstyle`. The classic `game` object is not touched. `settings["high_score"]` (3 elements, 0-indexed) is never accessed from maze mode — maze has no persistent high score.

---

## Data Flow — New Maze Game

Two-phase startup: the game becomes playable as soon as a valid path exists. Par is calculated in the background.

```
Player selects "Maze" in playstyle dialog
  → open_maze_pagelet() → new_maze_game()

new_maze_game() [async]:

  PHASE 1 — get to playable state (blocks briefly):
  1. maze_game = MazeGame(game._trie, game.full_dict)
  2. maze_game.generate_grid()                      ← asyncio.to_thread
  3. maze_game.place_start_exit()                   ← random edge tiles
  4. bfs_reachable(start, exit)                     ← asyncio.to_thread, early-exit BFS
     - If unreachable: reposition start/exit, retry (max 20 attempts)
     - If still failing: regenerate grid entirely, restart Phase 1
  5. Auto-select current_tile as position [0] of maze_selected_positions
  6. ✅ Show grid — turn counter: "Turns: 0  |  Best: —"
     Player can interact immediately

  PHASE 2 — background (non-blocking):
  7. asyncio.create_task(calculate_par())
     - bfs_optimal() runs lazily using get_moves_from() cache
     - When done: update turn counter to "Best: N", page.update()
     - Player is still studying the grid — par appears within ~1-2 seconds
```

---

## Data Flow — Per-Move Loop

```
Player taps / controller-selects tiles
  → path builds in maze_selected_positions (separate from game.gridstates.selected_positions)
  → current_tile always locked as position [0]

Player submits → check_maze_move():
  path = maze_selected_positions

  INVALID word:
    turns_taken += 1
    snackbar("Not a valid word — turn wasted")
    clear path back to current_tile only
    update turn display

  VALID word:
    turns_taken += 1
    current_tile = path[-1]
    clear path, auto-select new current_tile
    update_maze_grid()
    update turn display
    if is_win(): show_maze_win()
```

---

## Win Screen

```
show_maze_win():
  turns_over = turns_taken - optimal_turns   (if par not yet known: show without medal, or wait)
  medal = get_medal(turns_over)
  Show result:
    - Medal label
    - "Turns: X  |  Best: Y"
    - [Play Again] → new_maze_game()
    - [Quit]       → close_maze_pagelet()
```

Edge case: if the player wins before `bfs_optimal()` completes (extremely unlikely given they must study the grid), the win screen waits for the background task before displaying the medal.

Closing the pagelet returns the player to the classic game UI in exactly the state they left it.

---

## Controller / Gamepad Support

`on_keyboard` gets a single guard at the very top:

```python
def on_keyboard(e):
    if maze_pagelet.visible:
        handle_maze_keyboard(e)
        return
    # ... all existing logic unchanged below
```

`handle_maze_keyboard()` behaviour:

| Input | Action |
|-------|--------|
| Arrow keys | Move cursor to adjacent tile in that direction from path tip; no-op if no neighbor or tile already in path |
| Enter | Append tile under cursor to path; second Enter on same tile = submit |
| Delete / Backspace | Remove last tile from path (cannot go back past `current_tile`) |
| Escape | Cancel path, cursor snaps back to `current_tile` |

The cursor is always anchored to the **tip of the current path**, not free-roaming. The player physically traces a route directionally — natural fit for the maze concept.

---

## `MazeGame` Internals

### Letter generation

```python
random.shuffle(dice)
for i in range(72):
    die_faces, _ = dice[i % 16]
    letter = random.choice(die_faces).lower().replace("q", "*")
```

### `get_moves_from(tile)` — lazy cached move generation

DFS from a single tile, using **trie prefix pruning** throughout (same mechanic as `find_words_util` in `game_logic.py`): at each step, only continue if the current letter prefix exists in the trie. When a trie end-of-word is reached, record the move. DFS is capped at `MAZE_MAX_WORD_LENGTH` tiles deep.

Results are **deduplicated by `(start_tile, end_tile, word)`** — one representative path stored per unique `(start, end, word)` triple. Multiple adjacency paths that spell the same word and land on the same tile are collapsed to one entry. This keeps the move graph manageable.

Results are **cached** on first call. Subsequent calls for the same tile return the cached result instantly.

```python
_move_cache: dict[tuple, list] = {}   # (row, col) → [(word, end_tile, path), ...]

def get_moves_from(self, tile):
    if tile not in self._move_cache:
        self._move_cache[tile] = self._dfs_moves(tile)
    return self._move_cache[tile]
```

### `bfs_reachable(start, exit)` — Phase 1

Standard BFS over tile states. Calls `get_moves_from()` for each expanded tile. **Stops immediately** when `exit` is reached — does not compute depth or explore the full graph. Returns `True` / `False`.

### `bfs_optimal(start, exit)` — Phase 2 (background)

Full BFS over tile states using the same `get_moves_from()` cache (tiles already visited during reachability check are free). Returns the minimum number of moves to reach `exit`. This is the par value.

### `validate_move(path)`

Three checks, strict:
1. `path[0] == current_tile`
2. Each consecutive tile pair is adjacent (`get_adjacent_positions` with `grid_height=6`)
3. Trie prefix check at each step; word spelled by complete path is in `full_dict`

No plural auto-find, no alternate path resolution. QU handled by existing `*` replacement.

### Medal table

| Turns over par | Medal |
|----------------|-------|
| 0 | Perfect |
| 1–3 | Gold |
| 4–5 | Silver |
| 6–10 | Bronze |
| 11–19 | Well done |
| 20–29 | At least you finished |
| 30+ | Wow, did you get dizzy? |

---

## `config.py` additions

```python
MAZE_GRID_WIDTH     = 12
MAZE_GRID_HEIGHT    = 6
MAZE_MAX_WORD_LENGTH = 8   # hard cap on DFS depth during move generation
MAZE_MEDAL_GOLD     = 3
MAZE_MEDAL_SILVER   = 5
MAZE_MEDAL_BRONZE   = 10
MAZE_MEDAL_DONE     = 19
MAZE_MEDAL_FINISHED = 29
```

`MODE_NAMES` updated: `{1: "Classic", 2: "Blitz", 3: "Rush", 4: "Maze"}`

---

## State Isolation

`maze_selected_positions` is a local list scoped to the maze pagelet — never touches `game.gridstates.selected_positions`. The classic `WordiculumGame` object (`game`) is read-only from maze mode (only `game._trie` and `game.full_dict` are accessed, at `MazeGame` construction time). Quitting maze mode leaves the classic game in exactly the state it was before maze was opened.

The background `calculate_par()` task is cancelled in `close_maze_pagelet()` if still running, to avoid a stale update after the pagelet is closed.
