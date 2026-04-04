# Controller Navigation Design

**Date:** 2026-04-04  
**Branch:** `feature/maze-mode` (worktree `.worktrees/feature-maze-mode/`)  
**Goal:** Full gamepad navigation across all game modes and UI panels — no mouse/touch required.

---

## Background

The game runs on Steam Deck in arcade-cabinet mode (controller-only, 1920×1080). Core grid navigation already works via D-pad + face buttons. The gaps are:

- Maze mode action buttons (Retreat, Restart, Shuffle, Quit) — no keyboard mapping
- Maze win dialog and solution view — no keyboard handling at all
- Sidebar — opens via F1 but contents are unreachable
- Playstyle dialog (game mode selection) — opens via F5 but radio options unreachable
- Scores pagelet toggle — not mapped

---

## Existing Controller Mapping (unchanged)

| Button | F-key | Action |
|--------|-------|--------|
| D-pad | Arrow keys | Move grid cursor |
| A | F6 | Select tile / confirm |
| B | Escape | Backtrack / cancel / close dialog |
| X | F7 | Clear selection |
| Y | F8 | Submit word (Classic) — **repurposed for maze button mode** |
| LB | F3 | Open/close Settings dialog |
| RB | F2 | Hint |
| Start | F4 | New Game / End Game |
| Back | F5 | Open/close Playstyle dialog |

---

## Section 1: Maze Gameplay — Button Mode (F8/Y)

### Trigger
F8/Y toggles button mode on/off while `maze_pagelet.visible`. B/Escape while in button mode also exits it. F8 is unused in maze mode (Y=submit is irrelevant; maze uses A for select/submit).

### Focusable buttons (in order, wrapping)
1. Undo
2. Submit
3. Retreat +1
4. Restart ↺
5. Shuffle ⇌
6. Quit ✗

### Controls in button mode
- D-pad left/right: cycle focus (wrapping)
- A: activate focused button's action, exit button mode
- B or F8: exit button mode without activating, restore tile cursor

### Visual feedback (dual)
1. Focused button gets `bgcolor = ft.Colors.PRIMARY` (unfocused buttons reset to default)
2. `maze_input_display.value` shows e.g. `► RETREAT +1 ◄` while in button mode

### State
`maze_state["btn_mode"] = False` and `maze_state["btn_focus"] = 0` added to the existing `maze_state` dict.

### Implementation requirement
Extract the 6 buttons into named variables (`maze_undo_btn`, `maze_submit_btn`, `maze_retreat_btn`, `maze_restart_btn`, `maze_shuffle_btn`, `maze_quit_btn`) so their `bgcolor` can be updated dynamically. Currently created inline.

---

## Section 2: Maze Win Dialog & Solution View

### Win dialog (`Show Solution / Restart / New Map / Quit`)

State: `maze_state["dialog_focus"] = 1` set when dialog opens (1 = Restart — most likely desired after winning).

Controls while dialog open (intercepted in `handle_maze_keyboard`):
- D-pad left/right: cycle focus through 4 buttons (wrapping)
- A: activate focused button
- B: activate Quit (close dialog, return to game UI)

Visual: focused button gets `bgcolor = ft.Colors.PRIMARY_CONTAINER`. Requires storing dialog button refs in `maze_state["dialog_buttons"]` when `show_maze_win` creates them.

### Solution view (`← Prev / Next → / Done`)

D-pad is free during solution view (no grid navigation). Controls added to the `solution_viewing` branch of `handle_maze_keyboard`:
- D-pad left: Prev (wraps at start — stays on step 0)
- D-pad right: Next (wraps at end — stays on last step)
- A or B: Done (exits solution view)

No focus ring needed — D-pad direction maps directly to action.

---

## Section 3: Classic / Blitz / Rush — New Global Mappings

Two unreachable buttons added to `on_controller_key` as global shortcuts (work regardless of game state, same pattern as existing F3/F4/F5):

| Action | F-key | Steam Input button |
|--------|-------|--------------------|
| Toggle sidebar | F1 | LT (left trigger) |
| Toggle scores pagelet | F9 | RT (right trigger) |

When sidebar is toggled open via F1, sidebar navigation activates automatically (Section 4). When toggled closed, it deactivates.

F1 and F9 are currently unused throughout the entire keyboard handler.

---

## Section 4: Sidebar Navigation

### Activation
Sidebar navigation activates whenever `sidebar.visible = True` (whether opened by F1 or the ≡ button). D-pad is re-routed from grid navigation to sidebar navigation while `sidebar.visible`.

### State
```python
sidebar_nav = {"focus": 0}
```
Navigation is active whenever `sidebar.visible` is True — no separate active flag needed.

### Focusable items (17, in visual order top-to-bottom)

| # | Container | Type | D-pad left/right |
|---|-----------|------|------------------|
| 1 | `switch_container` | toggle | ignored |
| 2 | `deadletter_container` | toggle | ignored |
| 3 | `star_size_container` | slider | decrease / increase |
| 4 | `searchlight_container` | slider | decrease / increase |
| 5 | `more_settings_container` | button | ignored |
| 6 | `play_style_container` | button | ignored |
| 7 | `share_container` | button | ignored |
| 8 | `load_container` | button | ignored |
| 9 | `anim_switch_container` | toggle | ignored |
| 10 | `dicenums_switch_container` | toggle | ignored |
| 11 | `altpath_switch_container` | toggle | ignored |
| 12 | `score_bubble_switch_container` | toggle | ignored |
| 13 | `credits_container` | button | ignored |
| 14 | `focus_switch_container` | toggle | ignored |
| 15 | `game_modes_container` | toggle | ignored |
| 16 | `sidebar_backup_btn` (extracted from `back_up_restore_container`) | button | ignored |
| 17 | `sidebar_restore_btn` (extracted from `back_up_restore_container`) | button | ignored |

### Controls while sidebar active
- D-pad up/down: move focus (wrapping), scroll sidebar column to item via `sidebar.content.scroll_to(key=...)`
- D-pad left/right: adjust slider value (items 3–4); ignored on all others
- A: toggle switch / trigger button `on_click`
- B or F1: close sidebar (`toggle_sidebar()`), return D-pad to grid

### Visual feedback
Each focusable container gets a unique `key` string assigned (e.g. `"sb_0"`, `"sb_1"`, ...). Focused item gets `border = ft.Border.all(2, ft.Colors.PRIMARY)`. All others have border cleared on each focus change.

### Switch activation
Set `switch.value = not switch.value`, then call `switch.on_change(switch)`. The `make_visual_setting_handler` factory handlers read `e.control.value` where `e.control` is the switch — passing the switch itself as `e` satisfies this since `switch.control` doesn't exist (they access `e.control`, and the switch IS the control). Concretely: create a minimal shim `class _E: pass; ev = _E(); ev.control = switch`, then call `switch.on_change(ev)`. For the theme switch and dead letters which have custom handlers, the same pattern applies.

### Slider adjustment
Each step of D-pad left/right changes slider value by 1. Call the slider's `on_change` handler with the slider as the event source (same shim pattern as switches). Clamp to slider's `min`/`max`.

### Scrolling risk note
`ft.Column.scroll_to(key=...)` may not work reliably in Flet 0.27.6. If it doesn't, fall back to omitting auto-scroll (items at top/bottom of sidebar may be off-screen but still reachable by continuing D-pad navigation). This is acceptable for a first iteration.

---

## Section 5: Playstyle Dialog Navigation

### Activation
When `playstyle_dialog.open` is True, `on_controller_key` intercepts D-pad and A before any other logic (same guard pattern as `maze_pagelet.visible`).

### State
```python
dialog_nav = {"focus": 0}  # 0=Classic, 1=Blitz, 2=Rush, 3=Maze
```
Reset to 0 each time the dialog opens.

### Controls
- D-pad up/down: cycle `dialog_nav["focus"]` (0–3, wrapping). Update `game_mode_text` and `game_mode_detail` to preview the hovered mode's description. Do **not** change `game_mode_select.value` — avoids triggering `radiogroup_changed` prematurely.
- A: set `game_mode_select.value` to the focused mode's string, then call the action directly — bypassing `on_change` entirely:
  - Classic/Blitz/Rush: call `close_playstyle_dialog()`, then replicate the mode-switch logic from `radiogroup_changed` (update `game.settings.playstyle`, call `game_mode_changed(None)`)
  - Maze: call `close_playstyle_dialog()`, then `open_maze_pagelet()`
- B/Escape: close dialog without selecting (existing behaviour, unchanged).

### Visual feedback
Wrap each `ft.Radio` in a named `ft.Container` (`radio_container_classic`, `radio_container_blitz`, `radio_container_rush`, `radio_container_maze`). Focused container gets `bgcolor = ft.Colors.PRIMARY_CONTAINER`. Requires refactoring `game_mode_select`'s inline column into named container vars.

The native radio dot still shows the *currently active* mode; the bgcolor highlight shows the *currently previewed* mode. These can differ while the user is navigating.

---

## Files Changed

| File | Change |
|------|--------|
| `src/main.py` | All changes — maze button mode, win dialog nav, solution view nav, F1/F9 globals, sidebar nav routing, playstyle dialog nav |

No changes to any other source file.

---

## Key Constraints

- No new dependencies
- All new state lives in existing dicts (`maze_state`, new `sidebar_nav`, new `dialog_nav`) or as local module-level vars
- `scroll_to` is treated as best-effort (degrade gracefully if unsupported)
- The existing F-key mapping table in `on_controller_key`'s docstring must be updated
- Steam Input re-mapping required for new bindings: LT → F1, RT → F9. No re-mapping needed for F8/Y — it already maps to Y in the existing Steam Input profile.

**Note on F8/Y:** F8 = Submit in Classic mode; F8 = button-mode toggle in Maze mode. No conflict — `handle_maze_keyboard` intercepts all keys when `maze_pagelet.visible`, so Classic's F8 binding is completely unaffected.
