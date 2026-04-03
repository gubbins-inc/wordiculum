# Wordiculum Flet Migration Guide

## Purpose

This guide explains how to apply the same kind of Flet migration work to `Wordiculum/src` that was completed in `backups/src`.

Important constraint:

- preserve `Wordiculum` behavior
- do not import unrelated behavior from `backups`
- use the already-modernised tree as the primary syntax reference
- copy only Flet/API modernisation patterns, not design or gameplay behavior

## Source Tree To Work In

Use:

- `Wordiculum/src`

Do not scan or patch packaged/build trees under `Wordiculum/build` or `Wordiculum/Output`.

## Checks To Run Repeatedly

```powershell
py -m pyright Wordiculum\src\main.py
py test_stuff/check_flet_wordiculum_api.py
```

The checker script is scoped to `Wordiculum/src`.

Also run a live warning pass before calling the work complete:

```powershell
cd Wordiculum\src
py -W default main.py
```

This catches runtime Flet deprecations that `pyright` and the custom checker do not guarantee.

## Recommended Order

### 1. Compare against the modern reference first

Before doing anything else, diff the target file against the already-modernised tree and extract only the Flet syntax changes.

Highest-value patterns to compare first:

```powershell
rg -n "ft\.(ElevatedButton|border\.all|border\.only|padding\.only|margin\.only|border_radius\.only)" backups\src Wordiculum\src
```

Expected modern forms:

- `ft.ElevatedButton` -> `ft.Button`
- `ft.border.all(...)` -> `ft.Border.all(...)`
- `ft.border.only(...)` -> `ft.Border.only(...)`
- `ft.padding.only(...)` -> `ft.Padding.only(...)`
- `ft.margin.only(...)` -> `ft.Margin.only(...)`
- `ft.border_radius.only(...)` -> `ft.BorderRadius.only(...)`

When using the class-style forms, check whether positional arguments also need to become keyword arguments:

- `ft.Padding.only(left=..., top=..., right=..., bottom=...)`
- `ft.Margin.only(left=..., top=..., right=..., bottom=...)`
- `ft.BorderRadius.only(top_left=..., top_right=..., bottom_right=..., bottom_left=...)`

### 2. Removed / renamed Flet symbols

Search:

```powershell
rg -n "ft\.alignment|ImageFit|on_resized|set_clipboard|get_clipboard|page\.open|page\.close|label_style=|blend_mode=0" Wordiculum\src
```

Likely migrations:

- `ft.alignment.*` -> `ft.Alignment.*`
- `ft.ImageFit.*` -> `ft.BoxFit.*`
- `page.on_resized` -> `page.on_resize`
- old clipboard methods -> async clipboard service
- old dialog open/close surface -> current dialog methods
- `label_style` -> `label_text_style`
- numeric blend mode -> explicit enum

### 3. Async surface fixes

Search:

```powershell
rg -n "clipboard|\.focus\(\)|dictionary_task|run_task" Wordiculum\src
```

Look for:

- clipboard calls that must be awaited
- event handlers that now need `page.run_task(...)`
- direct `focus()` calls that should be run through `page.run_task(...)`
- `await game.dictionary_task` without a `None` guard

### 4. Tabs / dialog / page surface cleanup

Search:

```powershell
rg -n "Tabs|tabs=|TabBar|TabBarView|AlertDialog" Wordiculum\src
```

Look for:

- old tabs assumptions that need current `TabBar` / `TabBarView`
- direct unsupported property assignment on `AlertDialog`
- dialog width/height that should actually be applied to content containers

### 5. Constructor / control typing cleanup

Search:

```powershell
rg -n "\.content\.controls|\.controls\[|\.spacing =|\.width =|\.height =|list\\[Container\\]" Wordiculum\src
```

Look for:

- `list[Container]` passed into `controls=...`
- access to `.content.controls` without narrowing the content type
- assignments to `.spacing`, `.width`, `.height` on controls that need narrowing first

### 6. Optional width/height and grid-state cleanup

Search:

```powershell
rg -n "page\.width|page\.height|gridstates\.grid|gridstates\.dice_grid|selected_positions" Wordiculum\src
```

Look for:

- direct arithmetic with `page.width/page.height`
- indexing into `game.gridstates.grid` before proving it exists
- control/layout calculations that need fallback dimensions

### 7. Real bug sweep

Search:

```powershell
rg -n "\.pop\(|show_snack|random\.shuffle\(|\[0\]|bgcolor = |get\(" Wordiculum\src
```

Check for the same classes of bugs found in `backups`:

- `.pop(control)` instead of `.remove(control)`
- helper return values ignored, then stale variables used later
- tuple-returning helper assigned to scalar property
- shuffle/index on missing data
- `.get(...)` called on values that might be `None`

## Rules While Patching

- patch one cluster at a time
- rerun both checks after every cluster
- rerun a live `py -W default main.py` launch before calling it done
- do not copy `backups` behavior blindly
- fix real bugs only where clearly independent of design

## Useful Known Patterns From Backups

- explicit `ft.Text(...)` construction in `show_snack()` helped remove major `pyright` cascades
- `list[ft.Control]` is often the right type for control collections
- `isinstance(..., ft.Column)` is often needed before touching `.content.controls`
- `isinstance(..., ft.Row)` is often needed before touching `.spacing`
- `isinstance(..., Countdown)` is often needed before touching timer fields
- width/height fallbacks should use stored dimensions when page values are optional

## Stop Condition

Do not move on from a patch cluster until:

- `pyright` does not regress
- `py test_stuff/check_flet_wordiculum_api.py` still passes
- runtime smoke still passes

Do not call the whole migration complete until:

- direct launch with `py -W default main.py` produces no Flet deprecation warnings
