# Responsive Landscape Layout — Design Spec

**Branch:** `feature/responsive-landscape`
**Date:** 2026-04-10
**Status:** Approved

---

## Goal

Replace the Steam Deck fixed-pixel layout with a single continuous responsive formula that works correctly on any landscape screen from 1280×800 upward (standard tablet, desktop, large monitor). No breakpoints — everything scales from actual page dimensions using clamped math.

---

## Target Range

| Screen | Width | Height |
|--------|-------|--------|
| Minimum | 1280px | 800px |
| Common desktop | 1920px | 1080px |
| Large/4K | 2560px | 1600px |

Portrait orientation is out of scope for this branch.

---

## Layout Structure

Two-column layout: **left panel** (game) + **right panel** (found words). Sidebar remains an overlay (unchanged behaviour). Scores pagelet and maze pagelet remain full-page overlays.

```
Page
├── main_content (left panel — game area)
│   ├── header row (sidebar toggle · logo · help button)
│   ├── score bar
│   ├── controls row (buttons · messages)
│   ├── grid_container (4×4 grid + progress bar)
│   ├── input row
│   └── word_list / stats box
├── right_stuff (right panel — found words, positioned absolute right=0)
├── sidebar (overlay, unchanged)
├── scores_pagelet (full-page overlay)
└── maze_pagelet (full-page overlay)
```

---

## Core Formula

All sizing derived from `page_width` and `page_height` as reported by Flet's resize event. The forced `min(width, height)` square approach is removed entirely.

```python
# Right panel
right_panel_w = max(300, min(int(page_width * 0.27), 520))

# Left panel
left_panel_w = page_width - right_panel_w

# Tile size — constrained by whichever axis is tighter
tile_from_h = (page_height - 420) / 4   # 420 = vertical budget for non-grid UI (estimate — tune during impl)
tile_from_w = (left_panel_w - 80) / 4   # 80 = left padding breathing room
tile_px = max(75, min(int(min(tile_from_h, tile_from_w)), 140))

# Grid
grid_w = 4 * tile_px + 3 * 5            # 4 tiles + 3 gaps of 5px
```

### Derived values at key screen sizes

| Screen | right_panel_w | left_panel_w | tile_px | grid_w |
|--------|--------------|--------------|---------|--------|
| 1280×800 | 346px | 934px | 95px | 395px |
| 1366×768 | 369px | 997px | 87px | 363px |
| 1600×900 | 432px | 1168px | 120px | 495px |
| 1920×1080 | 520px (cap) | 1400px | 140px (cap) | 575px |
| 2560×1600 | 520px (cap) | 2040px | 140px (cap) | 575px |

---

## Element Sizing Table

| Element | Formula | Range |
|---------|---------|-------|
| Tile size | `clamp(min(h-driven, w-driven), 75, 140)` | 75–140px |
| Grid width | `4 × tile_px + 15` | 315–575px |
| Right panel width | `clamp(page_width × 0.27, 300, 520)` | 300–520px |
| Left panel width | `page_width − right_panel_w` | 760–2040px |
| Left panel padding | 40px fixed | — |
| Logo width | `clamp(left_panel_w × 0.28, 200, 360)` | 200–360px |
| Score bars width | `left_panel_w × 0.85` | scales |
| Controls row width | `left_panel_w × 0.85` | scales |
| Sidebar width | `clamp(page_width × 0.22, 280, 440)` | 280–440px |
| Sidebar height | `page_height × 0.85` | scales |
| Scores pagelet | `page_width × page_height` | full page |
| Maze pagelet | `page_width × page_height` | full page |
| Progress bar height | `= grid_w` (square) | 315–575px |
| Right panel height | `page_height` | full height |

---

## Alignment

Game content within the left panel is **left-aligned** with a fixed 40px left padding. On wide screens, dead space accumulates to the right of the game column (between the game content and the right panel). This is intentional — the game occupies a consistent position rather than shifting as the window resizes.

---

## Dimension Detection

Replace the stored `page_dims` settings approach with live Flet dimensions:

- `wait_for_dimensions()` polls `page.width` / `page.height` directly (with short retry loop for initial render), falls back to `FALLBACK_WIDTH` / `FALLBACK_HEIGHT` if not yet available
- `on_resize()` uses `page.width` and `page.height` from the resize event — no more reading from settings
- `true_page_width` and `true_page_height` are set to actual dimensions (not forced to `min(w, h)`)
- `page_dims` is no longer written or read for layout purposes

---

## Removed / Changed from Master

| Item | Action | Reason |
|------|--------|--------|
| `mid_gap_logo` container (386px, left=450) | **Remove** | Steam Deck specific |
| `true_page_width = true_page_height = FALLBACK_HEIGHT` | **Remove** | Forced square — wrong for responsive |
| `tile_size` cap of 1500 / multiplier 1.85× | **Remove** | Replaced by new formula |
| `controls_layout.margin = ft.margin.only(left=-9)` | **Remove** | Steam Deck tuning |
| Logo `width = 380` | **Remove** | Replaced by formula |
| `right_stuff.width = 500` | **Replace** | Now `right_panel_w` from formula |
| `sidebar.width = 25% of FALLBACK_WIDTH` | **Replace** | Now `clamp(page_width × 0.22, 280, 440)` |
| `scores_pagelet` fixed 1920×1080 | **Replace** | Now `page_width × page_height` |
| `maze_pagelet` fixed dimensions | **Replace** | Now `page_width × page_height` |
| `main_content.width = FALLBACK_HEIGHT` | **Replace** | Now `left_panel_w` |
| `main_content.horizontal_alignment = START` | **Keep** | Left-align is correct |

---

## What Does Not Change

- Game logic, scoring, persistence, leaderboard — untouched
- Audio system — untouched
- Sidebar overlay behaviour — overlay, not push
- Controller / keyboard navigation — untouched
- Maze mode logic — untouched (UI dimensions updated only)
- Right panel content (found words list only)
- Stats box stays in left column (not moved to right panel)
- `FALLBACK_WIDTH` / `FALLBACK_HEIGHT` constants remain in config as fallback values

---

## Files Changed

| File | Changes |
|------|---------|
| `src/main.py` | `wait_for_dimensions`, `on_resize`, `set_container_widths`, pagelet sizing, sidebar sizing, logo width, mid_gap_logo removal |
| `src/config.py` | No changes required — constants kept as fallbacks |

---

## Out of Scope

- Portrait layout
- Screen sizes below 1280×800
- Sidebar push-layout (stays overlay)
- Additional right panel content
- Font size responsive scaling (existing logic sufficient)
