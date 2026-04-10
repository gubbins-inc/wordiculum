# Responsive Landscape Layout Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Steam Deck fixed-pixel layout with a single continuous responsive formula that works on any landscape screen from 1280×800 upward.

**Architecture:** Add a pure `calc_layout(page_width, page_height)` helper that derives all sizing values from actual page dimensions. Replace `wait_for_dimensions` and `on_resize.get_page_dimensions` to use live Flet page dims. Rewrite `set_container_widths` to call `calc_layout`. Remove Steam Deck-specific constants and `mid_gap_logo`.

**Tech Stack:** Python 3.12, Flet 0.27.6. All changes in `src/main.py`. No new files, no new dependencies.

**Note on testing:** No automated test suite — all verification is manual (`python src/main.py`). Each task ends with a run-and-check step.

**Spec:** `docs/superpowers/specs/2026-04-10-responsive-landscape-design.md`

---

## File Map

| File | Action |
|------|--------|
| `src/main.py` | All changes — see tasks below |

---

## Task 1: Add `calc_layout()` helper

**Files:**
- Modify: `src/main.py` — add after `wait_for_dimensions` (~line 130), before `preload_ui`

This pure function centralises all responsive sizing. Every other task calls it rather than doing its own math.

- [ ] **Step 1: Add the function**

Insert the following after the `wait_for_dimensions` function (after line 129) and before `preload_ui`:

```python
def calc_layout(page_width: int, page_height: int) -> dict:
    """
    Derive all responsive layout values from actual page dimensions.
    Returns a dict consumed by set_container_widths and on_resize.
    """
    right_panel_w = max(300, min(int(page_width * 0.27), 520))
    left_panel_w  = page_width - right_panel_w

    # Tile size — constrained by whichever axis is tighter
    # 420px is the estimated vertical budget for non-grid UI (header + score +
    # controls + input + stats + spacing).  Tune if layout shifts at runtime.
    tile_from_h = (page_height - 420) / 4
    tile_from_w = (left_panel_w - 80) / 4
    tile_px     = max(75, min(int(min(tile_from_h, tile_from_w)), 140))

    grid_w  = 4 * tile_px + 3 * 5      # 4 tiles + 3 gaps of 5px
    cont_w  = grid_w + 76              # grid + progress bar column

    logo_w      = max(200, min(int(left_panel_w * 0.28), 360))
    sidebar_w   = max(280, min(int(page_width * 0.22), 440))
    sidebar_h   = int(page_height * 0.85)
    score_bar_w = int(left_panel_w * 0.85)

    return {
        "right_panel_w": right_panel_w,
        "left_panel_w":  left_panel_w,
        "tile_px":        tile_px,
        "grid_w":         grid_w,
        "cont_w":         cont_w,
        "logo_w":         logo_w,
        "sidebar_w":      sidebar_w,
        "sidebar_h":      sidebar_h,
        "score_bar_w":    score_bar_w,
    }
```

- [ ] **Step 2: Verify the app still launches**

```
python src/main.py
```

Expected: game loads normally (no syntax errors). The function is unused at this point so behaviour is identical to before.

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: add calc_layout() responsive sizing helper"
```

---

## Task 2: Replace `wait_for_dimensions` with live detection

**Files:**
- Modify: `src/main.py:118-129` — replace body of `wait_for_dimensions`

Currently reads stored `page_dims` from settings and forces `min(w, h)` for both axes. Replace with a short polling loop on `page.width` / `page.height`.

- [ ] **Step 1: Replace the function body**

Replace lines 118–129 (the full `wait_for_dimensions` function):

```python
async def wait_for_dimensions(page) -> tuple[int, int]:
    """
    Poll page.width / page.height until Flet reports real values,
    then return (width, height) as integers.
    Falls back to FALLBACK_WIDTH × FALLBACK_HEIGHT after ~1 second.
    """
    for _ in range(20):
        w = page.width
        h = page.height
        if w and h and w >= MIN_DIM and h >= MIN_DIM:
            return int(w), int(h)
        await asyncio.sleep(0.05)
    return FALLBACK_WIDTH, FALLBACK_HEIGHT
```

- [ ] **Step 2: Update the call site in `main()`**

Find (~line 418):
```python
    page_width, page_height = await wait_for_dimensions(page)
```

This line is already correct — `wait_for_dimensions` now returns `(width, height)` as separate values, so no change needed at the call site. Verify the variable names `page_width` and `page_height` are what `main()` uses downstream (~lines 793–794):

```python
    game.gridstates.true_page_width = page_width
    game.gridstates.true_page_height = page_height
```

Confirm these lines exist and look right (no change needed).

- [ ] **Step 3: Verify the app launches and fills the window**

```
python src/main.py
```

Expected: game loads, window fills with actual screen dimensions rather than 1080×1080 square. The layout will look broken at this point (right_stuff still 500px fixed, main_content still FALLBACK_HEIGHT wide) — that's fine, we fix it in subsequent tasks.

- [ ] **Step 4: Commit**

```bash
git add src/main.py
git commit -m "feat: wait_for_dimensions polls live page.width/height"
```

---

## Task 3: Rewrite `on_resize` to use live dimensions and `calc_layout`

**Files:**
- Modify: `src/main.py:459-557` — rewrite `on_resize`

Currently `on_resize` has its own `get_page_dimensions()` inner function that reads stored settings (same Steam Deck approach as `wait_for_dimensions`). It also independently re-calculates tile sizing (duplicating `set_container_widths`). Simplify: read live dims, store them, call `set_container_widths()`, then rebuild the grid.

- [ ] **Step 1: Replace the `on_resize` function**

Replace the entire `on_resize` function (lines 459–557 — from `def on_resize(e):` up to but not including `page.on_resize = on_resize`):

```python
    def on_resize(e):
        """Update layout whenever the window is resized."""
        w = int(page.width or FALLBACK_WIDTH)
        h = int(page.height or FALLBACK_HEIGHT)

        game.gridstates.true_page_width  = w
        game.gridstates.true_page_height = h

        set_container_widths()

        # Recalculate grid tile dimensions from the same formula
        lo = calc_layout(w, h)
        tile_px = lo["tile_px"]
        grid_w  = lo["grid_w"]
        cont_w  = lo["cont_w"]

        # tile_size / ph_const encoding expected by create_tile internals
        game.gridstates.letter_tile_dims = [tile_px * 16, tile_px / (tile_px * 16 / 16)]

        grid_container.width = cont_w
        input_row.width      = cont_w

        grid_view.controls.clear()
        grid_view.width = grid_w

        valid_next = None
        if game.gridstates.selected_positions:
            last = game.gridstates.selected_positions[-1]
            valid_next = [(pos, d) for pos, d in get_adjacent_positions(last[0], last[1])]

        right_stuff.visible = not scores_pagelet.visible
        word_list.visible           = False
        found_words_container.visible = False

        page.update()

        update_grid(
            grid_view,
            game.gridstates.grid,
            game.gridstates.dice_grid,
            selected_positions=game.gridstates.selected_positions,
            highlighted_positions=set(),
            valid_next=valid_next,
        )

        big_word_progress_updater(do_proc=True)
```

- [ ] **Step 2: Verify `page.on_resize = on_resize` still follows immediately**

The line `page.on_resize = on_resize` at ~line 557 should be unchanged and still directly after the function. Confirm.

- [ ] **Step 3: Verify the app launches and resizing works**

```
python src/main.py
```

Resize the window — the grid should reflow. Layout still looks Steam-Deck-ish at this point because `set_container_widths` hasn't been updated yet.

- [ ] **Step 4: Check `letter_tile_dims` encoding**

Find `create_tile` or `update_grid` and confirm how `game.gridstates.letter_tile_dims` is consumed. Search:

```bash
grep -n "letter_tile_dims" src/main.py
```

It is read as `[tile_size, ph_const]` where `_tile_px = round(tile_size / 16, 0) * ph_const`. To keep that working, encode as:

```python
game.gridstates.letter_tile_dims = [tile_px * 16, 1.0]
# → _tile_px = round((tile_px*16)/16, 0) * 1.0 = tile_px  ✓
```

Update the line in the function above accordingly:
```python
        game.gridstates.letter_tile_dims = [tile_px * 16, 1.0]
```

- [ ] **Step 5: Commit**

```bash
git add src/main.py
git commit -m "feat: on_resize uses live page dims and calc_layout"
```

---

## Task 4: Rewrite `set_container_widths` to use `calc_layout`

**Files:**
- Modify: `src/main.py:559-764` — rewrite body of `set_container_widths`

This is the largest change. Currently uses `FALLBACK_WIDTH/HEIGHT` directly and the old `1.85×` tile formula. Replace with `calc_layout`.

- [ ] **Step 1: Replace the body of `set_container_widths`**

Replace everything inside `set_container_widths` (lines 590–764, i.e. after the docstring, up to and including the final `page.update()`) with:

```python
        # Apply switch states to game settings
        game.settings.do_animations    = do_anim_switch.value
        game.settings.show_dice_nums   = dicenums_switch.value
        game.settings.show_alt_paths   = altpath_switch.value
        game.settings.show_score_bubbles = score_bubble_switch.value

        w  = game.gridstates.true_page_width  or FALLBACK_WIDTH
        h  = game.gridstates.true_page_height or FALLBACK_HEIGHT
        lo = calc_layout(w, h)

        right_panel_w = lo["right_panel_w"]
        left_panel_w  = lo["left_panel_w"]
        tile_px       = lo["tile_px"]
        grid_w        = lo["grid_w"]
        cont_w        = lo["cont_w"]
        logo_w        = lo["logo_w"]
        sidebar_w     = lo["sidebar_w"]
        sidebar_h     = lo["sidebar_h"]
        score_bar_w   = lo["score_bar_w"]

        full_grid_h = grid_w  # 4×4 grid is square

        # --- Tile encoding ---
        game.gridstates.letter_tile_dims = [tile_px * 16, 1.0]

        # --- Logo ---
        imgtitle.width = logo_w

        # --- Score display font ---
        scoresize = max(14, min(20, round(w / 20, 0)))
        score_display.size = scoresize

        # --- Found words font ---
        if h > 600:
            found_words_display.size  = 16
            found_words_display2.size = 16
        else:
            found_words_display.size  = 12
            found_words_display2.size = 12

        # --- Progress bar (height = grid height) ---
        outer_container.height   = full_grid_h
        markers_container.height = full_grid_h
        progress_stack.height    = full_grid_h

        # --- Grid and input ---
        grid_container.width = cont_w
        input_row.width      = cont_w

        # --- Header and controls ---
        main_header_row.width      = cont_w
        controls_layout.width      = cont_w
        controls_layout.margin     = ft.Margin.only(left=0, top=0, right=0, bottom=0)
        buttonmessagecontainer.width = cont_w

        # --- Score bar group ---
        score_stack.width             = score_bar_w
        score_vis_container.width     = score_bar_w
        score_display_container.width = score_bar_w
        score_visualiser.width        = score_bar_w
        hint_visualiser.width         = score_bar_w
        score_under.width             = score_bar_w
        score_display.width           = score_bar_w

        # --- Main content panel ---
        main_content.width   = left_panel_w
        main_content.padding = ft.Padding.only(left=40)

        # --- Found words containers (left column) ---
        container_h = h * (0.12 if h > 600 else 0.085)
        found_words_container.height = container_h
        found_words_container.width  = cont_w
        if isinstance(found_words_container.content, ft.Column):
            found_words_container.content.width = cont_w
        word_list.width  = cont_w
        word_list.height = full_grid_h / 2
        if isinstance(word_list.content, ft.Column):
            word_list.content.width = cont_w

        # --- Right panel (found words duplicate) ---
        viewport_h = page.height or FALLBACK_HEIGHT
        right_h    = max(320, int(viewport_h) - 10)
        right_stuff.width  = right_panel_w
        right_stuff.height = right_h
        duplicate_found_words_container.width  = right_panel_w
        duplicate_found_words_container.height = max(120, right_h - 265)
        duplicate_word_list.width  = right_panel_w
        duplicate_word_list.height = 260

        # --- Sidebar ---
        sidebar.width  = sidebar_w
        sidebar.height = sidebar_h

        # --- Sidebar sub-containers ---
        more_settings_container.width = int(sidebar_w * 0.3)
        play_style_container.width    = int(sidebar_w * 0.3)
        share_container.width         = int(sidebar_w * 0.3)
        load_container.width          = int(sidebar_w * 0.3)
        bottom_section.padding        = ft.Padding.only(left=int(sidebar_w * 0.1))
        bottom_section.width          = int(sidebar_w * 0.95)

        # --- Dialogs ---
        slider_container.width = int(w / 2)
        dialog_width   = int(w * 0.95)
        playstyle_width = int(w * 0.8)
        if isinstance(settings_dialog.content, ft.Container):
            settings_dialog.content.width = dialog_width
        if isinstance(playstyle_dialog.content, ft.Container):
            playstyle_dialog.content.width = playstyle_width
        try:
            if detailed_help in page.overlay:
                if isinstance(detailed_help.content, ft.Container):
                    detailed_help.content.height = int(h * 0.8)
                    detailed_help.content.width  = int(w * 0.8)
        except (AttributeError, TypeError, NameError):
            pass

        # --- Scores pagelet ---
        scores_pagelet.width   = w
        scores_pagelet.height  = h
        scores_tabs.width      = int(w * 0.96)
        scores_tabs.height     = int(h * 0.9)
        playerdetails.width    = int(w * 0.96)

        # --- Stars ---
        starsize, star_spacing = calculate_star_metrics(imgtitle.width)
        if isinstance(logostack.controls[1], ft.Row):
            logostack.controls[1].spacing = star_spacing
        if isinstance(logostack.controls[2], ft.Row):
            logostack.controls[2].spacing = star_spacing
        for star in top_row_stars + bottom_row_stars:
            star.width  = starsize
            star.height = starsize
            if isinstance(star.content, ft.Image):
                star.content.width  = starsize
                star.content.height = starsize
            star.update()

        page.update()

        # Rebuild grid view width (local variable — does not affect closure grid_view)
        grid_view = ft.Column(
            spacing=5,
            controls=[],
            width=grid_w,
            expand=True,
        )
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)
        page.update()
```

- [ ] **Step 2: Verify the app at different window sizes**

```
python src/main.py
```

- Resize the window to ~1280px wide — grid, right panel, and controls should scale down
- Resize to ~1920px wide — everything should expand
- At no size should anything overflow or clip unexpectedly
- Logo should scale (not fixed 380px)
- Right panel should no longer be fixed 500px

- [ ] **Step 3: Commit**

```bash
git add src/main.py
git commit -m "feat: set_container_widths uses calc_layout responsive formula"
```

---

## Task 5: Remove `mid_gap_logo`

**Files:**
- Modify: `src/main.py` — three locations

`mid_gap_logo` is a Steam Deck-specific container that filled the gap between the game column and right panel when the layout was fixed-width. In the responsive layout, the right panel is adjacent and there is no gap to fill.

- [ ] **Step 1: Remove the `mid_gap_logo` creation block**

Find and delete lines 4576–4587:

```python
    mid_gap_logo = ft.Container(
        width=386,
        content=ft.Image(
            src="logodown.png",
            width=386,
            fit=ft.BoxFit.CONTAIN,
        ),
        alignment=ft.Alignment.TOP_CENTER,
        left=0,
        top=0,
        visible=False,
    )
```

- [ ] **Step 2: Remove `mid_gap_logo` from the page stack**

Find the `page.add(...)` call (~line 4673). Remove `mid_gap_logo,` from the `ft.Stack` controls list:

```python
    page.add(
        ft.SafeArea(
            ft.Stack(
                [
                    # mid_gap_logo,   ← DELETE this line
                    ft.Container(
                        content=scores_pagelet,
                        ...
```

- [ ] **Step 3: Remove `mid_gap_logo` references from `on_resize`**

In `on_resize`, delete these three lines (already removed in Task 3 rewrite, but double-check):

```python
        mid_gap_logo.visible = not scores_pagelet.visible
        mid_gap_logo.left = _logo_left
        mid_gap_logo.height = _available_right_h
```

If any remain, delete them.

- [ ] **Step 4: Search for any remaining references**

```bash
grep -n "mid_gap_logo" src/main.py
```

Expected: no matches.

- [ ] **Step 5: Verify the app loads cleanly**

```
python src/main.py
```

Expected: no `NameError` for `mid_gap_logo`, layout looks correct.

- [ ] **Step 6: Commit**

```bash
git add src/main.py
git commit -m "feat: remove mid_gap_logo (Steam Deck specific)"
```

---

## Task 6: Fix initial container widths at startup

**Files:**
- Modify: `src/main.py` — initial widget creation (~lines 793–945, 4561–4670)

At startup, several containers are created with hardcoded Steam Deck values. These are overwritten by `set_container_widths()` on first resize, but updating them at creation avoids a flash of wrong layout.

- [ ] **Step 1: Fix `main_content` initial width**

Find (~line 4669):
```python
        width=FALLBACK_HEIGHT,
```
(This is `main_content`'s `width` argument — note it uses `FALLBACK_HEIGHT` not `FALLBACK_WIDTH`, which was the Steam Deck square trick.)

Replace with:
```python
        width=calc_layout(page_width, page_height)["left_panel_w"],
```

- [ ] **Step 2: Fix `right_stuff` initial width**

Find (~line 4572):
```python
        width=500,
```

Replace with:
```python
        width=calc_layout(page_width, page_height)["right_panel_w"],
```

- [ ] **Step 3: Fix score bar initial widths**

Find the initial creation of `score_display`, `score_visualiser`, `hint_visualiser`, `score_under`, `score_display_container`, `score_vis_container`, `score_stack` (~lines 857–933). These all use `game.gridstates.true_page_width * 0.85`.

Add a helper variable before these widgets are created (around line 856, before `score_display = ft.Text(...)`):

```python
    _init_lo = calc_layout(page_width, page_height)
    _init_score_bar_w = _init_lo["score_bar_w"]
```

Then replace every `game.gridstates.true_page_width*0.85` in the score widget creations with `_init_score_bar_w`. There are approximately 7 occurrences across `score_display`, `score_visualiser`, `hint_visualiser`, `score_under`, `score_display_container`, `score_vis_container`, and `score_stack`.

- [ ] **Step 4: Fix pagelet container dimensions in `page.add()`**

Find (~lines 4679–4689):
```python
                    ft.Container(
                        content=scores_pagelet,
                        expand=True,
                        height=game.gridstates.true_page_height,
                        width=game.gridstates.true_page_width,
                    ),
                    ft.Container(
                        content=maze_pagelet,
                        expand=True,
                        height=FALLBACK_HEIGHT,
                        width=FALLBACK_WIDTH,
                    ),
```

Replace with:
```python
                    ft.Container(
                        content=scores_pagelet,
                        expand=True,
                    ),
                    ft.Container(
                        content=maze_pagelet,
                        expand=True,
                    ),
```

(Let expand=True handle sizing — `set_container_widths` will set pagelet width/height on every resize.)

- [ ] **Step 5: Fix `_landscape_wl_width` helper**

Find (~line 4602–4603):
```python
    def _landscape_wl_width():
        return int(round(FALLBACK_WIDTH - game.gridstates.true_page_width * 0.98, 0))
```

Replace with:
```python
    def _landscape_wl_width():
        w = game.gridstates.true_page_width or FALLBACK_WIDTH
        h = game.gridstates.true_page_height or FALLBACK_HEIGHT
        return calc_layout(w, h)["right_panel_w"]
```

- [ ] **Step 6: Verify startup layout is correct from first frame**

```
python src/main.py
```

Expected: layout is correct immediately on launch, no visible reflow/jump after first resize event.

- [ ] **Step 7: Commit**

```bash
git add src/main.py
git commit -m "feat: fix initial container widths at startup using calc_layout"
```

---

## Task 7: Remove remaining Steam Deck hardcodes

**Files:**
- Modify: `src/main.py` — scattered occurrences

Search for and fix the remaining hardcoded Steam Deck values that weren't caught in earlier tasks.

- [ ] **Step 1: Check `imgw` initial value**

Find (~line 821–825):
```python
    if game.gridstates.true_page_width >= 450:
        imgw = 270  # Fixed width for larger screens
    else:
        imgw = int(round(game.gridstates.true_page_width * 0.55, 0))
```

Replace with:
```python
    imgw = calc_layout(page_width, page_height)["logo_w"]
```

Then confirm `imgtitle` is created with `width=imgw` (it is, ~line 849). No further change needed.

- [ ] **Step 2: Check `ph_const` initial value**

Find (~lines 815–818):
```python
    if game.gridstates.true_page_width > 750:
        ph_const = 1.3
    else:
        ph_const = 1.1
```

`ph_const` is now only used in the old tile formula. After the Task 3 rewrite, `on_resize` no longer references `ph_const`. Confirm with:

```bash
grep -n "ph_const" src/main.py
```

If `ph_const` still appears outside of `set_container_widths` docstring, check if it can be removed. If it appears only in `set_container_widths` itself (which was fully replaced in Task 4), it's already gone.

- [ ] **Step 3: Remove `_logo_w` and `_logo_left` dead variables**

Check if `_logo_w` and `_logo_left` (~lines 523–524 in the old `on_resize`) still exist after the Task 3 rewrite. If they do, remove them. Search:

```bash
grep -n "_logo_w\|_logo_left" src/main.py
```

Expected: no matches (they were in the old `on_resize` body, replaced in Task 3).

- [ ] **Step 4: Check `true_page_width`/`true_page_height` uses in leaderboard/reward areas**

Search for any remaining uses of `true_page_width` used as a fixed layout anchor (not as a live dimension):

```bash
grep -n "true_page_width\|true_page_height" src/main.py
```

Review each result. Any that are doing layout math (e.g. `true_page_width * 0.4` for a grid width, or `true_page_width * 3` for animation stacks) are fine as-is — they'll use the live dimension value. The only ones to fix are where they're used as if they were a fixed constant (e.g. in initial creation of containers before `set_container_widths` runs).

- [ ] **Step 5: Final visual check at three sizes**

```
python src/main.py
```

Check at:
- Windowed ~1280px wide: grid, right panel, logo all fit
- Windowed ~1600px wide: everything scales up smoothly
- Fullscreen (whatever your monitor is): correct proportions

- [ ] **Step 6: Commit**

```bash
git add src/main.py
git commit -m "feat: remove remaining Steam Deck hardcodes from layout"
```

---

## Task 8: Tune the vertical budget constant

**Files:**
- Modify: `src/main.py` — `calc_layout` function

The `420` in `tile_from_h = (page_height - 420) / 4` is an estimate. After running the app with real dimensions, measure the actual non-grid vertical space and tune if needed.

- [ ] **Step 1: Measure actual vertical space**

Run the app at 1280×800. Add a temporary print to `calc_layout` to see the values:

```python
    print(f"[layout] w={page_width} h={page_height} tile_px={tile_px} grid_w={grid_w}")
```

Check if the grid visually clips at the bottom or has excessive empty space below it.

- [ ] **Step 2: Adjust the constant if needed**

If the grid clips at the bottom, reduce 420 (e.g. to 380 or 360).
If there's too much empty space below the grid, increase 420 (e.g. to 460).

Target: grid fills available vertical space naturally with a small (~20px) breathing margin below.

- [ ] **Step 3: Remove the temporary print**

Delete the `print(...)` line added in Step 1.

- [ ] **Step 4: Commit**

```bash
git add src/main.py
git commit -m "feat: tune vertical budget constant in calc_layout"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task |
|-----------------|------|
| Remove `min(w,h)` forced square | Task 2, Task 3 |
| `calc_layout()` pure formula | Task 1 |
| `wait_for_dimensions` uses live dims | Task 2 |
| `on_resize` uses live dims | Task 3 |
| `set_container_widths` uses formula | Task 4 |
| Right panel: `clamp(w*0.27, 300, 520)` | Task 1, Task 4 |
| Left panel: `page_width - right_panel_w` | Task 1, Task 4 |
| Tile: `clamp(min(h,w driven), 75, 140)` | Task 1 |
| Logo: `clamp(left*0.28, 200, 360)` | Task 1, Task 4 |
| Sidebar: `clamp(w*0.22, 280, 440)` | Task 1, Task 4 |
| Scores/maze pagelet: full page | Task 4, Task 6 |
| Remove `mid_gap_logo` | Task 5 |
| Remove `controls_layout.margin left=-9` | Task 4 (set to 0) |
| Fix initial container widths | Task 6 |
| `_landscape_wl_width` fix | Task 6 |
| Tune vertical budget | Task 8 |

All spec requirements covered. ✓
