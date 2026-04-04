# Controller Navigation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add full gamepad navigation to all UI panels — maze button mode, win dialog, solution view, sidebar, and playstyle dialog — so the game is 100% playable without mouse or touch.

**Architecture:** All changes are in `src/main.py` in the `feature/maze-mode` worktree. New state dicts (`sidebar_nav`, `dialog_nav`) and entries in `maze_state` track focus. Navigation is gated in two keyboard handlers: `handle_maze_keyboard` (maze-only) and `on_controller_key` (global). Button refs are extracted from inline declarations so their `bgcolor` can be updated dynamically.

**Tech Stack:** Python 3.12, Flet 0.27.6. No new dependencies. No automated tests — all verification is manual (`python src/main.py` from the worktree).

**Spec:** `docs/superpowers/specs/2026-04-04-controller-navigation-design.md`

**Working directory for all steps:** `.worktrees/feature-maze-mode/`

---

## File Map

| File | Action | What changes |
|------|--------|-------------|
| `src/main.py` | Modify | All changes — 9 tasks, ~250 lines added |

---

## Task 1: Extract maze button refs + extend maze_state

**Files:**
- Modify: `src/main.py` — `maze_state` dict (~line 524), `maze_gameplay_row` (~line 1592), `maze_pagelet` header row (~line 1651)

Currently the 6 maze action buttons are created inline. We need named variables so their `bgcolor` can be updated by the button-mode focus ring.

- [ ] **Step 1: Add new keys to `maze_state`**

Find the `maze_state` dict (~line 524). Change it from:

```python
maze_state = {
    "game": None,
    "selected": [],
    "cursor": None,
    "par_task": None,
    "history": [],
    "solution_viewing": False,
    "solution_step": 0,
}
```

to:

```python
maze_state = {
    "game": None,
    "selected": [],
    "cursor": None,
    "par_task": None,
    "history": [],
    "solution_viewing": False,
    "solution_step": 0,
    "btn_mode": False,       # True when button-focus mode is active
    "btn_focus": 0,          # index into MAZE_BTN_ORDER (0-5)
    "dialog_open": False,    # True while win result dialog is visible
    "dialog_focus": 1,       # index into maze_state["dialog_buttons"]
    "dialog_buttons": [],    # ft.TextButton refs set by show_maze_win
}
```

- [ ] **Step 2: Extract `maze_gameplay_row` buttons as named vars**

Find `maze_gameplay_row` (~line 1592). Before it, add:

```python
maze_undo_btn = ft.IconButton(
    icon=ft.Icons.UNDO,
    tooltip="Undo last tile in current path",
    on_click=lambda e: maze_undo(),
)
maze_submit_btn = ft.ElevatedButton(
    "Submit",
    on_click=lambda e: page.run_task(check_maze_move),
)
maze_retreat_btn = ft.ElevatedButton(
    "Retreat +1",
    tooltip="Go back one move (+1 turn penalty)",
    on_click=lambda e: maze_retreat(),
)
```

Then replace the inline button declarations inside `maze_gameplay_row` with the named vars:

```python
maze_gameplay_row = ft.Row(
    controls=[
        maze_undo_btn,
        ft.Container(
            content=maze_input_display,
            expand=True,
            alignment=ft.Alignment(0, 0),
        ),
        maze_submit_btn,
        maze_retreat_btn,
    ],
    alignment=ft.MainAxisAlignment.CENTER,
    vertical_alignment=ft.CrossAxisAlignment.CENTER,
    visible=True,
)
```

- [ ] **Step 3: Extract `maze_pagelet` header buttons as named vars**

Find the `maze_pagelet` definition (~line 1647). Before it, add:

```python
maze_restart_btn = ft.IconButton(
    icon=ft.Icons.REPLAY,
    tooltip="Restart (same grid)",
    on_click=lambda e: restart_maze_game(),
)
maze_shuffle_btn = ft.IconButton(
    icon=ft.Icons.SHUFFLE,
    tooltip="New map",
    on_click=lambda e: page.run_task(new_maze_game),
)
maze_quit_btn = ft.IconButton(
    icon=ft.Icons.CLOSE,
    tooltip="Quit maze",
    on_click=lambda e: close_maze_pagelet(),
)
```

Then replace the inline `ft.IconButton` declarations in the header `ft.Row` inside `maze_pagelet` with the named vars:

```python
ft.Row(
    controls=[
        maze_restart_btn,
        maze_shuffle_btn,
        maze_quit_btn,
    ],
    spacing=0,
),
```

- [ ] **Step 4: Verify — run app, confirm maze mode still works**

```
cd .worktrees/feature-maze-mode
python src/main.py
```

Open Play Style → Maze. Start a maze game. Confirm the Submit, Retreat +1, Restart, Shuffle, and Quit buttons still work by clicking them. No behaviour change expected.

- [ ] **Step 5: Commit**

```bash
git add src/main.py
git commit -m "refactor: extract maze button refs for focus-ring support"
```

---

## Task 2: Maze button-mode helper functions

**Files:**
- Modify: `src/main.py` — insert after `_maze_update_input_display` (~line 5072)

Define the three helpers that the keyboard handler will call. Insert after `_maze_update_input_display`:

- [ ] **Step 1: Add `_MAZE_BTN_LABELS` constant and helpers**

```python
_MAZE_BTN_LABELS = ["UNDO", "SUBMIT", "RETREAT +1", "RESTART", "SHUFFLE", "QUIT"]

def _maze_btn_refs():
    return [
        maze_undo_btn, maze_submit_btn, maze_retreat_btn,
        maze_restart_btn, maze_shuffle_btn, maze_quit_btn,
    ]

def _maze_btn_update_focus():
    """Highlight the focused button and update the input display label."""
    idx = maze_state["btn_focus"]
    for i, btn in enumerate(_maze_btn_refs()):
        btn.bgcolor = ft.Colors.PRIMARY if i == idx else None
        btn.update()
    maze_input_display.value = f"\u25ba {_MAZE_BTN_LABELS[idx]} \u25c4"
    maze_input_display.update()

def _maze_btn_clear_focus():
    """Remove all button highlights and restore the word path display."""
    for btn in _maze_btn_refs():
        btn.bgcolor = None
        btn.update()
    _maze_update_input_display()
    maze_input_display.update()

def _maze_btn_activate():
    """Activate the currently focused button and exit button mode."""
    idx = maze_state["btn_focus"]
    maze_state["btn_mode"] = False
    _maze_btn_clear_focus()
    if idx == 0:
        maze_undo()
        page.update()
    elif idx == 1:
        page.run_task(check_maze_move)
    elif idx == 2:
        maze_retreat()
    elif idx == 3:
        restart_maze_game()
    elif idx == 4:
        page.run_task(new_maze_game)
    elif idx == 5:
        close_maze_pagelet()
```

- [ ] **Step 2: Verify — import check**

```
cd .worktrees/feature-maze-mode
python -c "import sys; sys.path.insert(0,'src'); import main" 2>&1 | head -5
```

Expected: no output (no import errors).

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: add maze button-mode helper functions"
```

---

## Task 3: Wire F8 toggle + button-mode D-pad into handle_maze_keyboard

**Files:**
- Modify: `src/main.py` — `handle_maze_keyboard` (~line 5218)

- [ ] **Step 1: Add F8 entry + button mode routing at the top of `handle_maze_keyboard`**

The function currently starts with `mg = maze_state["game"]` / `if mg is None: return` / `key = e.key` / then the Escape handler. Insert the button-mode block **after** `key = e.key` and **before** the existing Escape check:

```python
    # ── Button mode: F8 enters, F8/B exits, arrows cycle, A activates ─────────
    if key in ("F8", "Game Button Y"):
        if maze_state["btn_mode"]:
            maze_state["btn_mode"] = False
            _maze_btn_clear_focus()
        else:
            maze_state["btn_mode"] = True
            maze_state["btn_focus"] = 0
            _maze_btn_update_focus()
        page.update()
        return

    if maze_state["btn_mode"]:
        if key in ("Escape", "Game Button B"):
            maze_state["btn_mode"] = False
            _maze_btn_clear_focus()
            page.update()
        elif key == "Arrow Left":
            maze_state["btn_focus"] = (maze_state["btn_focus"] - 1) % len(_MAZE_BTN_LABELS)
            _maze_btn_update_focus()
            page.update()
        elif key == "Arrow Right":
            maze_state["btn_focus"] = (maze_state["btn_focus"] + 1) % len(_MAZE_BTN_LABELS)
            _maze_btn_update_focus()
            page.update()
        elif key in ("Enter", "Game Button A", "F6"):
            _maze_btn_activate()
        # swallow all other keys in button mode
        return
```

- [ ] **Step 2: Verify — button mode works**

```
python src/main.py
```

Open Maze. Press F8 (or Y on controller). The first button (Undo) should highlight and the input display should show `► UNDO ◄`. Press right arrow — focus moves to SUBMIT. Press F8 again — mode exits, highlight clears, input display reverts to the word path. Press F8, arrow to QUIT, press Enter — should quit maze mode.

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: maze button mode — F8 toggle, D-pad cycle, A activate"
```

---

## Task 4: Win dialog keyboard navigation

**Files:**
- Modify: `src/main.py` — `show_maze_win` (~line 6411), `handle_maze_keyboard` (~line 5218)

- [ ] **Step 1: Add `_maze_dialog_update_focus` and `_maze_dialog_activate` helpers**

Insert after `_maze_btn_activate` (from Task 2):

```python
def _maze_dialog_update_focus():
    """Highlight the focused win-dialog button."""
    idx = maze_state["dialog_focus"]
    btns = maze_state["dialog_buttons"]
    for i, btn in enumerate(btns):
        btn.style = ft.ButtonStyle(
            bgcolor=ft.Colors.PRIMARY_CONTAINER
        ) if i == idx else None
        btn.update()

def _maze_dialog_activate():
    """Activate the currently focused win-dialog button."""
    idx = maze_state["dialog_focus"]
    btns = maze_state["dialog_buttons"]
    maze_state["dialog_open"] = False
    maze_state["dialog_buttons"] = []
    if idx < len(btns):
        btns[idx].on_click(None)
```

- [ ] **Step 2: Refactor `show_maze_win` to store button refs**

Find `show_maze_win` (~line 6411). Replace the inline `ft.TextButton` declarations in the `actions=` list with named variables, and add state wiring after the dialog is created:

```python
async def show_maze_win():
    """
    Display the win result. Waits for bfs_optimal to finish if still running
    (extremely unlikely — player must have moved very fast).
    """
    mg = maze_state["game"]
    if mg is None:
        return

    # Wait for par if not yet known
    if mg.optimal_turns is None and maze_state["par_task"] is not None:
        try:
            await maze_state["par_task"]
        except asyncio.CancelledError:
            pass

    turns_over = mg.turns_taken - mg.optimal_turns if mg.optimal_turns is not None else 0
    medal = mg.get_medal(turns_over)
    best_val = mg.optimal_turns if mg.optimal_turns is not None else "?"

    result_dialog = ft.AlertDialog(
        modal=True,
        title=ft.Text(f"\U0001f389 {medal}!", size=24, weight=ft.FontWeight.BOLD,
                      text_align=ft.TextAlign.CENTER),
        content=ft.Column(
            controls=[
                ft.Text(
                    f"Turns: {mg.turns_taken}  |  Best: {best_val}",
                    size=18,
                    text_align=ft.TextAlign.CENTER,
                ),
            ],
            tight=True,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        ),
        actions_alignment=ft.MainAxisAlignment.CENTER,
    )

    def _close_dialog_and(action):
        result_dialog.open = False
        maze_state["dialog_open"] = False
        maze_state["dialog_buttons"] = []
        page.update()
        action()

    win_show_sol_btn = ft.TextButton(
        "Show Solution",
        on_click=lambda e: _close_dialog_and(enter_solution_view),
    )
    win_restart_btn = ft.TextButton(
        "Restart",
        on_click=lambda e: _close_dialog_and(restart_maze_game),
    )
    win_new_map_btn = ft.TextButton(
        "New Map",
        on_click=lambda e: _close_dialog_and(lambda: page.run_task(new_maze_game)),
    )
    win_quit_btn = ft.TextButton(
        "Quit",
        on_click=lambda e: _close_dialog_and(close_maze_pagelet),
    )

    result_dialog.actions = [win_show_sol_btn, win_restart_btn, win_new_map_btn, win_quit_btn]

    maze_state["dialog_buttons"] = [win_show_sol_btn, win_restart_btn, win_new_map_btn, win_quit_btn]
    maze_state["dialog_focus"] = 1   # default to Restart
    maze_state["dialog_open"] = True
    _maze_dialog_update_focus()
```

Then keep the remaining lines that open the dialog (the `page.overlay.append` / `result_dialog.open = True` / `page.update()` block that follows — do not remove those).

- [ ] **Step 3: Add dialog-open guard at top of `handle_maze_keyboard`**

In `handle_maze_keyboard`, after `key = e.key` and before the F8/button-mode block added in Task 3:

```python
    # ── Win dialog navigation (highest priority) ─────────────────────────────
    if maze_state["dialog_open"]:
        n = len(maze_state["dialog_buttons"])
        if n == 0:
            return
        if key in ("Arrow Left", "Arrow Right"):
            delta = -1 if key == "Arrow Left" else 1
            maze_state["dialog_focus"] = (maze_state["dialog_focus"] + delta) % n
            _maze_dialog_update_focus()
            page.update()
        elif key in ("Enter", "Game Button A", "F6"):
            _maze_dialog_activate()
        elif key in ("Escape", "Game Button B"):
            maze_state["dialog_focus"] = 3  # Quit
            _maze_dialog_activate()
        return
```

- [ ] **Step 4: Verify — win dialog navigation works**

```
python src/main.py
```

Start a Maze game. Reach the exit tile to trigger the win dialog. Press left/right arrow — focus cycles through Show Solution / Restart / New Map / Quit (each button highlights). Press Enter on Restart — dialog closes, game resets. Open another maze, win again, press B — dialog closes and returns to main UI (Quit action).

- [ ] **Step 5: Commit**

```bash
git add src/main.py
git commit -m "feat: win dialog keyboard navigation — D-pad cycles, A confirms, B=Quit"
```

---

## Task 5: Solution view keyboard navigation

**Files:**
- Modify: `src/main.py` — `handle_maze_keyboard` (~line 5218)

- [ ] **Step 1: Add solution-view guard after the dialog guard**

In `handle_maze_keyboard`, after the dialog-open block (Task 4) and before the F8/button-mode block (Task 3):

```python
    # ── Solution view navigation ──────────────────────────────────────────────
    if maze_state["solution_viewing"]:
        if key == "Arrow Left":
            maze_solution_prev()
        elif key == "Arrow Right":
            maze_solution_next()
        elif key in ("Enter", "Game Button A", "F6", "Escape", "Game Button B"):
            exit_solution_view()
        return
```

- [ ] **Step 2: Verify — solution view navigation works**

```
python src/main.py
```

Win a maze game. In the win dialog, navigate to "Show Solution" and press Enter. The solution view appears. Press right arrow — advances to next word. Press left arrow — goes back. Press B or Enter — exits solution view and returns to the maze grid.

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: solution view keyboard navigation — arrows step, A/B exits"
```

---

## Task 6: Add F1/F9 global mappings + sidebar_nav state

**Files:**
- Modify: `src/main.py` — controller state area (~line 521), `on_controller_key` (~line 5309)

- [ ] **Step 1: Add `sidebar_nav` state dict next to `controller_cursor`**

Find (~line 521):

```python
controller_cursor = {"active": False, "row": 1, "col": 1}
```

Add immediately after it:

```python
sidebar_nav = {"focus": 0}   # sidebar D-pad focus index (active when sidebar.visible)
dialog_nav  = {"focus": 0}   # playstyle dialog D-pad focus index
```

- [ ] **Step 2: Add F1 and F9 global handlers in `on_controller_key`**

In `on_controller_key`, find the block of global shortcuts that starts with:

```python
        if key in ("F3", "Game Button Left1"):
```

Add two new blocks **before** it:

```python
        if key in ("F1",):
            toggle_sidebar()
            if sidebar.visible:
                sidebar_nav["focus"] = 0
                _sidebar_update_focus()
            page.update()
            return

        if key in ("F9",):
            toggle_scores_pagelet(None)
            return
```

- [ ] **Step 3: Verify — F1 opens/closes sidebar, F9 opens/closes scores**

```
python src/main.py
```

Press F1 — sidebar opens. Press F1 again — sidebar closes. Press F9 — scores pagelet opens. Press F9 again — closes. (The `_sidebar_update_focus` function doesn't exist yet; this step will fail at runtime if you actually use F1. That's fine — it will be added in Task 7. For now just confirm there are no import/syntax errors.)

```
python -c "import sys; sys.path.insert(0,'src'); import main" 2>&1 | head -5
```

- [ ] **Step 4: Commit**

```bash
git add src/main.py
git commit -m "feat: F1=sidebar toggle, F9=scores toggle global controller mappings"
```

---

## Task 7: Extract sidebar button refs, assign keys, build SIDEBAR_ITEMS

**Files:**
- Modify: `src/main.py` — `back_up_restore_container` (~line 3524), sidebar item container declarations (~lines 2130–3598)

- [ ] **Step 1: Extract `sidebar_backup_btn` and `sidebar_restore_btn` + wrap in containers**

Find `back_up_restore_container` (~line 3524). Replace:

```python
back_up_restore_container = ft.Container(
    content=ft.Row([
        ft.Button(
            "Backup", on_click=lambda e: page.run_task(backup_game_state)),
        ft.Button(
            "Restore", on_click=lambda e: page.run_task(restore_game_state)),
    ], spacing=10, alignment=ft.MainAxisAlignment.CENTER, wrap=True),
)
```

with:

```python
sidebar_backup_btn = ft.Button(
    "Backup", on_click=lambda e: page.run_task(backup_game_state))
sidebar_restore_btn = ft.Button(
    "Restore", on_click=lambda e: page.run_task(restore_game_state))
sidebar_backup_container = ft.Container(content=sidebar_backup_btn)
sidebar_restore_container = ft.Container(content=sidebar_restore_btn)
back_up_restore_container = ft.Container(
    content=ft.Row([
        sidebar_backup_container,
        sidebar_restore_container,
    ], spacing=10, alignment=ft.MainAxisAlignment.CENTER, wrap=True),
)
```

- [ ] **Step 2: Assign `key` strings to all 17 focusable sidebar containers**

Find where the sidebar column is defined (~line 3549). Before the `sidebar = ft.Container(...)` declaration, add:

```python
# Assign keys to sidebar items so scroll_to can locate them
switch_container.key          = "sb_0"
deadletter_container.key      = "sb_1"
star_size_container.key       = "sb_2"
searchlight_container.key     = "sb_3"
more_settings_container.key   = "sb_4"
play_style_container.key      = "sb_5"
share_container.key           = "sb_6"
load_container.key            = "sb_7"
anim_switch_container.key     = "sb_8"
dicenums_switch_container.key = "sb_9"
altpath_switch_container.key  = "sb_10"
score_bubble_switch_container.key = "sb_11"
credits_container.key         = "sb_12"
focus_switch_container.key    = "sb_13"
game_modes_container.key      = "sb_14"
sidebar_backup_container.key  = "sb_15"
sidebar_restore_container.key = "sb_16"
```

- [ ] **Step 3: Build `SIDEBAR_ITEMS` list**

Immediately after the key assignments, add:

```python
SIDEBAR_ITEMS = [
    {"key": "sb_0",  "container": switch_container,          "type": "toggle",
     "switch": theme_switch,        "handler": lambda: theme_switch.on_change},
    {"key": "sb_1",  "container": deadletter_container,      "type": "toggle",
     "switch": dead_switch,         "handler": lambda: dead_switch.on_change},
    {"key": "sb_2",  "container": star_size_container,       "type": "slider",
     "slider": star_size_slider,    "on_change": star_size_changed,
     "min": 1, "max": 8},
    {"key": "sb_3",  "container": searchlight_container,     "type": "slider",
     "slider": searchlight_slider,  "on_change": searchlight_changed,
     "min": 0, "max": 4},
    {"key": "sb_4",  "container": more_settings_container,   "type": "button",
     "action": lambda: open_settings_dialog(None)},
    {"key": "sb_5",  "container": play_style_container,      "type": "button",
     "action": lambda: open_playstyle_dialog(None)},
    {"key": "sb_6",  "container": share_container,           "type": "button",
     "action": lambda: share_icon.on_click(None)},
    {"key": "sb_7",  "container": load_container,            "type": "button",
     "action": lambda: load_icon.on_click(None)},
    {"key": "sb_8",  "container": anim_switch_container,     "type": "toggle",
     "switch": do_anim_switch,      "handler": lambda: do_anim_switch.on_change},
    {"key": "sb_9",  "container": dicenums_switch_container, "type": "toggle",
     "switch": dicenums_switch,     "handler": lambda: dicenums_switch.on_change},
    {"key": "sb_10", "container": altpath_switch_container,  "type": "toggle",
     "switch": altpath_switch,      "handler": lambda: altpath_switch.on_change},
    {"key": "sb_11", "container": score_bubble_switch_container, "type": "toggle",
     "switch": score_bubble_switch, "handler": lambda: score_bubble_switch.on_change},
    {"key": "sb_12", "container": credits_container,         "type": "button",
     "action": lambda: credits_container.content.on_click(None)},
    {"key": "sb_13", "container": focus_switch_container,    "type": "toggle",
     "switch": focus_switch,        "handler": lambda: focus_switch.on_change},
    {"key": "sb_14", "container": game_modes_container,      "type": "toggle",
     "switch": game_mode_switch,    "handler": lambda: game_mode_switch.on_change},
    {"key": "sb_15", "container": sidebar_backup_container,  "type": "button",
     "action": lambda: page.run_task(backup_game_state)},
    {"key": "sb_16", "container": sidebar_restore_container, "type": "button",
     "action": lambda: page.run_task(restore_game_state)},
]
```

- [ ] **Step 4: Add `_sidebar_update_focus` and `_sidebar_activate` helpers**

After `_maze_btn_activate` (or grouped with other nav helpers), add:

```python
def _sidebar_update_focus():
    """Highlight the focused sidebar item and scroll to it."""
    idx = sidebar_nav["focus"]
    for i, item in enumerate(SIDEBAR_ITEMS):
        item["container"].border = (
            ft.border.all(2, ft.Colors.PRIMARY) if i == idx else None
        )
        item["container"].update()
    try:
        sidebar.content.scroll_to(key=SIDEBAR_ITEMS[idx]["key"], duration=150)
    except Exception:
        pass  # scroll_to may not be supported — degrade gracefully

def _sidebar_activate():
    """Activate the currently focused sidebar item."""
    item = SIDEBAR_ITEMS[sidebar_nav["focus"]]
    if item["type"] == "toggle":
        sw = item["switch"]
        sw.value = not sw.value
        handler = item["handler"]()   # handler is a lambda returning the on_change callable
        if handler is not None:
            class _Ev:
                pass
            ev = _Ev()
            ev.control = sw
            handler(ev)
        sw.update()
    elif item["type"] == "slider":
        pass  # sliders activated via left/right, not A
    elif item["type"] == "button":
        item["action"]()

def _sidebar_nav_key(key: str):
    """Route a key press to sidebar navigation."""
    n = len(SIDEBAR_ITEMS)
    if key == "Arrow Up":
        sidebar_nav["focus"] = (sidebar_nav["focus"] - 1) % n
        _sidebar_update_focus()
        page.update()
    elif key == "Arrow Down":
        sidebar_nav["focus"] = (sidebar_nav["focus"] + 1) % n
        _sidebar_update_focus()
        page.update()
    elif key in ("Arrow Left", "Arrow Right"):
        item = SIDEBAR_ITEMS[sidebar_nav["focus"]]
        if item["type"] == "slider":
            sl = item["slider"]
            delta = -1 if key == "Arrow Left" else 1
            new_val = max(item["min"], min(item["max"], sl.value + delta))
            if new_val != sl.value:
                sl.value = new_val
                class _Ev:
                    pass
                ev = _Ev()
                ev.control = sl
                item["on_change"](ev)
                sl.update()
                page.update()
```

- [ ] **Step 5: Verify — import check**

```
python -c "import sys; sys.path.insert(0,'src'); import main" 2>&1 | head -5
```

Expected: no output.

- [ ] **Step 6: Commit**

```bash
git add src/main.py
git commit -m "feat: sidebar nav helpers — focus ring, activate, key routing"
```

---

## Task 8: Implement sidebar D-pad routing in on_controller_key

**Files:**
- Modify: `src/main.py` — `on_controller_key` (~line 5309)

- [ ] **Step 1: Add sidebar-active guard at the top of `on_controller_key`**

In `on_controller_key`, after the existing maze guard:

```python
        if maze_pagelet.visible:
            handle_maze_keyboard(e)
            return
```

Add immediately after it:

```python
        # Sidebar navigation — intercepts all keys while sidebar is open
        if sidebar.visible:
            if key in ("Escape", "Game Button B", "F1"):
                toggle_sidebar()
                page.update()
            elif key in ("F6", "Game Button A", "Enter"):
                _sidebar_activate()
            elif key in ("Arrow Up", "Arrow Down", "Arrow Left", "Arrow Right"):
                _sidebar_nav_key(key)
            return
```

- [ ] **Step 2: Verify — full sidebar navigation**

```
python src/main.py
```

Press F1 to open sidebar. The first item (Theme switch) should have a blue border. Press down arrow — focus moves to Dead Letters. Continue down through all 17 items, confirm border moves. Press up arrow — wraps from item 0 back to item 16. Navigate to Animations (item 8), press Enter — toggle flips. Navigate to Star Size (item 2), press right arrow — star size increases by 1. Press F1 — sidebar closes, border clears, D-pad returns to grid navigation.

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: sidebar D-pad navigation — focus ring, toggle switches, adjust sliders"
```

---

## Task 9: Extract radio containers + playstyle dialog D-pad navigation

**Files:**
- Modify: `src/main.py` — `game_mode_select` declaration (~line 3002), `on_controller_key` (~line 5309)

- [ ] **Step 1: Refactor `game_mode_select` with named radio containers**

Find (~line 3002):

```python
game_mode_select = ft.RadioGroup(content=ft.Column([
    ft.Radio(value="Classic", label="Classic"),
    ft.Radio(value="Blitz", label="Blitz"),
    ft.Radio(value="Rush", label="Rush"),
    ft.Radio(value="Maze", label="Maze")]), on_change=radiogroup_changed)
```

Replace with:

```python
radio_container_classic = ft.Container(content=ft.Radio(value="Classic", label="Classic"), padding=4)
radio_container_blitz   = ft.Container(content=ft.Radio(value="Blitz",   label="Blitz"),   padding=4)
radio_container_rush    = ft.Container(content=ft.Radio(value="Rush",    label="Rush"),    padding=4)
radio_container_maze    = ft.Container(content=ft.Radio(value="Maze",    label="Maze"),    padding=4)

_DIALOG_MODE_KEYS = ["Classic", "Blitz", "Rush", "Maze"]
_DIALOG_RADIO_CONTAINERS = [
    radio_container_classic,
    radio_container_blitz,
    radio_container_rush,
    radio_container_maze,
]

game_mode_select = ft.RadioGroup(
    content=ft.Column([
        radio_container_classic,
        radio_container_blitz,
        radio_container_rush,
        radio_container_maze,
    ]),
    on_change=radiogroup_changed,
)
```

- [ ] **Step 2: Add `_dialog_nav_update_focus` helper**

After the other nav helpers, add:

```python
def _dialog_nav_update_focus():
    """Highlight the focused radio in the playstyle dialog."""
    idx = dialog_nav["focus"]
    for i, c in enumerate(_DIALOG_RADIO_CONTAINERS):
        c.bgcolor = ft.Colors.PRIMARY_CONTAINER if i == idx else None
        c.update()
    # Preview mode description without triggering radiogroup_changed
    mode_descriptions = {
        "Classic": classic_txt,
        "Blitz":   blitz_txt,
        "Rush":    rush_txt,
        "Maze":    "Navigate a 12\u00d76 letter grid by spelling words. Reach the exit tile in the fewest turns.",
    }
    mode = _DIALOG_MODE_KEYS[idx]
    game_mode_text.value = f"Game mode chosen:  {mode}"
    game_mode_detail.value = mode_descriptions[mode]
    game_mode_text.update()
    game_mode_detail.update()
```

- [ ] **Step 3: Add `_dialog_nav_confirm` helper**

```python
def _dialog_nav_confirm():
    """Confirm the focused mode selection, bypassing radiogroup_changed's on_change."""
    mode = _DIALOG_MODE_KEYS[dialog_nav["focus"]]
    game_mode_select.value = mode
    if mode == "Maze":
        close_playstyle_dialog()
        open_maze_pagelet()
    else:
        close_playstyle_dialog()
        if mode == "Classic":
            game.settings.playstyle = 0
            imgtitle.src = "wordiculumsmall.png"
            deliver_medals()
        elif mode == "Blitz":
            game.settings.playstyle = 1
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumblitzsmall.png"
            deliver_medals(True)
        elif mode == "Rush":
            game.settings.playstyle = 2
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumrushsmall.png"
            deliver_medals(True)
        page.update()
```

- [ ] **Step 4: Add playstyle dialog guard in `on_controller_key`**

In `on_controller_key`, after the sidebar guard (Task 8) and before the existing Escape handler:

```python
        # Playstyle dialog navigation
        if getattr(playstyle_dialog, "open", False):
            if key in ("Arrow Up", "Arrow Down"):
                n = len(_DIALOG_MODE_KEYS)
                delta = -1 if key == "Arrow Up" else 1
                dialog_nav["focus"] = (dialog_nav["focus"] + delta) % n
                _dialog_nav_update_focus()
                page.update()
            elif key in ("Enter", "Game Button A", "F6"):
                _dialog_nav_confirm()
            elif key in ("Escape", "Game Button B"):
                close_playstyle_dialog()
                page.update()
            return
```

- [ ] **Step 5: Reset `dialog_nav["focus"]` when dialog opens**

Find `open_playstyle_dialog` (~line 3031):

```python
    def open_playstyle_dialog(e):
        """Open dialog for selecting game play style"""
        on_resize(None)
        if playstyle_dialog not in page.overlay:
            page.overlay.append(playstyle_dialog)
        playstyle_dialog.open = True
        page.update()
```

Add `dialog_nav["focus"] = 0` before `page.update()`:

```python
    def open_playstyle_dialog(e):
        """Open dialog for selecting game play style"""
        on_resize(None)
        if playstyle_dialog not in page.overlay:
            page.overlay.append(playstyle_dialog)
        playstyle_dialog.open = True
        dialog_nav["focus"] = 0
        page.update()
```

- [ ] **Step 6: Verify — playstyle dialog navigation**

```
python src/main.py
```

Press F5 (Back) to open the Play Style dialog. Press down arrow — focus moves through Classic → Blitz → Rush → Maze, each container highlights and the description text updates. Press up arrow from Classic — wraps to Maze. Navigate to Blitz, press Enter — dialog closes and game mode changes to Blitz. Press F5 again, navigate to Maze, press Enter — dialog closes and maze pagelet opens.

- [ ] **Step 7: Update `on_controller_key` docstring**

Find the docstring in `on_controller_key` (~line 5310) and update the mapping table:

```python
        """
        Handle keyboard / gamepad input for cursor-based grid navigation.

        Suggested Xbox / generic controller mapping (Windows/Linux)
        ──────────────────────────────────────────────────────────────────────
        D-pad / Arrow keys   Move cursor  (first press activates controller mode)
                             Sidebar open: navigate sidebar items
                             Playstyle dialog open: cycle radio options
        A  / F6              Select tile at cursor
                             Sidebar open: activate focused item
                             Playstyle dialog open: confirm selection
        B  / Escape          Backtrack one tile  (or close dialog / deactivate cursor)
                             Sidebar open: close sidebar
        X  / F7              Clear entire selection
        Y  / F8              Submit word (Classic)
        LT / F1              Open / close sidebar (navigable with D-pad)
        LB / F3              Open / close Settings dialog
        RT / F9              Open / close Scores pagelet
        RB / F2              Hint  (Classic mode, ≥77% completion)
        Start / F4           New Game  (idle)  |  End Game  (active)
        Back  / F5           Open / close Play Style dialog (navigable with D-pad)
        ──────────────────────────────────────────────────────────────────────
        Maze mode: Y/F8 enters button-focus mode (D-pad cycles buttons, A activates)
        ──────────────────────────────────────────────────────────────────────
        Steam Input mapping: add as non-Steam game, map LT→F1, RT→F9.
        F6/F7/F8 avoid conflicts with the word input text field.
        """
```

- [ ] **Step 8: Final end-to-end verification**

```
python src/main.py
```

Full manual checklist:
1. Classic game: F1 opens sidebar, D-pad navigates, Enter toggles a switch, F1 closes, grid cursor works again
2. Classic game: F9 opens scores, F9 closes scores
3. Classic game: F5 opens playstyle dialog, D-pad selects Blitz, Enter confirms, game mode changes
4. Classic game: F5 → Maze → Enter launches maze pagelet
5. Maze: F8 enters button mode, right arrow cycles UNDO→SUBMIT→RETREAT +1→RESTART→SHUFFLE→QUIT, A activates focused button
6. Maze: Win the game, D-pad cycles win dialog options, A confirms, B quits
7. Maze: Win → Show Solution → left/right steps through solution, B exits solution view
8. Classic game still works after quitting maze mode

- [ ] **Step 9: Commit**

```bash
git add src/main.py
git commit -m "feat: playstyle dialog D-pad navigation + update controller docstring"
```

---

## Self-Review

**Spec coverage check:**

| Spec section | Task |
|---|---|
| Maze button mode (F8 toggle, D-pad cycle, A activate) | Tasks 1–3 |
| Maze button mode — dual visual feedback (bgcolor + input display) | Task 2 (`_maze_btn_update_focus`) |
| Win dialog D-pad navigation | Task 4 |
| Win dialog default focus = Restart (index 1) | Task 4 step 2 |
| Solution view D-pad navigation | Task 5 |
| F1 = sidebar toggle, F9 = scores toggle | Task 6 |
| Sidebar: focus ring across 17 items | Task 7 |
| Sidebar: scroll_to with graceful fallback | Task 7 (`_sidebar_update_focus`) |
| Sidebar: switch activation via shim | Task 7 (`_sidebar_activate`) |
| Sidebar: slider adjustment via left/right | Task 7 (`_sidebar_nav_key`) |
| Playstyle dialog: D-pad up/down cycles modes | Task 9 |
| Playstyle dialog: preview description without triggering on_change | Task 9 (`_dialog_nav_update_focus`) |
| Playstyle dialog: A confirms, bypasses on_change | Task 9 (`_dialog_nav_confirm`) |
| dialog_nav reset on dialog open | Task 9 step 5 |
| F8/Y no conflict between Classic submit and maze button mode | Task 3 (maze intercepts first) |
| Docstring updated | Task 9 step 7 |

**All spec requirements covered.**
