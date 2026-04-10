"""
Wordiculum

A Boggle-like word game using the Flet framework. Generates a 4x4 grid of letters;
players find words by connecting adjacent letters (including diagonals). Uses a Trie
data structure for efficient word finding. UI built with Flet for responsive interaction.
"""
import flet as ft
import pygame
import random
import math
import os
import json
import asyncio
import ast

from config import (
    LEADERBOARD_TERMS, API_KEY, URL_BASE, MODE_NAMES, VERS, CHANGE_LOG,
    CREDITTEXT, GRADIENT_MAP, VOWELS, FIRST_LETTER_REVEAL, NAMELIST,
    MEDAL_POINTS, RANK_TITLES, PRESTIGE_TITLES, PEERAGE_TITLES, ROLE_TITLES,
    WORDNET_PATH, BLITZTIMER, RUSHTIME, RUSH_MULTIPLIER, HINT_THRESHOLD,
    TIMEOUTLIMIT, MIN_DIM, FALLBACK_WIDTH, FALLBACK_HEIGHT, TILE_DIMS, TILE_DIM_FACTOR,
    PINK_MEDAL, PURPLE_MEDAL, GOLD_MEDAL, DIRECTION_ARROWS, DEFAULT_SETTINGS, AUDIO_ENABLED,
    MAZE_GRID_WIDTH, MAZE_GRID_HEIGHT,
)
from game_logic import (
    TrieNode, Trie, WordiculumGame, lookup_wordnet, fetch_definition,
    create_dictionary, has_definition,
)
from persistence import (
    get_persistent_storage_path, settings_f_path, encrypt_data, decrypt_data,
    load_settings, save_settings, debounced_save_settings, save_game_state,
    load_game_state, check_wordlist_update, deserialize_word_paths,
)
from leaderboard import (
    api_request, get_leaderboard, LeaderboardManager, verify_player,
    submit_word_to_api, submit_medals_to_leaderboard,
    submit_score_to_leaderboard,
)
from scoring import (
    group_medals, filter_valid_medals, is_between, calculate_titles,
    format_title_info, medal_colour,
)
from ui_helpers import (
    create_container, create_switch_with_label, create_icon_button,
    adjust_theme_shade, get_adjacent_positions, word_to_circles,
    case_insensitive_replace, close_snack, filter_found_words,
)
from maze_logic import MazeGame


def show_snack(page, text=None, bgcolor=None, content=None, bold=True, size=14, **kwargs):
    """Display a snackbar notification. Pass text for simple messages, or content for custom controls."""
    if content is None:
        content = ft.Text(
            text or "",
            size=size,
            weight=ft.FontWeight.BOLD if bold else None,
        )
    snack = ft.SnackBar(content=content, bgcolor=bgcolor, **kwargs)
    page.overlay[:] = [c for c in page.overlay if not isinstance(c, ft.SnackBar)]
    page.overlay.append(snack)
    snack.open = True
    page.update()
    return snack




class TileAnimations:
    def __init__(self):
        self.arrow_containers = {}  # Dictionary to store multiple arrow containers
        self.first_letter_container: ft.Container | None = None
        self.end_marker_container: ft.Container | None = None

    def get_arrow_container_id(self, i, j):
        """Generate a unique ID for each arrow container based on position"""
        return f"arrow_{i}_{j}"


# Create an instance of the class to store the containers
tile_animations = TileAnimations()


class Countdown(ft.Text):
    def __init__(self, seconds, on_complete=None):
        super().__init__(
            size=48,
            color=ft.Colors.BLUE_800,
            weight=ft.FontWeight.W_900,
            font_family="timerfont",
        )

        self.seconds = seconds
        self.on_complete = on_complete  # Callback when timer ends

    def did_mount(self):
        self.running = True
        run_task = getattr(self.page, "run_task", None)
        if run_task is not None:
            run_task(self.update_timer)

    def will_unmount(self):
        self.running = False

    async def update_timer(self):
        while self.seconds and self.running:
            mins, secs = divmod(self.seconds, 60)
            self.value = "{:02d}:{:02d}".format(mins, secs)
            self.update()
            await asyncio.sleep(1)
            self.seconds -= 1

        if self.running and self.on_complete:
            self.on_complete()  # Call the on_complete callback when timer ends


async def wait_for_dimensions(page):
    """
    Deck version: reads page_dims from settings and returns the shorter dimension
    for both width and height (grid column width = actual screen height = 1080).
    No polling, no dimension detection, no saveback.
    """
    settings = load_settings()
    stored_width, stored_height = settings["page_dims"]
    if stored_width >= MIN_DIM and stored_height >= MIN_DIM:
        dim = min(stored_width, stored_height)
        return dim, dim
    return FALLBACK_HEIGHT, FALLBACK_HEIGHT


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


def preload_ui():
    """
    Create a simple preloading UI to display while waiting for dimensions.
    """
    return ft.Container(
        content=ft.Text("THIS is Wordiculum... or it should be but the grid generating machine is reporting a NO LETTERS TO ARRANGE ERROR: REFILL LETTER TILES HOPPER. There must be a blockage in the random letters mixing chute. Please try flipping your screen around from portrait to landscape and then landscape to portrait to help shake them free.", size=20, weight=ft.FontWeight.BOLD, font_family="headersfont"
                        ),
        alignment=ft.Alignment.CENTER,
        expand=True,
    )


# Initialise pygame mixer once at import time — before ft.app() starts the event loop
pygame.mixer.pre_init(frequency=44100, size=-16, channels=2, buffer=512)
pygame.mixer.init()
pygame.mixer.set_num_channels(8)


_SPLASH_W, _SPLASH_H = 1920, 1080  # reference fullscreen dimensions


def _get_tile_srcs() -> list[str]:
    """Return Flet asset src paths for every PNG inside assets/tiles/."""
    try:
        tiles_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "tiles")
        return [
            f"tiles/{f}"
            for f in os.listdir(tiles_dir)
            if f.lower().endswith(".png")
        ]
    except Exception:
        return []


def _make_splash_tile(size: int, srcs: list[str]) -> ft.Container:
    """Create one image tile for the splash background."""
    src = random.choice(srcs) if srcs else ""
    return ft.Container(
        content=ft.Image(src=src, width=size, height=size),
        width=size,
        height=size,
        left=_SPLASH_W // 2 - size // 2,
        top=_SPLASH_H // 2 - size // 2,
        opacity=0,
        scale=ft.Scale(0.2),
        animate_opacity=ft.Animation(700, ft.AnimationCurve.EASE_IN_OUT),
        animate_scale=ft.Animation(2400, ft.AnimationCurve.EASE_OUT),
        animate_position=ft.Animation(2400, ft.AnimationCurve.EASE_OUT),
    )


async def _run_splash_tile(tile: ft.Container, srcs: list[str], dismissed: asyncio.Event, delay: float) -> None:
    """Lifecycle for one background tile: zoom outward, fade, repeat."""
    await asyncio.sleep(delay)
    size = tile.width or 80
    while not dismissed.is_set():
        # Pick a new random tile image each cycle
        if srcs:
            tile.content.src = random.choice(srcs)  # type: ignore[union-attr]

        # Reset to centre (no animation yet — opacity 0 so invisible)
        tile.left = _SPLASH_W // 2 - size // 2
        tile.top = _SPLASH_H // 2 - size // 2
        tile.scale = ft.Scale(0.2)
        tile.opacity = 0
        tile.update()

        await asyncio.sleep(0.05)  # let reset settle before triggering animation

        # Launch outward
        angle = random.uniform(0, 2 * math.pi)
        dist = random.uniform(250, 650)
        tile.left = _SPLASH_W // 2 + math.cos(angle) * dist - size // 2
        tile.top = _SPLASH_H // 2 + math.sin(angle) * dist - size // 2
        tile.scale = ft.Scale(random.uniform(1.2, 2.8))
        tile.opacity = random.uniform(0.45, 0.85)
        tile.update()

        await asyncio.sleep(2.4)  # travel time

        # Fade out
        tile.opacity = 0
        tile.update()
        await asyncio.sleep(0.7)


async def _run_flet_splash(page: ft.Page, settings: dict | None = None) -> None:
    """
    Arcade attract screen shown before the game UI is built.
    Blocks until the user presses any key or clicks.
    """
    dismissed = asyncio.Event()

    def _dismiss(e=None):
        dismissed.set()

    # --- Attract music ---
    _attract_playing = False
    if AUDIO_ENABLED and (settings is None or settings.get("sound_on", True)):
        _attract_path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "assets", "sounds", "attract.mp3"
        )
        if os.path.exists(_attract_path):
            pygame.mixer.music.load(_attract_path)
            pygame.mixer.music.set_volume(0.5)
            pygame.mixer.music.play(loops=-1)
            _attract_playing = True

    # --- Background tile layer ---
    _tile_srcs = _get_tile_srcs()
    tile_sizes = [50, 60, 70, 80, 90, 100, 60, 75, 55, 85, 65, 95, 70, 80, 60]
    tiles = [_make_splash_tile(s, _tile_srcs) for s in tile_sizes]
    tile_stack = ft.Stack(controls=tiles, expand=True)

    # --- Foreground UI ---
    logo_wrap = ft.Container(
        content=ft.Image(src="assets/animlogo.gif", width=700),
        alignment=ft.Alignment(0, 0),
        opacity=0,
        scale=ft.Scale(4),
        animate_opacity=ft.Animation(600, ft.AnimationCurve.EASE_OUT),
        animate_scale=ft.Animation(900, ft.AnimationCurve.BOUNCE_OUT),
    )
    subtitle = ft.Text(
        "A WORD DISCOVERY PUZZLE GAME",
        size=16,
        font_family="headersfont",
        color="#00ffcc",
        text_align=ft.TextAlign.CENTER,
        opacity=0,
        animate_opacity=ft.Animation(600, ft.AnimationCurve.EASE_IN),
    )
    pbar = ft.ProgressBar(value=0, width=500, color="#00d4ff", bgcolor="#0d0d2e")
    loading_label = ft.Text(
        "LOADING",
        size=18,
        font_family="headersfont",
        color="#ff0055",
        text_align=ft.TextAlign.CENTER,
    )
    progress_area = ft.Container(
        content=ft.Column(
            controls=[pbar, loading_label],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=12,
        ),
        opacity=0,
        animate_opacity=ft.Animation(500, ft.AnimationCurve.EASE_IN),
    )
    press_start = ft.Text(
        "PRESS START",
        size=30,
        weight=ft.FontWeight.BOLD,
        font_family="headersfont",
        color="#00ffcc",
        text_align=ft.TextAlign.CENTER,
        visible=False,
    )
    any_key_hint = ft.Text(
        "or press any key",
        size=14,
        color=ft.Colors.WHITE38,
        text_align=ft.TextAlign.CENTER,
        visible=False,
    )

    # Stack: dark bg → tiles → UI column
    splash = ft.Stack(
        controls=[
            ft.Container(bgcolor="#050510", expand=True, on_click=_dismiss),
            tile_stack,
            ft.Container(
                expand=True,
                on_click=_dismiss,
                content=ft.Column(
                    controls=[
                        ft.Container(expand=True),
                        logo_wrap,
                        ft.Container(height=16),
                        subtitle,
                        ft.Container(height=60),
                        progress_area,
                        ft.Container(
                            content=ft.Column(
                                controls=[press_start, any_key_hint],
                                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                                spacing=6,
                            ),
                            alignment=ft.Alignment(0, 0),
                        ),
                        ft.Container(expand=True),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    expand=True,
                ),
            ),
        ],
        expand=True,
    )

    page.controls.append(splash)
    page.update()

    prev_keyboard = page.on_keyboard_event
    page.on_keyboard_event = lambda e: _dismiss()

    # Kick off per-tile animation tasks (staggered starts)
    tile_tasks = [
        asyncio.create_task(_run_splash_tile(t, _tile_srcs, dismissed, i * 0.22))
        for i, t in enumerate(tiles)
    ]

    # Slam logo in
    await asyncio.sleep(0.05)
    logo_wrap.opacity = 1
    logo_wrap.scale = ft.Scale(1)
    logo_wrap.update()

    await asyncio.sleep(0.7)
    subtitle.opacity = 1
    subtitle.update()

    await asyncio.sleep(0.5)
    progress_area.opacity = 1
    progress_area.update()

    # Fake progress bar fills over ~3 seconds
    for i in range(1, 101):
        if dismissed.is_set():
            break
        pbar.value = i / 100
        pbar.update()
        await asyncio.sleep(0.03)

    if not dismissed.is_set():
        progress_area.visible = False
        progress_area.update()
        press_start.opacity = 1.0
        press_start.visible = True
        any_key_hint.visible = True
        page.update()

        while not dismissed.is_set():
            press_start.opacity = 0.0 if press_start.opacity else 1.0
            press_start.update()
            await asyncio.sleep(0.5)

    # Stop attract music and cancel tile tasks
    if _attract_playing:
        pygame.mixer.music.stop()

    for t in tile_tasks:
        t.cancel()

    splash.animate_opacity = ft.Animation(300, ft.AnimationCurve.EASE_OUT)
    splash.opacity = 0
    splash.update()
    await asyncio.sleep(0.35)

    page.on_keyboard_event = prev_keyboard
    page.controls.remove(splash)
    page.update()


async def main(page: ft.Page):
    """
    Main function to set up and run the Wordiculum game using Flet.

    Args:
        page (ft.Page): The Flet page object to build the UI on.

    This function initializes the game, sets up the UI components, and defines event handlers for user interactions.
    """

    # Set the page title and theme
    page.title = "Wordiculum: Experiment with words"
    # Load settings
    settings = load_settings()

    page.fonts = {
        "timerfont": "font/Famirids.ttf",
        "bigwordfont": "font/Fortzilla-Regular.ttf",
        "headersfont": "font/Oxanium-SemiBold.ttf",
        "mainfont": "font/Oxanium-Light.ttf",
        "dicefont": "font/Oxanium-ExtraBold.ttf",
        "arrows_font": "font/Kanit-ExtraBold.ttf",

    }

    page.theme = ft.Theme(font_family="mainfont")

    # Apply theme  from settings
    page.theme_mode = ft.ThemeMode.DARK if settings["theme"] == "dark" else ft.ThemeMode.LIGHT

    # Force fullscreen and declare preferred window size to the compositor.
    page.window.full_screen = True
    page.window.width = FALLBACK_WIDTH
    page.window.height = FALLBACK_HEIGHT
    page.update()

    # Get dimensions from settings (instant on Deck — reads from saved settings).
    page_width, page_height = await wait_for_dimensions(page)

    # Arcade attract screen — blocks until user presses any key/button.
    await _run_flet_splash(page, settings)

    page.padding = 13  # Set padding around the page content
    # page.window.width = 420
    # page.window.height = 730
    # Initialize the game instance

    def calculate_star_metrics(container_width):
        """
        Calculate optimal star size and spacing to fit 8 stars within container width
        container_width: width of the container
        size_divisor: divisor to determine star size (larger divisor = smaller stars)
        """
        # Calculate star size based on chosen divisor

        size_divisor = game.settings.star_size_divisor
        effective_divisor = 24 - size_divisor
        star_size = int(container_width / effective_divisor)

        spacing = int((container_width - (8 * star_size)) / 7)

        return star_size, spacing

    def on_resize(e):
        """
        Handles the resize event of the page.
        This function adjusts the dimensions of the game grid and tiles based on the
        new dimensions of the page. It updates the grid view and recalculates the 
        tile dimensions to ensure they fit within the new page size. Additionally, 
        it updates the grid with the current game state and refreshes the page.
        Args:
            e: The event object containing information about the resize event.
        """
        def get_page_dimensions():
            """Deck: always return fixed dims from settings or fallback."""
            settings = load_settings()
            stored_width, stored_height = settings["page_dims"]
            if stored_width >= MIN_DIM and stored_height >= MIN_DIM:
                dim = min(stored_width, stored_height)
                return dim, dim
            return FALLBACK_HEIGHT, FALLBACK_HEIGHT

        # Get and set dimensions
        width, height = get_page_dimensions()

        game.gridstates.true_page_width = width
        game.gridstates.true_page_height = height

        # Update container widths based on new dimensions
        set_container_widths()

        # Deck: always landscape tile size
        tile_size = int(round(game.gridstates.true_page_width * 1.85, 0))
        if tile_size > 1200:
            tile_size = 1200
        if tile_size < 1000:
            tile_size = 1000
        _tile_px = int(round(tile_size / 16, 0)) * 1.3  # rendered px per tile
        _gw = int(4 * _tile_px + 3 * 5)                 # 4 tiles + 3 spacing gaps
        _cw = _gw + 76                                    # unified left-column width

        input_row.width = _cw

        # Update stored tile dimensions
        game.gridstates.letter_tile_dims = [tile_size, 1.3]
        grid_container.width = _cw   # tight around grid + progress bar (no centering gap)

        # Clear and reset grid view controls
        grid_view.controls.clear()
        grid_view.width = _gw

        # Calculate valid next positions if there are selected positions
        valid_next = None
        if game.gridstates.selected_positions:
            valid_next = [(pos, direction) for pos, direction in get_adjacent_positions(
                game.gridstates.selected_positions[-1][0],
                game.gridstates.selected_positions[-1][1]
            )]

        # Deck: found words + stats live in a single RHS column so they
        # share the available height instead of being positioned independently.
        _right_w = 500
        _stats_h = 260
        _viewport_h = page.height or page.window.height or FALLBACK_HEIGHT
        _right_gap = 5
        _available_right_h = max(320, int(_viewport_h) - 10)
        _found_h = max(120, _available_right_h - _stats_h - _right_gap)
        _logo_w = 386
        _logo_left = 450

        right_stuff.visible = not scores_pagelet.visible
        right_stuff.width = _right_w
        right_stuff.height = _available_right_h
        duplicate_found_words_container.width = _right_w
        duplicate_found_words_container.height = _found_h

        duplicate_word_list.width = _right_w
        duplicate_word_list.height = _stats_h

        mid_gap_logo.visible = not scores_pagelet.visible
        mid_gap_logo.left = _logo_left
        mid_gap_logo.height = _available_right_h

        word_list.visible = False
        found_words_container.visible = False

        page.update()

        # Update grid display with current game state
        update_grid(
            grid_view,
            game.gridstates.grid,
            game.gridstates.dice_grid,
            selected_positions=game.gridstates.selected_positions,
            highlighted_positions=set(),
            valid_next=valid_next
        )

        # Update big word progress display
        big_word_progress_updater(do_proc=True)

    page.on_resize = on_resize

    def set_container_widths():
        """
        Adjusts UI container dimensions and settings based on window size and device constraints.
        This function handles responsive design by:
        1. Setting game settings based on switch values
        2. Calculating appropriate widths and heights for UI elements based on window dimensions
        3. Adjusting font sizes and spacing for different screen sizes
        4. Setting dimensions for:
            - Sidebar
            - Letter tiles
            - Found words container 
            - Progress bars
            - Dialog boxes
            - Score displays
            - Star decorations
            - Grid layout
        The function ensures the UI remains usable across different screen sizes while maintaining
        proportional relationships between elements.
        Global Variables Used:
            MIN_DIM: Minimum dimension threshold for width/height calculations
        Key Calculations:
            - Sidebar width: 25-45% of window width depending on orientation
            - Letter tile dimensions: Based on window height and ph_const (1.1-1.3)
            - Font sizes: Adjusted for screens above/below 600px height
            - Container heights: 8.5-12% of page height depending on screen size
            - Star decorations: Sized proportionally to title image width
        Side Effects:
            - Updates multiple UI container dimensions
            - Triggers page updates
            - Updates grid view layout
        """
        # Set animation and UI element visibility preferences from switch states
        game.settings.do_animations = do_anim_switch.value
        game.settings.show_dice_nums = dicenums_switch.value
        game.settings.show_alt_paths = altpath_switch.value
        game.settings.show_score_bubbles = score_bubble_switch.value

        # Deck: fixed landscape dimensions
        width_holder = FALLBACK_WIDTH
        height_holder = FALLBACK_HEIGHT

        # Sidebar: always landscape (25%)
        sidebarwidthval = int(round(width_holder * 0.25, 0))

        # Set title image width
        if width_holder >= 450:
            imgtitle.width = 380  # Larger for Deck TV display
        else:
            imgtitle.width = int(round(width_holder * 0.55, 0))

        # Set height proportion constant based on window height
        if height_holder > 750:
            ph_const = 1.3  # Larger constant for taller windows
        else:
            ph_const = 1.1  # Smaller constant for shorter windows

        # Deck: always landscape tile size
        tile_size = int(round(game.gridstates.true_page_width * 1.85, 0))
        if tile_size > 1200:
            tile_size = 1200
        if tile_size < 1000:
            tile_size = 1000

        # Store letter tile dimensions for later use
        game.gridstates.letter_tile_dims = [tile_size, ph_const]

        # Tile-based grid dimensions — keeps progress bar height matched to actual grid
        _tile_px = int(round(tile_size / 16, 0)) * ph_const
        _gw = int(4 * _tile_px + 3 * 5)  # 4 tiles + 3 spacing gaps (grid is square)
        _cw = _gw + 76                     # unified left-column width
        full_grid_height = _gw             # 4×4 grid is square so height == width

        # Adjust font sizes based on window height
        if height_holder > 600:
            score_display.size = 20
            found_words_display.size = 16
            found_words_display2.size = 16
        else:
            score_display.size = 16
            found_words_display.size = 12
            found_words_display2.size = 12

        # Progress bar matches actual grid height
        outer_container.height = full_grid_height
        markers_container.height = full_grid_height
        progress_stack.height = full_grid_height

        # Calculate width for containers — all derived from tile-based _gw/_cw
        main_content.width = game.gridstates.true_page_width
        main_content.alignment = ft.Alignment.TOP_LEFT
        main_content.padding = ft.Padding.only(left=55)
        found_words_container.height = full_grid_height/2
        # Set widths for various UI containers
        sidebar.width = sidebarwidthval
        found_words_container.width = _cw
        if isinstance(found_words_container.content, ft.Column):
            found_words_container.content.width = _cw
        if isinstance(word_list.content, ft.Column):
            word_list.content.width = _cw
        word_list.width = _cw
        word_list.height = full_grid_height/2
        slider_container.width = int(round(game.gridstates.true_page_width/2))
        dialog_width = int(round(game.gridstates.true_page_width * 0.95, 0))
        playstyle_width = int(round(game.gridstates.true_page_width * 0.8, 0))
        if isinstance(settings_dialog.content, ft.Container):
            settings_dialog.content.width = dialog_width
        if isinstance(playstyle_dialog.content, ft.Container):
            playstyle_dialog.content.width = playstyle_width
        more_settings_container.width = int(round(sidebarwidthval * 0.3, 0))
        play_style_container.width = int(round(sidebarwidthval * 0.3, 0))
        share_container.width = int(round(sidebarwidthval * 0.3, 0))
        load_container.width = int(round(sidebarwidthval * 0.3, 0))

        # Set padding and widths for bottom section
        bottom_section.padding = ft.Padding.only(left=sidebarwidthval*0.1)
        bottom_section.width = int(round(sidebarwidthval * 0.95, 0))

        # Set widths for score-related containers — match the grid content area
        score_stack.width = _cw
        score_vis_container.width = _cw
        score_display_container.width = _cw
        score_visualiser.width = _cw
        hint_visualiser.width = _cw
        score_under.width = _cw
        score_display.width = _cw

        # Set sidebar height
        sidebar.height = int(round(height_holder * .85, 0))

        # scores pagelet sizing
        scores_pagelet.width = FALLBACK_WIDTH
        scores_pagelet.alignment = ft.Alignment.TOP_CENTER
        scores_pagelet.height = FALLBACK_HEIGHT
        scores_tabs.width = int(round(FALLBACK_WIDTH * 0.96, 0))
        scores_tabs.height = int(round(FALLBACK_HEIGHT * 0.9, 0))
        # scores_tabs.grid_items.width = int(round(game.gridstates.true_page_height * 0.4, 0))
        playerdetails.width = int(round(FALLBACK_WIDTH * 0.96, 0))

        # Update detailed help dialog dimensions if it exists
        try:
            if detailed_help in page.overlay:
                if isinstance(detailed_help.content, ft.Container):
                    detailed_help.content.height = int(
                        round(height_holder * 0.8, 0))
                    detailed_help.content.width = int(round(width_holder * 0.8, 0))
        except (AttributeError, TypeError, NameError):
            pass

        # Set found words container height based on window height
        if height_holder > 600:
            container_height = game.gridstates.true_page_height * \
                0.12  # Larger height for taller screens
        else:
            container_height = game.gridstates.true_page_height * \
                0.085  # Smaller height for shorter screens
        found_words_container.height = container_height

        # Calculate star size and spacing metrics
        starsize, star_spacing = calculate_star_metrics(imgtitle.width)

        # Update star spacing in logo stack
        if isinstance(logostack.controls[1], ft.Row):
            logostack.controls[1].spacing = star_spacing
        if isinstance(logostack.controls[2], ft.Row):
            logostack.controls[2].spacing = star_spacing

        # Update dimensions for all stars
        for star in top_row_stars + bottom_row_stars:
            star.width = starsize
            star.height = starsize
            if isinstance(star.content, ft.Image):
                star.content.width = starsize
                star.content.height = starsize
            star.update()

        # Calculate and set score display font size
        scoresize = round(game.gridstates.true_page_width/20, 0)
        scoresize = max(14, min(20, scoresize))  # Clamp between 14 and 20
        score_display.size = scoresize

        # Update control layout dimensions
        main_header_row.width = _cw
        controls_layout.width = _cw
        controls_layout.margin = ft.Margin.only(
                                                    left = -9,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = 0,
                                                )
        buttonmessagecontainer.width = _cw
        page.update()

        # Update big word progress
        big_word_progress_updater()

        # Create new grid view with updated dimensions
        grid_view = ft.Column(
            spacing=5,
            controls=[],
            width=int(round(game.gridstates.true_page_width * 0.4, 0)),
            expand=True
        )

        # Update grid display and refresh page
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)
        page.update()

    # Initialize main game instance
    game = WordiculumGame()

    # Controller/gamepad navigation state.
    # 'active' shows the cursor; first arrow key press activates it.
    controller_cursor = {"active": False, "row": 1, "col": 1}
    sidebar_nav = {"focus": 0}   # sidebar D-pad focus index (active when sidebar.visible)
    dialog_nav  = {"focus": 0}   # playstyle dialog D-pad focus index
    _focus_stack: list[str] = [] # keyboard focus stack — top entry owns all key events

    # Maze mode state
    maze_state = {
        "game": None,          # MazeGame instance, created fresh per game
        "selected": [],        # list of (row, col) — current path; [0] is always current_tile
        "cursor": None,        # (row, col) controller cursor, or None
        "par_task": None,      # asyncio.Task for background bfs_optimal
        "history": [],         # list of (row, col) — previous current_tile positions for retreat
        "solution_viewing": False,  # True when stepping through the solution path
        "solution_step": 0,         # current step index in solution_path
        "btn_mode": False,       # True when button-focus mode is active
        "btn_focus": 0,          # index into _MAZE_BTN_LABELS (0-5)
        "dialog_open": False,    # True while win result dialog is visible
        "dialog_focus": 1,       # index into maze_state["dialog_buttons"]
        "dialog_buttons": [],    # ft.TextButton refs set by show_maze_win
    }

    # Set initial page dimensions
    game.gridstates.true_page_width = page_width
    game.gridstates.true_page_height = page_height

    # Load high score from settings for current game mode
    game.scores.highscoreval = int(
        settings["high_score"][game.settings.playstyle])

    # Load game settings from saved settings
    # Min word length
    game.settings.word_length_min = settings["word_length_min"]
    # Restore method preference
    game.settings.restore_method = settings["restore_method"]
    # Auto-find plurals setting
    game.settings.plurals = settings["find_plurals"]
    # Show longest word length
    game.settings.longest = settings["reveal_longest"]
    # Star size setting
    game.settings.star_size_divisor = settings["star_size_divisor"]
    # Searchlight effect size
    game.settings.searchlight_divisor = settings["searchlight_divisor"]

    # Set responsive design constants based on screen size
    if game.gridstates.true_page_width > 750:
        ph_const = 1.3  # Height proportion constant for larger screens
    else:
        ph_const = 1.1  # Height proportion constant for smaller screens

    # Calculate title image width based on screen size
    if game.gridstates.true_page_width >= 450:
        imgw = 270  # Fixed width for larger screens
    else:
        # Proportional width for smaller screens
        imgw = int(round(game.gridstates.true_page_width * 0.55, 0))

    # Set container heights and font sizes based on screen height
    if game.gridstates.true_page_height > 600:
        container_height = game.gridstates.true_page_height * \
            0.12  # Taller container for larger screens
        foundwords = 16  # Larger font for found words on bigger screens
    else:
        container_height = game.gridstates.true_page_height * \
            0.085  # Shorter container for smaller screens
        foundwords = 12  # Smaller font for found words on smaller screens

    # Calculate score display font size based on screen width
    scoresize = round(page_width/20, 0)
    if scoresize < 14:
        scoresize = 14  # Minimum font size
    if scoresize > 20:
        scoresize = 20  # Maximum font size

    # UI Components

    # Create title image component
    imgtitle = ft.Image(
        src="wordiculumsmall.png",
        width=imgw,
        fit=ft.BoxFit.CONTAIN,
    )

    # Wrap title image in container
    imgtitle_container = ft.Container(imgtitle)

    # Create score display text component
    score_display = ft.Text(
        f"Score: {game.scores.total_score}",
        size=scoresize,
        font_family="headersfont",
        width=game.gridstates.true_page_width*0.85,
        text_align=ft.TextAlign.CENTER,
        max_lines=1,
        overflow=ft.TextOverflow.ELLIPSIS,
        height=30
    )

    # Create progress bars for score visualization

    # Main score progress bar
    score_visualiser = ft.ProgressBar(
        bgcolor=ft.Colors.TRANSPARENT,
        color=ft.Colors.TERTIARY_CONTAINER,
        value=0.05,
        height=30,
        width=game.gridstates.true_page_width*0.85,
        border_radius=10,
    )

    # Hint threshold indicator
    hint_visualiser = ft.ProgressBar(
        bgcolor=ft.Colors.INDIGO_400,
        color=ft.Colors.PRIMARY_CONTAINER,
        value=1,
        height=30,
        width=game.gridstates.true_page_width*0.85,
        border_radius=10,
    )

    # Progress bar for score animations
    score_under = ft.ProgressBar(
        bgcolor=ft.Colors.TRANSPARENT,
        color=ft.Colors.YELLOW_700,
        value=0.04,
        height=30,
        width=game.gridstates.true_page_width*0.85,
        border_radius=10,
    )

    # Container for score display
    score_display_container = ft.Container(
        content=score_display,
        width=game.gridstates.true_page_width*0.85,
        border=ft.Border.all(1, ft.Colors.ON_TERTIARY_CONTAINER),
        border_radius=10,
        alignment=ft.Alignment.CENTER,
        height=30,
    )

    # Container for score visualizer
    score_vis_container = ft.Container(
        content=score_visualiser,
        width=game.gridstates.true_page_width*0.85,
        alignment=ft.Alignment.CENTER,
        height=30,
        border_radius=10,
    )

    # Stack all score components together
    score_stack_controls: list[ft.Control] = [
        score_under,
        score_visualiser,
        score_display_container,
    ]
    if game.settings.playstyle == 0:
        score_stack_controls.insert(0, hint_visualiser)

    score_stack = ft.Stack(
        controls=score_stack_controls,
        width=game.gridstates.true_page_width*0.85,
        alignment=ft.Alignment.CENTER,
        height=30,
    )

    manager = LeaderboardManager()

    playtext = ft.Text("Click on a player for more detail")
    medalrow = ft.Row(
        controls=[
            ft.Image(
                src="star_gold.png",
                width=20,
                height=20,
                opacity=0
            )], width=game.gridstates.true_page_width, expand=True, wrap=True, auto_scroll=True)

    playerdetails = ft.Container(
        content=ft.Column(
            controls=[
                playtext,
                medalrow
            ],
            alignment=ft.MainAxisAlignment.CENTER
        ),
        padding=10,
        margin=ft.Margin.only(
                                                    left = 0,
                                                    top = 5,
                                                    right = 0,
                                                    bottom = 0,
                                                ),
    )

    async def copy_account_info_to_clipboard(page, manager):
        """Copy UUID and nickname to clipboard for backup purposes"""
        uuid = manager.settings.get('uuid')
        nickname = manager.settings.get('nickname')

        if not uuid:
            show_snack(page, "No UUID found. Please opt in to the leaderboard first.", bold=False, action="OK")
            return

        # Format the data in a way that's both human-readable and machine-parsable
        account_info = f"WORDICULUM_ACCOUNT_INFO\nUUID: {uuid}\nNickname: {nickname}"

        # Copy to clipboard
        await page.clipboard.set(account_info)

        # Show confirmation
        show_snack(page, "Account info copied to clipboard. Save this information in a secure place (email to yourself, notes app, etc.)", bold=False, action="OK")

    async def restore_account_info_from_clipboard(page, manager, update_display_fn, opt_in_switch):
        """Restore UUID and nickname from clipboard with server verification"""

        # Generic dialog close function
        def close_dialog(e, dialog_to_close):
            dialog_to_close.open = False
            page.update()

        try:
            # Get clipboard content
            clipboard_text = await page.clipboard.get()
            if not clipboard_text:
                raise ValueError("Clipboard is empty.")

            # Check if it's our formatted account info
            if not clipboard_text.startswith("WORDICULUM_ACCOUNT_INFO"):
                invalid_format_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Invalid Format"),
                    content=ft.Text(
                        "Invalid account info format. Please copy the exact text that was provided when you backed up your account."),
                    actions=[
                        ft.TextButton("OK", on_click=lambda e: close_dialog(
                            e, invalid_format_dialog))
                    ],
                )
                page.overlay.append(invalid_format_dialog)
                invalid_format_dialog.open = True
                page.update()
                return

            # Parse the data
            lines = clipboard_text.strip().split('\n')
            uuid = None
            nickname = None

            for line in lines:
                if line.startswith("UUID: "):
                    uuid = line[6:].strip()
                elif line.startswith("Nickname: "):
                    nickname = line[10:].strip()

            if not uuid:
                missing_uuid_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Missing UUID"),
                    content=ft.Text(
                        "Could not find UUID in the clipboard data."),
                    actions=[
                        ft.TextButton("OK", on_click=lambda e: close_dialog(
                            e, missing_uuid_dialog))
                    ],
                )
                page.overlay.append(missing_uuid_dialog)
                missing_uuid_dialog.open = True
                page.update()
                return

            # Helper function to complete the restoration process
            def complete_restore():
                # Update settings
                manager.settings['uuid'] = uuid
                if nickname:
                    manager.settings['nickname'] = nickname
                manager.settings['leaderboardoptin'] = True
                manager.save_settings()

                # Show success dialog
                success_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Success"),
                    content=ft.Text(
                        f"Account restored successfully!\nUUID: {uuid}\nNickname: {nickname}"),
                    actions=[
                        ft.TextButton(
                            "OK", on_click=lambda e: close_dialog(e, success_dialog))
                    ],
                )

                # Update any UI elements that display account info
                update_display_fn(opt_in_switch.value)

                page.overlay.append(success_dialog)
                success_dialog.open = True
                page.update()

            # Verify with server
            success, message = verify_player(uuid, nickname)

            if not success:
                # UUID verification failed
                verify_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Verification Failed"),
                    content=ft.Text(f"{message}\n\n Sorry!"),
                    actions=[
                        ft.TextButton(
                            "Damn :(", on_click=lambda e: close_dialog(e, verify_dialog))
                    ],
                )
                page.overlay.append(verify_dialog)
                verify_dialog.open = True
                page.update()
                return
            else:
                # Verification successful
                complete_restore()

        except Exception as e:
            # Show error dialog
            error_dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Error"),
                content=ft.Text(f"Error: {e}"),
                actions=[
                    ft.TextButton(
                        "OK", on_click=lambda e: close_dialog(e, error_dialog))
                ],
            )
            page.overlay.append(error_dialog)
            error_dialog.open = True
            page.update()

    async def get_player_stats_and_medals(e, player_uuid, playtext, player):

        clicked_container = e.control
        # clicked_container.data = clicked_container.content

        # Check if we're already showing the detailed view
        if hasattr(clicked_container, 'data') and clicked_container.data is not None:
            # We're in detailed view, switch back to original
            clicked_container.content = clicked_container.data
            clicked_container.data = None
            playtext.value = "Click on a player for more detail"
            medalrow.controls.clear()
            page.update()
            return

        clicked_container.data = clicked_container.content

        queries = [
            ('Get Player Stats', {'type': 'stats', 'player_id': player_uuid}),
            ('Get Player Medals', {'type': 'medals', 'player_id': player_uuid})
        ]

        results = {}
        for name, params in queries:
            result, error = api_request(params=params)
            if result:
                results[name] = result
            await asyncio.sleep(0.05)  # Small delay between requests

        # Extract the relevant data
        player_stats = results.get('Get Player Stats', {}).get('stats', [])
        api_total_score = next(
            (stat['total_score'] for stat in player_stats if stat['player_id'] == player_uuid), 0)
        medals = results.get('Get Player Medals', {}).get('medals', [])

        # Calculate total score by summing up all medal scores
        calculated_total_score = sum(medal.get('score', 0) for medal in medals)

        # Use the calculated score if the API total score is 0
        total_score = calculated_total_score if api_total_score < calculated_total_score else api_total_score
        page.update()
        medalrow.controls.clear()

        # Add new medal images to medalrow

        goldcount, purpcount, pinkcount = 0, 0, 0
        for medal in medals:
            goldcount += sum(value == 'gold' for value in medal.values())
            purpcount += sum(value == 'purple' for value in medal.values())
            pinkcount += sum(value == 'pink' for value in medal.values())

        goldx5 = goldcount % 5
        goldint = int((goldcount-goldx5) / 5)
        purpx5 = purpcount % 5
        purpint = int((purpcount-purpx5) / 5)
        pinkx5 = pinkcount % 5
        pinkint = int((pinkcount-pinkx5) / 5)

        truemeds = []
        for _ in range(0, goldint):
            truemeds.append('star_goldx5.png')
        for _ in range(0, goldx5):
            truemeds.append('star_gold.png')
        for _ in range(0, purpint):
            truemeds.append('star_purplex5.png')
        for _ in range(0, purpx5):
            truemeds.append('star_purple.png')
        for _ in range(0, pinkint):
            truemeds.append('star_pinkx5.png')
        for _ in range(0, pinkx5):
            truemeds.append('star_pink.png')

        for medal in truemeds:
            medalrow.controls.append(
                ft.Image(
                    src=medal,
                    width=20 if 'x5' in medal else 13,
                    height=20 if 'x5' in medal else 13,
                )
            )

        playtext.value = f"{player} Total Score: {total_score}."
        # Update the UI

        new_content = ft.Column(
            controls=[
                ft.Text(f"{player}", size=16, weight=ft.FontWeight.BOLD),
                ft.Text(f"Total Score: {total_score}", size=14),
                ft.Text(f"Gold Medals: {goldcount}", size=12),
                ft.Text(f"Purple Medals: {purpcount}", size=12),
                ft.Text(f"Pink Medals: {pinkcount}", size=12),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            spacing=5
        )
        clicked_container.content = new_content

        page.update()

    def get_theme_bgcolor():
        """Get the current theme-appropriate background color"""
        text = ft.Colors.SURFACE_TINT if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.ON_SURFACE
        back = ft.Colors.BLUE_GREY_800 if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.BLUE_GREY_100
        return back, text

    def create_scores_pagelet():
        def create_score_grid(mode_id, icon, color, show_total_scores=False):
            # Get leaderboard data with ranking type parameter
            ranking_type = 'total_score' if show_total_scores else 'high_score'
            ranking_text = 'Total Score' if show_total_scores else 'High Score'
            result, error = get_leaderboard(
                mode_id, API_KEY, ranking_type=ranking_type)
            scores = []
            if not error and result and result['status'] == 'success':
                scores = result.get('scores', [])
            bg_color, _ = get_theme_bgcolor()
            grid_items: list[ft.Control] = [
                # Personal Best Card
                ft.Container(
                    content=ft.Column(
                        controls=[
                            ft.Icon(icon, size=40, color=color),
                            ft.Text("Personal Best", size=16,
                                    weight=ft.FontWeight.BOLD),
                            ft.Text(
                                f"{ranking_text}: {manager.settings.get('high_score', [0, 0, 0])[mode_id-1]}",
                                size=15
                            ),
                        ],
                        alignment=ft.MainAxisAlignment.CENTER,
                        spacing=5
                    ),
                    bgcolor=bg_color,
                    border=ft.Border.all(1, color),
                    border_radius=10,
                    padding=20,
                    height=70,
                )
            ]

            # Add top 10 global scores
            for i, score in enumerate(scores[:10], 1):
                medal_color = {
                    1: ft.Colors.YELLOW_ACCENT_400,
                    2: ft.Colors.WHITE70,
                    3: ft.Colors.ORANGE_400
                }.get(i, ft.Colors.LIGHT_BLUE_300)
                player_uuid = score['player_id']

                # Create controls list for the column
                column_controls: list[ft.Control] = [
                    ft.Icon(ft.Icons.EMOJI_EVENTS, size=30, color=medal_color),
                    ft.Text(f"#{i} Global", size=13,
                            weight=ft.FontWeight.BOLD),
                    ft.Text(score['nickname'], size=11),
                    ft.Text(f"{ranking_text}: {score['score']}", size=10),
                ]

                # Only add medals count for Classic mode
                if mode_id == 1:
                    column_controls.append(
                        ft.Text(f"Medals: {score['medals_count']}", size=10))

                grid_items.append(
                    ft.Container(
                        content=ft.Column(
                            controls=column_controls,
                            alignment=ft.MainAxisAlignment.CENTER,
                            spacing=5
                        ),
                        bgcolor=bg_color,
                        border_radius=10,
                        padding=20,
                        on_click=lambda e, uuid=player_uuid, player=score['nickname']: page.run_task(
                            get_player_stats_and_medals, e, uuid, playtext, player),
                    )
                )

            runz = 4  # Deck: always landscape

            return ft.GridView(
                expand=True,
                runs_count=2,
                max_extent=int(round(game.gridstates.true_page_width / runz)),
                child_aspect_ratio=0.75,
                spacing=20,
                run_spacing=20,
                controls=grid_items,
                height=game.gridstates.true_page_height*2,
                width=game.gridstates.true_page_width*3,
                padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = game.gridstates.true_page_height
                                                )
            )

        def refresh_scores(e):
            # First load the latest settings to get updated high scores
            settings = load_settings()
            manager.settings = settings  # Update the manager's settings with fresh data
            # Update each tab's content
            if isinstance(scores_tabs.content, ft.Column):
                tabs_view = scores_tabs.content.controls[1]  # TabBarView
                if isinstance(tabs_view, ft.TabBarView):
                    tabs_view.controls[0] = create_mode_container(
                        "Classic", 1, ft.Icons.EMOJI_EVENTS, ft.Colors.PINK_300)
                    tabs_view.controls[1] = create_mode_container(
                        "Blitz", 2, ft.Icons.BOLT, ft.Colors.BLUE)
                    tabs_view.controls[2] = create_mode_container(
                        "Rush", 3, ft.Icons.TIMER, ft.Colors.GREEN)
            status_text.color = txt_col
            page.update()

        def create_mode_container(mode_name, mode_id, icon, color):
            """Handle toggle switch changes"""
            def toggle_ranking_type(e, mode_id):
                game.settings.show_total_scores = e.control.value  # Store the state
                refresh_scores(None)  # Refresh the display
            ranking_switch: ft.Switch | None = None
            if mode_id == 1:  # Only for Classic mode
                ranking_switch = ft.Switch(
                    label=" High/Total Score",
                    label_text_style=ft.TextStyle(size=11,),
                    # Get stored state
                    value=getattr(game.settings, 'show_total_scores', False),
                    on_change=lambda e: toggle_ranking_type(e, mode_id),
                    height=18
                )
                header_row = ft.Row(
                    controls=[
                        ft.Text(f"{mode_name} Mode", size=16,
                                weight=ft.FontWeight.BOLD),
                        ranking_switch,
                        ft.IconButton(
                            icon=ft.Icons.REFRESH,
                            on_click=refresh_scores
                        )
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                )
            else:
                header_row = ft.Row(
                    controls=[
                        ft.Text(f"{mode_name} Mode", size=16,
                                weight=ft.FontWeight.BOLD),
                        ft.IconButton(
                            icon=ft.Icons.REFRESH,
                            on_click=refresh_scores
                        )
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                )

            return ft.Container(
                content=ft.Column(
                    controls=[
                        playerdetails,
                        header_row,
                        create_score_grid(mode_id, icon, color,
                                          ranking_switch.value if ranking_switch is not None else False)
                    ]
                )
            )

        bg, txt_col = get_theme_bgcolor()
        status_text = ft.Text(
            "visit www.wordiculum.com to see the full leaderboard", color=txt_col,)
        status_text2 = ft.TextButton(
            "Link to Leaderboard",
            style=ft.ButtonStyle(
                color=ft.Colors.ON_PRIMARY, bgcolor=ft.Colors.ON_PRIMARY_CONTAINER),
            on_click=lambda _: page.launch_url("https://www.wordiculum.com"))

        status_msgs = ft.Column(
            controls=[
                ft.Container(
                    content=ft.ResponsiveRow(
                        controls=[
                            status_text,
                            status_text2
                        ],
                        spacing=10
                    ),
                    padding=10,
                )
            ],
            height=130,
            tight=True
        )

        nickname_field = ft.TextField(label="Nickname", visible=False,
                                      bgcolor=ft.Colors.LIGHT_GREEN_500,
                                      color=ft.Colors.BLACK45, min_lines=2,
                                      text_style=ft.TextStyle(
                                          color=ft.Colors.BLACK, weight=ft.FontWeight.BOLD),
                                      label_style=ft.TextStyle(
                                          color=ft.Colors.BLACK45, weight=ft.FontWeight.BOLD),
                                      focused_border_color=ft.Colors.WHITE, focused_border_width=3)
        nickname_submit = ft.Button(
            "Submit",
            visible=False,
            bgcolor=ft.Colors.GREEN_500,
            color=ft.Colors.BLACK,
            style=ft.ButtonStyle(
                text_style=ft.TextStyle(
                    weight=ft.FontWeight.BOLD,
                )
            )
        )

        nicknamecontainer = ft.Container(
            content=ft.ResponsiveRow(
                controls=[nickname_field, nickname_submit],
                spacing=10,
                height=30, width=game.gridstates.true_page_width*2, expand=True
            ), padding=ft.Padding.only(
                                                    left = 2,
                                                    top = 5,
                                                    right = 2,
                                                    bottom = 5
                                                ),
        )

        s_uuid = ft.Text(f"UUID: {manager.settings.get('uuid', 'None')}")
        s_nick = ft.Text(
            f"Nickname: {manager.settings.get('nickname', 'None')}")
        s_opted = ft.Text(
            f"Opted In: {manager.settings.get('leaderboardoptin', False)}")

        # Create the settings status Text widget
        settings_status = ft.Container(content=ft.Column(controls=[
            s_uuid,
            s_nick,
            s_opted]
        ))

        def update_settings_display(optinn):
            s_uuid.value = f"UUID: {manager.settings.get('uuid', 'None')}"
            s_nick.value = f"Nickname: {manager.settings.get('nickname', 'None')}"
            s_opted.value = f"Opted In: {manager.settings.get('leaderboardoptin', False)}"

            # Simplified color assignment logic
            s_uuid.color = ft.Colors.ERROR if s_uuid.value == 'UUID: None' else ft.Colors.GREEN_700 if optinn else ft.Colors.PRIMARY
            s_nick.color = ft.Colors.ERROR if s_nick.value == 'Nickname: None' else ft.Colors.GREEN_700 if optinn else ft.Colors.PRIMARY
            s_opted.color = ft.Colors.ERROR if s_opted.value == 'Opted In: false' else ft.Colors.GREEN_700 if optinn else ft.Colors.PRIMARY

            page.update()

        optinn = manager.settings['leaderboardoptin']
        update_settings_display(optinn)

        def handle_opt_in_change(e):
            opt_in_switch.value = e.data == "true"
            if opt_in_switch.value and consent_box.value:
                opt_in_status = True
                # Opting in
                status_text.value = "Opting into leaderboard..."
                page.update()

                # This handles both None and non-existent cases
                if not manager.settings.get('uuid'):
                    status_text.value = "Generating UUID..."
                    page.update()

                    new_uuid = manager.get_unique_uuid()
                    if new_uuid:
                        manager.settings['uuid'] = new_uuid
                        opt_in_status = True
                        status_text.value = f"UUID generated successfully: {new_uuid}\nPlease enter a nickname."
                        nickname_field.visible = True
                        status_text2.visible = False
                        delete_button.visible = False
                        nickname_submit.visible = True
                        nicknamecontainer.height = 120
                        page.update()
                    else:
                        status_text.value = "Failed to generate UUID. Check network connection."
                        opt_in_switch.value = False
                        page.update()
                else:
                    status_text.value = "Already opted in with UUID: " + \
                        manager.settings['uuid']
                    opt_in_status = True                    # This handles both None and non-existent cases
                    if not manager.settings.get('nickname'):
                        opt_in_status = True
                        nickname_field.visible = True
                        status_text2.visible = False
                        nickname_submit.visible = True
                        nicknamecontainer.height = 120
                        status_text.value += "\nPlease enter a nickname."
                        page.update()
                page.run_task(nickname_field.focus)
            else:
                # Opting out
                status_text.value = "Opted out of leaderboard"
                nickname_field.visible = False
                nickname_submit.visible = False
                nicknamecontainer.height = 30
                opt_in_status = False
                opt_in_switch.value = False
                manager.save_settings()
                page.update()

            manager.settings['leaderboardoptin'] = opt_in_status
            manager.save_settings()
            # This handles both None and non-existent cases
            delete_button.visible = bool(manager.settings.get('uuid'))
            update_settings_display(opt_in_switch.value)
            page.update()

        terms = ft.Text(
            value="please read the leaderboard terms & conditions at the bottom of this page and tick the 'I consent' box before opting in",
            selectable=True,
            weight=ft.FontWeight.NORMAL,
            size=14,
        )

        the_terms = ft.Markdown(
            value=LEADERBOARD_TERMS,
            selectable=True,
        )

        opt_in_switch = ft.Switch(
            label="Opt in to Leaderboard",
            value=bool(manager.settings.get('leaderboardoptin')),
            on_change=handle_opt_in_change
        )

        consent_box = ft.Checkbox(
            label="I consent", value=True if opt_in_switch.value else False)

        def check_nickname(e):
            nickname = nickname_field.value.strip()
            if not nickname:
                status_text.value = "Please enter a nickname"
                page.update()
                return

            result, error = api_request(post_data={
                "type": "register",
                "player_id": manager.settings.get('uuid'),
                "nickname": nickname,
                "opted_in": True
            })

            if error:
                status_text.value = f"Error checking nickname: {error}"
            elif result and result.get('status') == 'success':
                manager.settings['nickname'] = nickname
                manager.save_settings()
                nickname_field.visible = False
                nickname_submit.visible = False
                status_text.value = "Nickname set successfully!"
                delete_button.visible = True
                status_text2.visible = True
            else:
                status_text.value = "Nickname already taken. Please choose another."

            update_settings_display(opt_in_switch.value)
            page.update()

        nickname_field.on_submit = check_nickname
        nickname_submit.on_click = check_nickname

        sub_meds = ft.Button("submit medals")
        sub_scores = ft.Button("submit scores")

        manual_submits = ft.Container(content=ft.Column(controls=[
            sub_meds,
            sub_scores],
            spacing=10,
            height=90, width=game.gridstates.true_page_width*2, expand=True
        ),  # height=60, width=game.gridstates.true_page_width*2, expand = True,
        )

        sub_meds.on_click = lambda e: submit_medals_to_leaderboard(manager)
        sub_scores.on_click = lambda e: submit_score_to_leaderboard(game, manager, force=True)

        def handle_delete_data(e):
            def close_dlg(e):
                dlg.open = False
                page.update()

            def confirm_delete(e):
                dlg.open = False
                page.update()

                success, message = manager.scrub_player_data()
                if success:
                    status_text.value = "Data deleted successfully"
                    opt_in_switch.value = False
                    nickname_field.visible = False
                    update_settings_display(opt_in_switch.value)
                else:
                    status_text.value = f"Error: {message}"
                page.update()

            dlg = ft.AlertDialog(
                modal=True,
                title=ft.Text("Confirm Delete"),
                content=ft.Text(
                    "This will permanently delete all your leaderboard data. This cannot be undone. Are you sure?"),
                actions=[
                    ft.TextButton("Cancel", on_click=close_dlg),
                    ft.TextButton("Delete", on_click=confirm_delete),
                ],
                actions_alignment=ft.MainAxisAlignment.END,
            )

            page.overlay.append(dlg)
            dlg.open = True

            page.update()

        delete_button = ft.Button(
            "Delete My Data",
            color=ft.Colors.RED_400,
            on_click=handle_delete_data,
            visible=manager.settings.get('uuid') is not None
        )


# Add these buttons to your leaderboard settings UI
        UUIDbackup_button = ft.Button(
            "Backup Account Info",
            on_click=lambda _: page.run_task(copy_account_info_to_clipboard, page, manager),
            icon=ft.Icons.BACKUP
        )

        UUIDrestore_button = ft.Button(
            "Restore Account Info",
            on_click=lambda _: page.run_task(restore_account_info_from_clipboard,
                page,
                manager,
                update_settings_display,  # Pass the function as a parameter
                opt_in_switch
            ),
            icon=ft.Icons.RESTORE
        )

        # Add these buttons to your settings container
        settings_container = ft.Container(
            content=ft.Column(
                controls=[
                    # ... existing controls ...
                    ft.Divider(),
                    ft.Text("Account Backup & Restore",
                            size=16, weight=ft.FontWeight.BOLD),
                    ft.Column([UUIDbackup_button, UUIDrestore_button]),
                    ft.Text("If your account gets unlinked, use these buttons to backup and restore your account information.",
                            size=12, italic=True)
                ]
            )
        )

        scores_tab_controls: list[ft.Control] = [
            create_mode_container(
                "Classic", 1, ft.Icons.EMOJI_EVENTS, ft.Colors.PINK_300),
            create_mode_container(
                "Blitz", 2, ft.Icons.BOLT, ft.Colors.BLUE),
            create_mode_container(
                "Rush", 3, ft.Icons.TIMER, ft.Colors.GREEN),
            ft.GridView(
                expand=True,
                runs_count=1,
                max_extent=int(round(game.gridstates.true_page_width)),
                child_aspect_ratio=0.1,
                spacing=20,
                run_spacing=20,
                controls=[
                    ft.Container(
                        content=ft.Column(
                            [
                                status_msgs,
                                ft.Divider(height=9, thickness=3),
                                terms,
                                opt_in_switch,
                                ft.Divider(height=9, thickness=3),
                                nicknamecontainer,
                                ft.Divider(height=9, thickness=3),
                                delete_button,
                                ft.Divider(height=9, thickness=3),
                                settings_container,
                                ft.Text("Settings Status:",
                                        weight=ft.FontWeight.BOLD),
                                settings_status,
                                ft.Divider(height=9, thickness=3),
                                manual_submits,
                                ft.Divider(height=9, thickness=3),
                                the_terms,
                                consent_box
                            ],
                            spacing=10,
                        ),
                        bgcolor=bg,
                        border_radius=10,
                        padding=20,
                    )
                ],
                height=game.gridstates.true_page_height*3,
                width=game.gridstates.true_page_width*3,
                padding=ft.Padding.only(
                    left=0,
                    top=0,
                    right=0,
                    bottom=game.gridstates.true_page_height*1.5
                )
            )
        ]

        score_tab_view = ft.TabBarView(expand=True, controls=[])
        score_tab_view.controls = [
            create_mode_container(
                "Classic", 1, ft.Icons.EMOJI_EVENTS, ft.Colors.PINK_300),
            create_mode_container(
                "Blitz", 2, ft.Icons.BOLT, ft.Colors.BLUE),
            create_mode_container(
                "Rush", 3, ft.Icons.TIMER, ft.Colors.GREEN),
            ft.GridView(
                expand=True,
                runs_count=1,
                max_extent=int(round(game.gridstates.true_page_width)),
                child_aspect_ratio=0.1,
                spacing=20,
                run_spacing=20,
                controls=[
                    ft.Container(
                        content=ft.Column(
                            [
                                status_msgs,
                                ft.Divider(height=9, thickness=3),
                                terms,
                                opt_in_switch,
                                ft.Divider(height=9, thickness=3),
                                nicknamecontainer,
                                ft.Divider(height=9, thickness=3),
                                delete_button,
                                ft.Divider(height=9, thickness=3),
                                settings_container,
                                ft.Text("Settings Status:",
                                        weight=ft.FontWeight.BOLD),
                                settings_status,
                                ft.Divider(height=9, thickness=3),
                                manual_submits,
                                ft.Divider(height=9, thickness=3),
                                the_terms,
                                consent_box
                            ],
                            spacing=10,
                        ),
                        bgcolor=bg,
                        border_radius=10,
                        padding=20,
                    )
                ],
                height=game.gridstates.true_page_height*3,
                width=game.gridstates.true_page_width*3,
                padding=ft.Padding.only(
                    left=0,
                    top=0,
                    right=0,
                    bottom=game.gridstates.true_page_height*1.5
                )
            )
        ]

        scores_tabs = ft.Tabs(
            selected_index=0,
            animation_duration=300,
            length=4,
            expand=1,
            content=ft.Column(
                expand=True,
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab(label="Classic"),
                            ft.Tab(label="Blitz"),
                            ft.Tab(label="Rush"),
                            ft.Tab(label="Leaderboard Settings"),
                        ]
                    ),
                    score_tab_view
                ]
            )
        )

        scores_pagelet = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.IconButton(
                                icon=ft.Icons.CLOSE,
                                on_click=lambda e: [setattr(scores_pagelet, 'visible', False),
                                                    setattr(
                                    main_content, 'visible', True),
                                    on_resize(None),
                                    page.update()]
                            ),
                            ft.Text("High Scores", size=22,
                                    weight=ft.FontWeight.BOLD),
                        ],
                        alignment=ft.MainAxisAlignment.START,
                        spacing=12,
                    ),
                    scores_tabs
                ],
                expand=True  # Add this
            ),
            bgcolor=ft.Colors.SURFACE,
            border_radius=10,
            padding=20,
            visible=False,
            expand=True,  # Add this
            height=FALLBACK_HEIGHT,
            width=FALLBACK_WIDTH,
        )

        return scores_pagelet, scores_tabs, refresh_scores

    scores_pagelet, scores_tabs, refresh_scores = create_scores_pagelet()

    # ── Maze mode pagelet ──────────────────────────────────────────────────────
    maze_turn_display = ft.Text(
        "Turns: 0  |  Best: —",
        size=22,
        weight=ft.FontWeight.BOLD,
        text_align=ft.TextAlign.CENTER,
    )
    maze_input_display = ft.Text(
        "",
        size=20,
        text_align=ft.TextAlign.CENTER,
    )
    maze_solution_step_display = ft.Text(
        "",
        size=18,
        weight=ft.FontWeight.W_500,
        text_align=ft.TextAlign.CENTER,
    )
    maze_grid_view = ft.Column(controls=[], spacing=4, tight=True)

    _no_focus_overlay = ft.ButtonStyle(overlay_color=ft.Colors.TRANSPARENT)
    maze_undo_btn = ft.IconButton(
        icon=ft.Icons.UNDO,
        tooltip="Undo last tile in current path",
        on_click=lambda e: maze_undo(),
        style=_no_focus_overlay,
    )
    maze_submit_btn = ft.FilledButton(
        "Submit",
        on_click=lambda e: page.run_task(check_maze_move),
        style=_no_focus_overlay,
    )
    maze_retreat_btn = ft.FilledButton(
        "Retreat +1",
        tooltip="Go back one move (+1 turn penalty)",
        on_click=lambda e: maze_retreat(),
        style=_no_focus_overlay,
    )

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

    maze_solution_row = ft.Row(
        controls=[
            ft.IconButton(
                icon=ft.Icons.ARROW_BACK,
                tooltip="Previous word",
                on_click=lambda e: maze_solution_prev(),
            ),
            ft.Container(
                content=maze_solution_step_display,
                expand=True,
                alignment=ft.Alignment(0, 0),
            ),
            ft.IconButton(
                icon=ft.Icons.ARROW_FORWARD,
                tooltip="Next word",
                on_click=lambda e: maze_solution_next(),
            ),
            ft.FilledButton(
                "Done",
                tooltip="Close solution view",
                on_click=lambda e: exit_solution_view(),
            ),
        ],
        alignment=ft.MainAxisAlignment.CENTER,
        vertical_alignment=ft.CrossAxisAlignment.CENTER,
        visible=False,
    )

    maze_restart_btn = ft.IconButton(
        icon=ft.Icons.REPLAY,
        tooltip="Restart (same grid)",
        on_click=lambda e: restart_maze_game(),
        style=_no_focus_overlay,
    )
    maze_shuffle_btn = ft.IconButton(
        icon=ft.Icons.SHUFFLE,
        tooltip="New map",
        on_click=lambda e: page.run_task(new_maze_game),
        style=_no_focus_overlay,
    )
    maze_quit_btn = ft.IconButton(
        icon=ft.Icons.CLOSE,
        tooltip="Quit maze",
        on_click=lambda e: close_maze_pagelet(),
        style=_no_focus_overlay,
    )

    maze_pagelet = ft.Container(
        content=ft.Column(
            controls=[
                # Header row: title | turns/best | action buttons
                ft.Row(
                    controls=[
                        ft.Text("Maze Mode", size=22, weight=ft.FontWeight.BOLD),
                        maze_turn_display,
                        ft.Row(
                            controls=[
                                maze_restart_btn,
                                maze_shuffle_btn,
                                maze_quit_btn,
                            ],
                            spacing=0,
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
                ),
                # The 12x6 grid
                ft.Row(
                    controls=[maze_grid_view],
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                # Gameplay controls (hidden during solution view)
                maze_gameplay_row,
                # Solution navigation (shown during solution view)
                maze_solution_row,
            ],
            spacing=12,
            expand=True,
        ),
        bgcolor=ft.Colors.SURFACE,
        border_radius=10,
        padding=20,
        visible=False,
        expand=True,
        height=FALLBACK_HEIGHT,
        width=FALLBACK_WIDTH,
    )
    # ── End maze pagelet ───────────────────────────────────────────────────────

    def toggle_scores_pagelet(e):
        on_resize(None)
        scores_pagelet.visible = not scores_pagelet.visible
        main_content.visible = not main_content.visible
        if sidebar.visible:
            toggle_sidebar()
        refresh_scores(None)
        on_resize(None)
        page.update()

    def open_maze_pagelet():
        """Show the maze pagelet, hide main game UI."""
        if sidebar.visible:
            toggle_sidebar()
        main_content.visible = False
        right_stuff.visible = False
        maze_pagelet.visible = True
        page.update()
        page.run_task(new_maze_game)

    def close_maze_pagelet():
        """Hide the maze pagelet, restore main game UI. Cancels background BFS task."""
        if maze_state["par_task"] is not None and not maze_state["par_task"].done():
            maze_state["par_task"].cancel()
            maze_state["par_task"] = None
        maze_state["game"] = None
        maze_state["selected"] = []
        maze_state["cursor"] = None
        maze_state["history"] = []
        maze_state["solution_viewing"] = False
        maze_state["solution_step"] = 0
        maze_state["btn_mode"] = False
        maze_state["btn_focus"] = 0
        maze_state["dialog_open"] = False
        maze_state["dialog_buttons"] = []
        maze_state["dialog_focus"] = 1
        maze_gameplay_row.visible = True
        maze_solution_row.visible = False
        maze_pagelet.visible = False
        main_content.visible = True
        right_stuff.visible = True
        on_resize(None)
        page.update()

    def maze_undo():
        """Remove the last tile from the path (cannot undo past the start tile)."""
        sel = maze_state["selected"]
        if len(sel) > 1:
            sel.pop()
            _maze_update_input_display()
            update_maze_grid()
            page.update()

    def maze_retreat():
        """Go back one completed move, costing 1 extra turn."""
        mg = maze_state["game"]
        if mg is None:
            return
        history = maze_state["history"]
        if not history:
            show_snack(page, "No previous move to retreat to.")
            return
        mg.current_tile = history.pop()
        mg.turns_taken += 1
        maze_state["selected"] = [mg.current_tile]
        maze_state["cursor"] = mg.current_tile
        _maze_update_input_display()
        update_maze_grid()
        best_str = f"{mg.optimal_turns}" if mg.optimal_turns is not None else "—"
        maze_turn_display.value = f"Turns: {mg.turns_taken}  |  Best: {best_str}"
        show_snack(page, f"Retreated — turn {mg.turns_taken}")
        page.update()

    def restart_maze_game():
        """Restart on the same grid: reset player to start, clear turns/history."""
        mg = maze_state["game"]
        if mg is None:
            return
        # Cancel any in-flight par task
        if maze_state["par_task"] is not None and not maze_state["par_task"].done():
            maze_state["par_task"].cancel()
        mg.current_tile = mg.start_tile
        mg.turns_taken = 0
        maze_state["selected"] = [mg.start_tile]
        maze_state["cursor"] = mg.start_tile
        maze_state["history"] = []
        exit_solution_view()
        _maze_update_input_display()
        update_maze_grid()
        best_str = f"{mg.optimal_turns}" if mg.optimal_turns is not None else "—"
        maze_turn_display.value = f"Turns: 0  |  Best: {best_str}"
        page.update()

    def enter_solution_view():
        """Switch to solution step-through mode."""
        mg = maze_state["game"]
        if mg is None or not mg.solution_path:
            show_snack(page, "No solution available yet — wait for Best to calculate.")
            return
        maze_state["solution_viewing"] = True
        maze_state["solution_step"] = 0
        maze_gameplay_row.visible = False
        maze_solution_row.visible = True
        _render_solution_step()
        page.update()

    def exit_solution_view():
        """Return from solution view to gameplay (or idle) mode."""
        maze_state["solution_viewing"] = False
        maze_state["solution_step"] = 0
        maze_gameplay_row.visible = True
        maze_solution_row.visible = False
        # Restore grid to current game state
        update_maze_grid()
        page.update()

    def _render_solution_step():
        """Render the grid for the current solution step."""
        mg = maze_state["game"]
        if mg is None:
            return
        step = maze_state["solution_step"]
        solution = mg.solution_path
        if not solution:
            return
        word, tile_path = solution[step]
        display_word = word.replace("*", "qu")
        maze_solution_step_display.value = (
            f"Word {step + 1} of {len(solution)}: {display_word.upper()}"
        )
        # Render grid highlighting this word's path
        tile_w, tile_h = _maze_tile_dims()
        rows = []
        path_set = set(tile_path)
        start_tile = tile_path[0]
        end_tile = tile_path[-1]
        for r in range(MAZE_GRID_HEIGHT):
            row_tiles = []
            for c in range(MAZE_GRID_WIDTH):
                pos = (r, c)
                letter = mg.grid[r][c].replace("*", "qu")
                if pos == start_tile:
                    bgcolor = ft.Colors.BLUE_400
                elif pos == end_tile:
                    bgcolor = ft.Colors.GREEN_400
                elif pos in path_set:
                    bgcolor = ft.Colors.AMBER_200
                elif pos == mg.exit_tile:
                    bgcolor = ft.Colors.GREEN_900
                else:
                    bgcolor = ft.Colors.GREY_800
                tile = ft.Container(
                    content=ft.Text(
                        letter,
                        size=max(10, tile_w // 3),
                        weight=ft.FontWeight.BOLD,
                        text_align=ft.TextAlign.CENTER,
                        color=ft.Colors.WHITE,
                    ),
                    width=tile_w,
                    height=tile_h,
                    bgcolor=bgcolor,
                    border_radius=tile_h * 0.3,
                )
                row_tiles.append(tile)
            rows.append(ft.Row(controls=row_tiles, spacing=3, tight=True))
        maze_grid_view.controls = rows

    def maze_solution_prev():
        """Step back one word in the solution view."""
        if maze_state["solution_step"] > 0:
            maze_state["solution_step"] -= 1
            _render_solution_step()
            page.update()

    def maze_solution_next():
        """Step forward one word in the solution view."""
        mg = maze_state["game"]
        if mg is None:
            return
        if maze_state["solution_step"] < len(mg.solution_path) - 1:
            maze_state["solution_step"] += 1
            _render_solution_step()
            page.update()

    def on_input_change(e):
        """
        Handle changes to the word input field and update found words display.

        Args:
            e (ft.ControlEvent): The input change event
        """

        current_input = word_input.value.lower()

        # Filter words based on current input
        filtered_words = filter_found_words(
            current_input, game.words.found_words)

        # Format the display text
        if current_input:
            # Show current input and matching words
            display_text = f"Current input: {current_input}\nMatching found words: {', '.join(filtered_words)}"
        else:
            # Show all found words when input is empty
            display_text = "Found words: " + ", ".join(filtered_words)

        # Update the found words display
        sync_found_words(display_text)
        page.update()

    # Word Input Field
    word_input = ft.TextField(
        label="Enter word",  # Label for the input field
        expand=True,  # Allow the input field to take up available horizontal space
        disabled=True,
    )

    # Message Display (for feedback like "Found word" or "Word not in list")
    message_display = ft.Text(
        "",  # Initialize with an empty message
        color=ft.Colors.GREEN,  # Default text color
    )

    # Found Words Display Title
    found_words_display = ft.Text(
        "Found words:",  # Initial text indicating where found words will be listed
        size=foundwords,  # Font size based on screen size
    )
    # Found Words Display Title
    found_words_display2 = ft.Text(
        "Found words:",  # Initial text indicating where found words will be listed
        size=foundwords,  # Font size based on screen size
    )

    # Container for Displaying Found Words
    found_words_container = ft.Container(
        content=ft.Column(
            # Initialize with the found words title
            controls=[found_words_display],
            scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content exceeds container height
            spacing=6,  # Space between elements in the column
            width=int(
                round(game.gridstates.true_page_width * 0.98, 0)
            ),  # Set width to 98% of page width for responsiveness
            expand=True,  # Allow the container to expand vertically
        ),
        height=container_height,  # Fixed height based on screen size
        border=ft.Border.all(1, ft.Colors.GREY_400),  # Set border properties
        border_radius=3,  # Rounded corners for the container
        padding=ft.Padding.only(
                                                    left = 8,
                                                    top = 4,
                                                    right = 8,
                                                    bottom = 0
                                                ),  # Padding inside the container
        margin=ft.Margin.only(
                                                    left = 3,
                                                    top = 3,
                                                    right = 3,
                                                    bottom = 3,
                                                ),  # Margin above the container
    )

    # Grid Display (4x4 letter grid)
    grid_view = ft.Column(
        spacing=5,  # Space between grid rows
        controls=[],  # Will be populated dynamically by `update_grid`
        width=int(
            round(game.gridstates.true_page_width * 0.4, 0)),
        expand=True

    )

    async def submit_new_word(word: str) -> tuple[bool, str]:
        """
        Submit a new word for potential inclusion in the wordlist.

        Args:
            word (str): The word to submit

        Returns:
            tuple[bool, str]: (success, message)
            - success: True if validation passed, False if failed
            - message: Description of result or error
        """
        # Normalize the word
        word = word.lower().strip()

        # Check if word is already in wordlist
        if word in game.full_dict:
            return False, f"'{word}' is already in the wordlist"

        # Get word definitions
        try:
            if not has_definition(word, WORDNET_PATH):
                return False, f"No valid definitions found for '{word}'"
        except Exception as e:
            return False, f"Error checking definitions: {str(e)}"

        # Submit to API
        result, error = submit_word_to_api(word, API_KEY)

        if error:
            return False, f"API error: {error}"

        if result and result['status'] == 'success':
            # Update local dictionary with all words added (including qu/* variants)
            if 'added_words' in result:
                for added_word in result['added_words']:
                    game.full_dict.add(added_word)
                    game._trie.insert(added_word)
            return True, f"Successfully added word(s) to dictionary: {', '.join(result['added_words'])}"
        else:
            error_message = result.get('message', 'Unknown error') if result else 'Unknown error'
            return False, f"API error: {error_message}"

    def create_settings_switch(setting_key, label_text, dynamic_label=False, custom_change_handler=None):
        """
        Create a settings switch with its label and container.

        Args:
            setting_key (str): Key to access/store the setting in settings dictionary
            label_text (str): Text to display below the switch
            dynamic_label (bool): Whether the label should update based on switch state
            custom_change_handler (function): Optional custom handler for switch changes

        Returns:
            tuple: (Container, Switch, Label) - The created UI components
        """
        # Create the switch with initial value from settings
        switch = ft.Switch(
            value=settings[setting_key],
            height=20,
            width=30
        )

        # Create the label below the switch
        label = ft.Text(
            label_text,
            size=11,
            text_align=ft.TextAlign.CENTER,
            weight=ft.FontWeight.W_500,
        )

        def default_change_handler(e):
            """
            Default handler for switch changes if no custom handler provided.
            Updates settings and label text if dynamic_label is True.
            """
            settings[setting_key] = bool(switch.value)
            debounced_save_settings(settings)
            switch.value = settings[setting_key]
            if dynamic_label:
                label.value = f"Animations {'On' if switch.value else 'Off'}"
            page.update()

        # Assign either custom or default change handler
        switch.on_change = custom_change_handler or default_change_handler

        # Return components wrapped in a column container
        return ft.Column(
            controls=[switch, label],
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=5,
        ), switch, label

    def animations_change_handler(e):
        """
        Custom handler for animations switch changes.
        Updates settings, label text, and animation states of UI components.

        Args:
            e: Event object containing the switch control
        """
        # Update settings and save
        settings["do_animations"] = bool(e.control.value)
        debounced_save_settings(settings)
        e.control.value = settings["do_animations"]

        # Update label text
        do_anim_label.value = f"Animations {'On' if e.control.value else 'Off'}"

        # Update game settings
        game.settings.do_animations = e.control.value

        # Collect all animation containers that are currently on the page
        containers = [
            container for container in tile_animations.arrow_containers.values()
            if container and container.page
        ] + [
            container for container in [tile_animations.first_letter_container, tile_animations.end_marker_container]
            if container and container.page
        ]

        # Update animation settings for all containers
        for container in containers:
            container.scale = 0.5 if e.control.value else 1  # Set initial scale
            container.animate_scale = (
                ft.Animation(900, ft.AnimationCurve.BOUNCE_OUT)
                if e.control.value else None
            )
            container.update()

        # Update grid display
        update_grid(
            grid_view,
            game.gridstates.grid,
            game.gridstates.dice_grid,
            selected_positions=game.gridstates.selected_positions,
        )
        page.update()

    def make_visual_setting_handler(setting_key, label_widget, label_format, game_attr):
        """Factory for switch handlers that update a setting, label, game attr, and refresh the grid."""
        def handler(e):
            settings[setting_key] = bool(e.control.value)
            debounced_save_settings(settings)
            e.control.value = settings[setting_key]
            label_widget.value = label_format.format('On' if e.control.value else 'Off')
            setattr(game.settings, game_attr, e.control.value)
            update_grid(
                grid_view,
                game.gridstates.grid,
                game.gridstates.dice_grid,
                selected_positions=game.gridstates.selected_positions,
            )
            page.update()
        return handler

    # Create animation switch container and components
    anim_switch_container, do_anim_switch, do_anim_label = create_settings_switch(
        "do_animations", "Animations On", dynamic_label=True, custom_change_handler=animations_change_handler
    )

    # Create dice numbers switch container and components
    dicenums_switch_container, dicenums_switch, dicenums_label = create_settings_switch(
        "show_dice_nums", "Show Dice IDs", dynamic_label=True
    )
    dicenums_switch.on_change = make_visual_setting_handler(
        "show_dice_nums", dicenums_label, "Dice IDs {}", "show_dice_nums")

    # Create alternate path switch container and components
    altpath_switch_container, altpath_switch, altpath_label = create_settings_switch(
        "show_alt_paths", "Show Alternate Path(s)", dynamic_label=True
    )
    altpath_switch.on_change = make_visual_setting_handler(
        "show_alt_paths", altpath_label, "Show Alt Path: {}", "show_alt_paths")

    # Create score bubbles switch container and components
    score_bubble_switch_container, score_bubble_switch, score_bubble_label = create_settings_switch(
        "show_score_bubbles", "Show Score Bubbles", dynamic_label=True
    )
    score_bubble_switch.on_change = make_visual_setting_handler(
        "show_score_bubbles", score_bubble_label, "Score Bubbles: {}", "show_score_bubbles")

    # Create sound on/off switch
    def sound_change_handler(e):
        settings["sound_on"] = bool(sound_switch.value)
        debounced_save_settings(settings)
        sound_label.value = f"Sound {'On' if settings['sound_on'] else 'Off'}"
        if AUDIO_ENABLED:
            if settings["sound_on"]:
                if pygame.mixer.music.get_busy():
                    pygame.mixer.music.unpause()
                else:
                    pygame.mixer.music.play(loops=-1)
            else:
                pygame.mixer.music.pause()
        page.update()

    sound_switch_container, sound_switch, sound_label = create_settings_switch(
        "sound_on", "Sound On", dynamic_label=True, custom_change_handler=sound_change_handler
    )

    # Create auto-focus switch container and components
    focus_switch_container, focus_switch, focus_label = create_settings_switch(
        "auto_focus", "Auto-focus input"
    )

    # Create dead letters switch container and components
    deadletter_container, dead_switch, dead_label = create_settings_switch(
        "dead_letters", "Show Dead Letters"
    )
    # Initialize dead letters reveal setting from saved settings
    game.settings.dead_reveal = settings["dead_letters"]

    # Create game mode switch container and components
    game_modes_container, game_mode_switch, gm_label = create_settings_switch(
        "show_max_score", "Show Max Score"
    )

    # Create settings label
    settings_label = ft.Text(
        "More Settings",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    def update_settings_icon(helpiconswitch=True):
        """
        Update the settings icon's disabled state based on the game state.
        Also updates play style icon and help/hint icon states.

        Args:
            helpiconswitch (bool): Whether to update the help icon appearance
        """
        settings_icon.disabled = game.state  # Disable settings during active game
        # Disable game mode changes during active game
        play_style_icon.disabled = game.state

        # Update help/hint icon if requested
        if helpiconswitch:
            # Show question mark if hints not available, lightbulb if hints are available
            toggle_button2.icon = ft.Icons.QUESTION_MARK if not game.settings.hinting else ft.Icons.LIGHTBULB_OUTLINE_ROUNDED
            toggle_button2.tooltip = "Game Play Guide"
        page.update()  # Refresh UI

    # Deck: fixed landscape dimensions
    width_holder = FALLBACK_WIDTH
    height_holder = FALLBACK_HEIGHT
    sidebarwidthval = int(round(width_holder * 0.25, 0))  # always landscape 25%

    async def share_grid():
        """
        Share current game grid by copying to clipboard.
        For active games, resets found words and score to allow fresh start.
        For completed games, uses saved share state.
        """
        try:
            if game.state:
                # Get current game state but reset progress
                sharevals = load_game_state()
                if sharevals is None:
                    raise ValueError("No active game state to share.")
                sharevals['found_words'] = {('', ())}  # Clear found words
                sharevals['total_score'] = 0  # Reset score
                sharevals['selected_positions'] = []  # Clear selections
                sharevals['current_word'] = ""  # Clear current word
                sharevals['remaining_words'] = {
                    ('', ())}  # Clear remaining words
                sharevals['letter_usage'] = {}  # Clear letter usage

                encrypted = encrypt_data(str(sharevals), gridshare=True)
                await page.clipboard.set(str(encrypted))
            else:
                # Load and share saved share state
                sharevals = load_game_state(filename="assets/share_state.json")
                if sharevals is None:
                    raise ValueError("No saved share state available.")
                encrypted = encrypt_data(str(sharevals), gridshare=True)
                await page.clipboard.set(str(encrypted))
            grid_notify = f"Grid copied to Clipboard. Paste this in to your messaging app of choice to share."
        except Exception:
            grid_notify = f"Error copying grid to Clipboard."

        # Show notification
        show_snack(page, grid_notify, bgcolor=ft.Colors.SURFACE_TINT)

    def report_removed(number, value_of):
        """
        Report how many words were removed due to having no dictionary definition.

        Args:
            number (int): Number of words removed
            value_of (int): Total point value of removed words
        """
        try:
            if number is not None and number > 0:
                show_snack(page, f"{number} word(s) with no definition removed. They were worth {value_of} points!", bgcolor=ft.Colors.SURFACE_TINT)
        except (TypeError, ValueError):
            return

    def show_dead_letters():
        """
        Update the set of grid positions that contain dead letters 
        (letters not used in any remaining possible words).
        """
        game.words.dead_positions = {
            (row, col) for row, col, _, _ in game.words.dead_letter_set}

    async def import_grid():
        """
        Import a game grid from clipboard and initialize a new game with it.
        Handles validation, initialization, and UI updates.
        """
        grid_notify = f"hmm"
        try:
            if not game.state:  # Only proceed if no game is currently active
                # Get grid data from clipboard and convert to Python object
                data = await page.clipboard.get()
                if not data:
                    raise ValueError("Clipboard is empty.")
                data = decrypt_data(data, gridshare=True)
                saved_state = ast.literal_eval(data)

                # Update game state with imported data
                update_game_state(game, saved_state)
                game.initialize_game(is_restore=False)

                # Handle word filtering for undefined words
                removedlen, val_of = await game.post_initialize()
                if removedlen is not None:
                    game.words.remaining_words = game.words.all_words.copy()
                    game.rebuild_position_counts()
                report_removed(removedlen, val_of)

                # Reset found words and initialize dictionary
                game.words.found_words = set()
                if game.settings.playstyle == 0 and game.settings.test_grid == False:
                    game.dictionary_task = asyncio.create_task(
                        create_dictionary(game.words.all_words))

                # Update UI elements
                update_display(game)
                reset_game_state(game)

                # Clear empty found words if present
                if len(game.words.found_words) == 1:
                    if list(game.words.found_words)[0][0] == "":
                        game.words.found_words.clear()

                # Enable game controls
                game.state = True
                submit_btn.disabled = False
                progress_container.height = 0

                # Calculate container height based on screen size
                if game.gridstates.true_page_height > 600:
                    container_height = int(
                        round(game.gridstates.true_page_height * 0.12, 0))
                else:
                    container_height = int(
                        round(game.gridstates.true_page_height * 0.085, 0))

                # Update found words container
                sync_found_words(found_words_display.value)
                found_words_container.height = container_height
                duplicate_found_words_container.height = container_height
                # Update game progress and UI elements
                big_word_progress_updater()
                grid_notify = f"Grid Imported Successfully."
                new_game_btn.disabled = False
                show_all_btn.disabled = False
                game_mode_changed(None)
                update_settings_icon()
                game.scores.temphighscore = game.scores.highscoreval

                # Update dead letters and grid display
                await game.dead_find()
                show_dead_letters()
                update_grid(grid_view, game.gridstates.grid,
                            game.gridstates.dice_grid)
                page.update()
            else:
                grid_notify = f"You can't load a game until you end this game"
        except Exception:
            grid_notify = f"Grid Import Failed."

        # Show notification snackbar
        show_snack(page, grid_notify, bgcolor=ft.Colors.SURFACE_TINT)

        # Show all words if score is positive
        if game.scores.total_score > 0:
            asyncio.create_task(show_all_words(None))

    # Initialize UI components for settings and controls

    # Settings button with tooltip
    settings_icon = ft.IconButton(
        icon=ft.Icons.SETTINGS_ROUNDED,
        tooltip="Open Settings",
    )

    # Game modes label
    play_style_label = ft.Text(
        "Game Modes",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Game modes button with tooltip
    play_style_icon = ft.IconButton(
        icon=ft.Icons.AV_TIMER_ROUNDED,
        tooltip="Game Modes",
    )

    # Share functionality label
    share_label = ft.Text(
        "Share",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Share button with tooltip
    share_icon = ft.IconButton(
        icon=ft.Icons.IOS_SHARE,
        tooltip="Share your grid",
    )

    # Assign share function to button
    share_icon.on_click = lambda e: page.run_task(share_grid)

    # Load functionality label
    load_label = ft.Text(
        "Load",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Load button with tooltip
    load_icon = ft.IconButton(
        icon=ft.Icons.FILE_DOWNLOAD_SHARP,
        tooltip="Load shared grid",
    )

    # Assign import function to button
    load_icon.on_click = lambda e: page.run_task(import_grid)

    # Container for settings controls
    more_settings_container = ft.Column(
        controls=[settings_icon, settings_label],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=5,
        width=sidebarwidthval*0.35,
        expand_loose=True,
    )

    # Container for game mode controls
    play_style_container = ft.Column(
        controls=[play_style_icon, play_style_label],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=5,
        width=sidebarwidthval*0.35,
        expand_loose=True,
    )

    # Container for share controls
    share_container = ft.Column(
        controls=[share_icon, share_label],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=5,
        width=sidebarwidthval*0.35,
        expand_loose=True,
    )

    # Container for load controls
    load_container = ft.Column(
        controls=[load_icon, load_label],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=5,
        width=sidebarwidthval*0.35,
        expand_loose=True,
    )

    async def update_button_style(button, success=True, duration=2.0, close_ui=False):
        """
        Update button style temporarily and revert after duration.

        Args:
            button: Button to style
            success: Boolean indicating success/failure styling
            duration: How long to show styled button
            close_ui: Whether to close UI elements after resetting
        """
        # Set success styling (green) or failure styling (red)
        if success:
            button.style = ft.ButtonStyle(
                color=ft.Colors.GREEN_300,
                bgcolor=ft.Colors.LIME_100,
            )
            button.icon_color = ft.Colors.LIME_ACCENT_700
        else:
            button.style = ft.ButtonStyle(
                color=ft.Colors.ON_ERROR_CONTAINER,
                bgcolor=ft.Colors.ERROR_CONTAINER,
            )
            button.icon_color = ft.Colors.ON_ERROR_CONTAINER

        page.update()

        async def reset_style():
            """Inner function to reset button style after delay"""
            await asyncio.sleep(duration)
            button.style = None
            button.icon_color = None
            if close_ui:
                close_settings_dialog()
                toggle_sidebar()
            page.update()

        # Schedule the reset_style coroutine
        asyncio.create_task(reset_style())

    def update_game_state(game, saved_state):
        """
        Update game object with saved state data.
        Handles conversion of saved data structures back to proper game state.

        Args:
            game: Game object to update
            saved_state: Dictionary containing saved game data
        """
        # Restore basic grid state
        game.gridstates.grid = saved_state.get("grid", game.gridstates.grid)
        game.gridstates.grid2 = saved_state.get("grid2", game.gridstates.grid2)

        game.words.found_words = deserialize_word_paths(saved_state.get("found_words", []))
        game.words.remaining_words = deserialize_word_paths(saved_state.get("remaining_words", []))
        game.rebuild_position_counts()

        # Restore game settings and state
        game.scores.total_score = saved_state.get("total_score", 0)
        game.settings.word_length_min = saved_state.get(
            "word_length_min", game.settings.word_length_min)
        game.settings.test_grid = saved_state.get(
            "test_grid", game.settings.test_grid)
        game.gridstates.selected_positions = saved_state.get(
            "selected_positions", [])
        game.words.current_word = saved_state.get("current_word", "")
        game.words.wordcomplete = saved_state.get("wordcomplete", False)
        game.gridstates.dice_grid = saved_state.get("dice_grid", None)
        game.words.letter_usage = saved_state.get('letter_usage', {})
        game.state = True

    def update_display(game):
        """
        Update all UI display elements to reflect current game state.
        Updates score, found words, progress bars etc.

        Args:
            game: Current game object
        """
        # Update score and found words display
        num_found = len(game.words.found_words)
        num_to_find = len(game.words.all_words)
        word_or_words = "words" if num_found != 1 else "word"
        score_display.value = f"Score: {game.scores.total_score} (Found {num_found} {word_or_words})"

        # Update found words list
        found_text = "Found words: " + ", ".join(
            sorted(word for word, _ in game.words.found_words)
        ).replace("*", "qu")
        sync_found_words(found_text)

        # Calculate and update progress percentage
        try:
            current_percentage = round(((100/num_to_find)*num_found)/100, 2)
        except ZeroDivisionError:
            current_percentage = 0

        # Update progress bars
        score_visualiser.value = current_percentage
        score_under.value = current_percentage
        page.update()

        # Update game mode display if enabled
        if game_mode_switch.value:
            game_mode_changed(None)

    def reset_game_state(game):
        """
        Reset temporary game state after restoration.
        Clears selections and updates displays.

        Args:
            game: Game object to reset
        """
        game.gridstates.selected_positions = []
        game.words.current_word = ""
        game.words.wordcomplete = False
        big_word_progress_updater(do_proc=True)
        game.scores.temphighscore = game.scores.highscoreval
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)
        toggle_expand(None)

    async def restore_game_data(e):
        """
        Restore game from saved state.
        Handles loading saved data, reinitializing game state,
        and updating all UI elements.

        Args:
            e: Event object from restore button click
        """
        try:
            # Load saved game state
            saved_state = load_game_state()
            if saved_state:
                restore_game_notice.value = "Successfully restored game state"
                await update_button_style(restore_game, success=True, duration=0.8, close_ui=True)

                # Update game with saved state
                update_game_state(game, saved_state)
                saved_remaining_words = game.words.remaining_words
                game.initialize_game(is_restore=True)
                game.words.remaining_words = saved_remaining_words

                # Handle word filtering if needed
                removedlen, val_of = await game.post_initialize()
                if removedlen is not None:
                    saved_remaining_words = {word_tuple for word_tuple in saved_remaining_words
                                             if word_tuple[0] in {w[0] for w in game.words.all_words}}
                    game.words.remaining_words = saved_remaining_words
                game.rebuild_position_counts()
                report_removed(removedlen, val_of)

                # Initialize dictionary for classic mode
                if game.settings.playstyle == 0 and game.settings.test_grid == False:
                    game.dictionary_task = asyncio.create_task(
                        create_dictionary(game.words.all_words))

                # Update UI state
                game_mode_changed(None)
                update_settings_icon()
                big_word_progress_updater(do_proc=True)
                update_display(game)
                reset_game_state(game)
                await hint_now_check()
                await game.dead_find()
                show_dead_letters()
                update_grid(grid_view, game.gridstates.grid,
                            game.gridstates.dice_grid)
                game.scores.temphighscore = game.scores.highscoreval

            else:
                restore_game_notice.value = "No valid data found to use to restore game"
                await update_button_style(restore_game, success=False)

        except TypeError:
            restore_game_notice.value = "No valid data found to use to restore game"
            await update_button_style(restore_game, success=False)

        except Exception as ex:
            restore_game_notice.value = f"Unknown error: {str(ex)}"
            await update_button_style(restore_game, success=False)
        page.update()

    # Create restore game UI elements
    restore_game = ft.FilledButton(content="Restore Game", icon=ft.Icons.RESTORE)
    restore_game_notice = ft.Text(
        "Play data is saved after every correct word guessed. You can restore to last saved state.", size=12)
    restore_game.on_click = restore_game_data

    def slider_changed(e):
        """Update the slider value text when the slider is changed."""
        slider_text_val.value = f"Minimum word length: {int(e.control.value)}"
        game.settings.word_length_min = int(e.control.value)
        settings["word_length_min"] = int(game.settings.word_length_min)
        debounced_save_settings(settings)
        page.update()

    # Text to display the current slider value
    slider_text_val = ft.Text("Minimum word length: 2")

    # Slider to adjust the minimum word length
    slider = ft.Slider(
        min=2,  # Minimum value
        max=6,  # Maximum value
        # Number of intervals (4 intervals for values 2, 3, 4, 5, 6)
        divisions=4,
        label="{value}",  # Show the current value on the slider
        on_change=slider_changed,  # Event handler for slider changes
    )

    # Container for the slider and its label
    slider_container = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text("Adjust minimum word length:", size=14),
                slider,
                slider_text_val,  # Display the current slider value
            ],
            spacing=10,  # Space between elements
        ),
        padding=10,  # Add padding around the container
        width=int(round(game.gridstates.true_page_width/2))
    )

    def get_TG_value(e):
        """
        Set the test grid version based on radio button selection.
        Updates game settings to use different predefined test grids.
        """
        if e.control.value == "Qu paths":
            game.settings.test_grid_version = 0  # Grid demonstrating Qu letter paths
        elif e.control.value == "Lots of Words":
            game.settings.test_grid_version = 1  # Grid with many possible words
        elif e.control.value == "No Words":
            game.settings.test_grid_version = 2  # Grid with no valid words
        elif e.control.value == "Discombobulating":
            game.settings.test_grid_version = 3  # Grid with specific test word
        page.update()

    def get_restore_value(e):
        """
        Update game restore method based on radio button selection.
        Controls whether game state is restored automatically or manually.
        """
        if e.control.value == "auto restore":
            game.settings.restore_method = 0  # Automatic restore
        elif e.control.value == "manual restore":
            game.settings.restore_method = 2  # Manual restore
        # Save setting
        settings["restore_method"] = game.settings.restore_method
        debounced_save_settings(settings)
        page.update()

    def restoregetter():
        """
        Get the current restore method setting as a string.
        Used to set initial radio button state.
        """
        if game.settings.restore_method == 0:
            return "auto restore"
        else:
            return "manual restore"

    def testgridflip(e):
        """
        Toggle between test grid and normal play modes.
        Updates game setting based on switch state.
        """
        game.settings.test_grid = test_grid_switch.value

    # Create UI elements for test grid settings
    test_grid_switch = ft.Switch(label="Test Grid / Normal Play",
                                 label_text_style=ft.TextStyle(
                                     size=12,
                                 )
                                 )
    test_grid_switch.on_change = testgridflip

    # Radio buttons for selecting different test grid types
    test_grid_select = ft.RadioGroup(content=ft.Row([
        ft.Radio(value="Qu paths", label="Qu paths",),
        ft.Radio(value="Lots of Words", label="Lots of Words"),
        ft.Radio(value="No Words", label="No Words"),
        ft.Radio(value="Discombobulating", label="Discombobulating"),
    ], wrap=True), on_change=get_TG_value, value="Qu paths")

    # Radio buttons for restore method selection
    restore_options = ft.RadioGroup(content=ft.Row([
        ft.Radio(value="auto restore", label="auto restore"),
        ft.Radio(value="manual restore", label="manual restore")],
        wrap=True), on_change=get_restore_value, value=restoregetter())

    # UI elements for plural word finding settings
    pluralhunt_switch = ft.Switch(
        value=True if game.settings.plurals == True else False)
    pluralhunt_label = ft.Text(
        "Auto Find Plurals",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Container to hold plural settings controls
    pluralsettings = ft.Container(content=ft.Row([
        pluralhunt_switch,
        pluralhunt_label,
    ], expand=True, wrap=True))

    def plural_change(e):
        """
        Update plural finding settings when switch is toggled.
        Controls whether game automatically looks for plural forms of found words.
        """
        settings["find_plurals"] = bool(pluralhunt_switch.value)
        game.settings.plurals = True if pluralhunt_switch.value == True else False
        debounced_save_settings(settings)
        pluralhunt_switch.value = True if game.settings.plurals == True else False
        page.update()

    pluralhunt_switch.on_change = plural_change

    # UI elements for longest word reveal settings
    longest_switch = ft.Switch(
        value=True if game.settings.longest == True else False)
    longest_label = ft.Text(
        "Reveal length of longest word",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Container to hold longest word settings controls
    longestsettings = ft.Container(content=ft.Row([
        longest_switch,
        longest_label,
    ], expand=True, wrap=True))

    def longest_change(e):
        """
        Update longest word reveal settings when switch is toggled.
        Controls whether game shows the length of the longest possible word.
        """
        settings["reveal_longest"] = bool(longest_switch.value)
        game.settings.longest = True if longest_switch.value == True else False
        debounced_save_settings(settings)
        longest_switch.value = True if game.settings.longest == True else False
        page.update()

    longest_switch.on_change = longest_change

    candidate_preamble = ft.Text(
        "If you think a word is missing from the list please add it here:", size=12)
    candidate_result = ft.Text(
        "Word must not already be in list and must have a valid definition.", size=12)

    candidate_preamble_container = ft.Container(
        content=ft.Column(
            controls=[
                candidate_preamble],
            spacing=5,
        ), padding=5
    )
    candidate_result_container = ft.Container(
        content=ft.Column(
            controls=[
                candidate_result],
            spacing=5,
        ), padding=5
    )

    async def validate_candidate_word(e):
        """
        Validate and submit a candidate word from the text field.

        Args:
            e: Event from text field submission

        Returns:
            None - Updates UI with success/failure message
        """
        # Get and normalize the input
        candidate = new_word.value.strip().lower()

        # Check if empty
        if not candidate:
            candidate_result.value = (
                "word is not long enough (4 letters min)")
            page.update()
            return

        # Remove any characters that aren't a-z
        valid_chars = set('abcdefghijklmnopqrstuvwxyz')
        sanitised_candidate = ''.join(
            char for char in candidate if char in valid_chars)

        # Check if anything remains after sanitization
        if not sanitised_candidate or len(sanitised_candidate) < 4:
            candidate_result.value = (
                "word is not long enough (4 letters min)")
            page.update()
            return

        # Submit sanitized word for validation
        success, message = await submit_new_word(sanitised_candidate)
        candidate_result.value = (message)
        page.update()

        # Show result to user

        # Clear input field if submission was successful
        if success:
            new_word.value = ""
            page.update()

    new_word = ft.TextField(
        label="Enter a new word",
        on_submit=validate_candidate_word,
        width=game.gridstates.true_page_width * 0.275
    )

    cand_submit_btn = ft.Button(
        "Submit", on_click=validate_candidate_word)  # Button to submit entered words

    # Create UI elements for undefined word filtering settings
    undefined_switch = ft.Switch(
        # Initialize switch value from settings
        value=settings["undefined_filter"])
    # Set game setting from stored settings
    game.settings.remove_undefined = settings["undefined_filter"]
    # Create label for undefined filter switch
    undefined_label = ft.Text(
        "Remove Undefined",
        size=11,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Container to hold undefined word filter switch and label
    undefinedsettings = ft.Container(content=ft.Row([
        undefined_switch,
        undefined_label,
    ], expand=True, wrap=True))

    def undefined_change(e):
        """Handle changes to undefined word filter switch"""
        # Update settings based on switch value
        settings["undefined_filter"] = bool(undefined_switch.value)
        game.settings.remove_undefined = True if undefined_switch.value == True else False
        # Save settings
        debounced_save_settings(settings)
        # Sync switch UI with setting
        undefined_switch.value = True if game.settings.remove_undefined == True else False
        page.update()

    # Assign change handler to switch
    undefined_switch.on_change = undefined_change

    # Create settings dialog
    settings_dialog = ft.AlertDialog(
        modal=True,  # Dialog blocks interaction with main page
        title=ft.Text("Settings", size=18, weight=ft.FontWeight.BOLD,
                      font_family="headersfont"),
        content=ft.Container(
            content=ft.Column(
                controls=[
                    slider_container,  # Word length slider
                    ft.Divider(height=9, thickness=3),
                    test_grid_switch,  # Test grid toggle
                    test_grid_select,  # Test grid options
                    ft.Divider(height=9, thickness=3),
                    restore_game,  # Restore game button
                    restore_game_notice,  # Restore status message
                    restore_options,  # Restore method options
                    ft.Divider(height=9, thickness=3),
                    pluralsettings,  # Plural word settings
                    longestsettings,  # Longest word reveal settings
                    undefinedsettings,  # Undefined word filter settings
                    ft.Divider(height=9, thickness=3),
                    candidate_preamble_container,
                    ft.Container(ft.Row(
                        controls=[new_word, cand_submit_btn]), padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 5,
                                                    right = 0,
                                                    bottom = 5
                                                )),
                    candidate_result_container

                ],
                spacing=4,
                scroll=ft.ScrollMode.AUTO,  # Enable scrolling for content
            ),
            width=int(round(game.gridstates.true_page_width * 0.95, 0)),
            expand=True,
        ),
        actions=[
            ft.TextButton("Close", on_click=lambda e: close_settings_dialog()),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_settings_dialog(e):
        """Open the settings dialog and initialize control values"""
        on_resize(None)

        if settings_dialog not in page.overlay:
            # Add dialog to page overlay if not already present
            page.overlay.append(settings_dialog)
            # Set slider to current minimum word length
            slider.value = game.settings.word_length_min
            slider_text_val.value = f"Minimum word length: {game.settings.word_length_min}"
            # Sync test grid switch with current state
            test_grid_switch.value = game.settings.test_grid
        settings_dialog.open = True
        _push_focus("settings_dialog")
        page.update()

    def close_settings_dialog():
        """Close the settings dialog"""
        settings_dialog.open = False
        _pop_focus("settings_dialog")
        on_resize(None)

    # Assign click handler to settings icon
    settings_icon.on_click = open_settings_dialog

    def radiogroup_changed(e):
        """RadioGroup value changed — update blue highlight and preview text."""
        mode = e.control.value
        if mode in _DIALOG_MODE_KEYS:
            idx = _DIALOG_MODE_KEYS.index(mode)
            for i, c in enumerate(_DIALOG_RADIO_CONTAINERS):
                c.bgcolor = ft.Colors.PRIMARY_CONTAINER if i == idx else None
            game_mode_text.value = f"Game mode chosen:  {mode}"
            game_mode_detail.value = _mode_detail_map.get(mode, "")
        page.update()

    # Text descriptions for different game modes
    classic_txt = "Take your time to find as many words as possible. No pressure - end the game when you're ready. Perfect for learning and improving your word-finding skills."
    blitz_txt = f"Race against the clock! You have {BLITZTIMER} seconds to find as many words as possible. Can you beat your high score before time runs out?"
    rush_txt = f"Start with {RUSHTIME} seconds and hunt for words to survive! Each word you find adds precious seconds to your timer ({RUSH_MULTIPLIER} seconds per letter). How long can you keep going?"

    # UI elements for game mode selection
    game_mode_text = ft.Text()  # Text to display current game mode
    game_mode_detail = ft.Text()  # Text to display game mode details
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

    dialog_close_container = ft.Container(
        content=ft.FilledButton(
            "Close",
            icon=ft.Icons.CLOSE,
            on_click=lambda e: _apply_mode_and_close_dialog(),
            style=ft.ButtonStyle(overlay_color=ft.Colors.TRANSPARENT),
        ),
        padding=4,
        alignment=ft.Alignment(0, 0),
    )
    # Controller navigates the 4 mode options only; Close is touch-only
    _DIALOG_NAV_CONTAINERS = _DIALOG_RADIO_CONTAINERS

    game_mode_select = ft.RadioGroup(
        content=ft.Column([
            radio_container_classic,
            radio_container_blitz,
            radio_container_rush,
            radio_container_maze,
        ]),
        on_change=radiogroup_changed,
    )

    # Dialog for selecting game play style
    playstyle_dialog = ft.AlertDialog(
        modal=True,  # Dialog blocks interaction with main page
        title=ft.Text("Game Modes", size=20, weight=ft.FontWeight.BOLD,
                      font_family="headersfont"),
        content=ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text("Pick a game style:", size=18),
                    game_mode_select,
                    game_mode_text,
                    game_mode_detail,
                    dialog_close_container,
                ],
                spacing=10,
                horizontal_alignment=ft.CrossAxisAlignment.END,
            ),
            width=int(round(game.gridstates.true_page_width*0.8, 0)), expand=True,),
    )

    def open_playstyle_dialog(e):
        """Open dialog for selecting game play style"""
        on_resize(None)
        if playstyle_dialog not in page.overlay:
            page.overlay.append(playstyle_dialog)
        # Pre-select the currently active mode
        _ps_map = {0: "Classic", 1: "Blitz", 2: "Rush"}
        current_mode = "Maze" if maze_pagelet.visible else _ps_map.get(game.settings.playstyle, "Classic")
        game_mode_select.value = current_mode
        game_mode_text.value = f"Game mode chosen:  {current_mode}"
        _mode_detail = {
            "Classic": classic_txt,
            "Blitz":   blitz_txt,
            "Rush":    rush_txt,
            "Maze":    "Navigate a 12\u00d76 letter grid by spelling words. Reach the exit tile in the fewest turns.",
        }
        game_mode_detail.value = _mode_detail.get(current_mode, "")
        playstyle_dialog.open = True
        _push_focus("playstyle_dialog")
        # Set initial blue highlight directly — on_change won't fire for programmatic value set
        if current_mode in _DIALOG_MODE_KEYS:
            idx = _DIALOG_MODE_KEYS.index(current_mode)
            for i, c in enumerate(_DIALOG_RADIO_CONTAINERS):
                c.bgcolor = ft.Colors.PRIMARY_CONTAINER if i == idx else None
        page.update()

    def close_playstyle_dialog():
        """Close the game play style dialog"""
        playstyle_dialog.open = False
        _pop_focus("playstyle_dialog")
        on_resize(None)

    # Assign click handler to play style icon
    play_style_icon.on_click = open_playstyle_dialog

    # Container for reward animation background
    rewards_container = ft.Container(
        width=game.gridstates.true_page_width,
        height=0,
        bgcolor=ft.Colors.GREY_300,
        border_radius=8,
        padding=0,
    )

    # Animated reward containers with congratulatory text
    # First reward layer - "CONGRATULATIONS"
    winning = ft.Container(
        width=game.gridstates.true_page_width,
        height=0,
        bgcolor=ft.Colors.GREEN_600,
        border_radius=8,
        padding=0,
        content=ft.Container(
            content=ft.Text(
                "CONGRATULATIONS",
                color=ft.Colors.GREEN_200,
                text_align=ft.TextAlign.CENTER,
                size=20,
                font_family="headersfont",
            ),
            padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 110,
                                                    right = 0,
                                                    bottom = 0
                                                ),
        ),
        animate=ft.Animation(
            1250, ft.AnimationCurve.EASE_IN_OUT_CUBIC_EMPHASIZED),
    )

    # Second reward layer - "YOU FOUND"
    winning2 = ft.Container(
        width=game.gridstates.true_page_width,
        height=0,
        bgcolor=ft.Colors.GREEN_700,
        border_radius=8,
        padding=0,
        content=ft.Container(
            content=ft.Text(
                "YOU FOUND",
                color=ft.Colors.GREEN_200,
                text_align=ft.TextAlign.CENTER,
                size=20,
                font_family="headersfont",
            ),
            padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 10,
                                                    right = 0,
                                                    bottom = 0
                                                ),
        ),
        animate=ft.Animation(
            1500, ft.AnimationCurve.FAST_LINEAR_TO_SLOW_EASE_IN),
    )

    # Third reward layer - "ALL THE WORDS!"
    winning3 = ft.Container(
        width=game.gridstates.true_page_width,
        height=0,
        bgcolor=ft.Colors.GREEN_800,
        border_radius=8,
        padding=0,
        content=ft.Container(
            content=ft.Text(
                "ALL THE WORDS!",
                color=ft.Colors.GREEN_300,
                text_align=ft.TextAlign.CENTER,
                size=20,
                font_family="headersfont",
            ),
            padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 10,
                                                    right = 0,
                                                    bottom = 0
                                                ),
        ),
        animate=ft.Animation(1750, ft.AnimationCurve.BOUNCE_IN_OUT),
    )

    # Fourth reward layer - "WORDICULUM MASTER!"
    winning4 = ft.Container(
        width=game.gridstates.true_page_width,
        height=0,
        bgcolor=ft.Colors.GREEN_900,
        border_radius=8,
        padding=0,
        content=ft.Container(
            content=ft.Text(
                "WORDICULUM MASTER!",
                color=ft.Colors.GREEN_400,
                text_align=ft.TextAlign.CENTER,
                size=20,
                font_family="headersfont",
            ),
            padding=ft.Padding.only(
                                                    left = 0,
                                                    top = 10,
                                                    right = 0,
                                                    bottom = 0
                                                ),
        ),
        animate=ft.Animation(2000, ft.AnimationCurve.SLOW_MIDDLE),
    )

    # Stack all reward layers together
    reward_stack = ft.Stack(
        controls=[
            rewards_container,
            ft.Container(content=winning, bottom=0),
            ft.Container(content=winning2, bottom=0),
            ft.Container(content=winning3, bottom=0),
            ft.Container(content=winning4, bottom=0),
        ],
        width=game.gridstates.true_page_width,
        height=200,
    )

    # Create text element for credits
    credit_text = ft.Text(CREDITTEXT,
                          size=13,
                          expand=True,
                          width=game.gridstates.true_page_width,
                          text_align=ft.TextAlign.LEFT,
                          no_wrap=False,
                          )

    # Dialog to display game credits
    credits_view = ft.AlertDialog(
        modal=True,
        title=ft.Text(
            f"Credits (Game Version {VERS})", size=16, font_family="headersfont"),
        content=credit_text,
        scrollable=True,
        actions=[
            ft.TextButton("Close", on_click=lambda e: page.pop_dialog())
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    # Container with button to show credits
    credits_container = ft.Container(
        ft.Button("Show Credits", on_click=lambda e: page.show_dialog(credits_view),
                          bgcolor=ft.Colors.TERTIARY_CONTAINER,),
    )

    # Helper functions for creating UI components
    # Container for displaying the word list
    word_list = create_container(
        content=ft.Column(
            scroll=ft.ScrollMode.AUTO,
            height=200,
            controls=[ft.Text("")],
        ),
        border=ft.Border.all(1, ft.Colors.GREY_400),
        border_radius=5,
        height=200,
        expand=True,
        padding=ft.Padding.only(
                                                    left = 3,
                                                    top = 3,
                                                    right = 3,
                                                    bottom = 3
                                                ),
        margin=ft.Margin.only(
                                                    left = 5,
                                                    top = 0,
                                                    right = 5,
                                                    bottom = 0,
                                                ),
        width=game.gridstates.true_page_width
    )

    # Theme Switch and Label (Light/Dark)
    theme_switch, switch_label, switch_container = create_switch_with_label(
        "Dark theme")

    # Create the clear button
    undo_button = create_icon_button(
        icon=ft.Icons.BLOCK_ROUNDED,
        tooltip="clear selection",
        on_click=lambda e: undo_selection(e)
    )

    # Create the undo button
    backtrack_button = create_icon_button(
        icon=ft.Icons.UNDO,
        tooltip="backtrack one",
        rotate=90,
        on_click=lambda e: backtrack_one(e)
    )

    # Action Buttons
    submit_btn = ft.Button("Submit", style=_no_focus_overlay)
    new_game_btn = ft.Button("New Game", style=_no_focus_overlay)
    show_all_btn = ft.Button("End Game", style=_no_focus_overlay)

    # Input row
    input_row = ft.Container(content=ft.Row(
        controls=[
            word_input,
            undo_button,
            backtrack_button,
            submit_btn,
        ],  # Include the word input field and submit button
        alignment=ft.MainAxisAlignment.CENTER,  # Center align the row contents
        spacing=10,  # Space between the input field and button
        expand=True,  # Allow the row to expand horizontally
    ),
        padding=ft.Padding.only(
                                                    left = 8,
                                                    top = 0,
                                                    right = 8,
                                                    bottom = 0
                                                ),
        width=game.gridstates.true_page_width*0.98
    )

    # Sidebar
    is_dark = page.theme_mode == ft.ThemeMode.DARK
    # Base color
    base_color = (
        "#1E1E1E" if is_dark else "#FFFFFF"
    )  # Set base color based on theme and opposite for bg
    border_color = (
        ft.Colors.SURFACE_TINT if is_dark else ft.Colors.INVERSE_SURFACE
    )  # Set base color based on theme and opposite for border

    bottom_section = ft.Container(
        content=ft.Column(
            controls=[
                ft.Row([
                    more_settings_container,    # more setttings button and label
                    play_style_container,], wrap=True, expand_loose=True, expand=True, width=sidebarwidthval*0.8,),
                ft.Row([
                    share_container,
                    load_container,   # more setttings button and label
                ], wrap=True, expand=True, width=sidebarwidthval*0.8,
                ),
            ],
            width=sidebarwidthval*0.98,  # 20% of screen width
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,  # Center align contents
            expand=True,
        ))

    bottom_section.padding = ft.Padding.only(
                                                    left=sidebarwidthval*0.1,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = 0
                                                )
    # Handler for searchlight effect size changes
    def searchlight_changed(e):
        """Update the searchlight size when slider is changed."""
        searchstrength = int(e.control.value)
        searchlight_text.value = f"Searchlight size: {searchstrength}"
        # Update game settings and save to persistent storage
        game.settings.searchlight_divisor = searchstrength
        settings["searchlight_divisor"] = searchstrength
        debounced_save_settings(settings)
        page.update()

    # Handler for achievement star size changes
    def star_size_changed(e):
        """Update the star size when slider is changed."""
        new_divisor = int(e.control.value)
        true_divisor = new_divisor+8  # Add offset for proper size range
        star_size_text.value = f"Star size: {new_divisor}"
        # Update game settings and save to persistent storage
        game.settings.star_size_divisor = true_divisor
        settings["star_size_divisor"] = true_divisor
        debounced_save_settings(settings)

        # Recalculate star metrics and update all stars
        starsize, star_spacing = calculate_star_metrics(imgtitle.width)

        # Update size of all star images
        for star in top_row_stars + bottom_row_stars:
            star.width = starsize
            star.height = starsize
            if isinstance(star.content, ft.Image):
                star.content.width = starsize
                star.content.height = starsize

        # Update spacing between stars
        if isinstance(logostack.controls[1], ft.Row):
            logostack.controls[1].spacing = star_spacing  # Top row spacing
        if isinstance(logostack.controls[2], ft.Row):
            logostack.controls[2].spacing = star_spacing  # Bottom row spacing

        page.update()

    # Slider control for adjusting achievement star sizes
    star_size_slider = ft.Slider(
        min=1,    # Smaller divisor = bigger stars
        max=8,   # Larger divisor = smaller stars
        value=game.settings.star_size_divisor-8,  # Default value
        divisions=7,
        label="{value}",
        on_change=lambda e: star_size_changed(e),
        disabled=True,  # prevent Flutter from capturing arrow keys natively
    )

    # Text display showing current star size setting
    star_size_text = ft.Text(
        f"Star size: {game.settings.star_size_divisor-8}", size=12)

    # Container for star size controls
    star_size_container = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text("Adjust star size:", size=12),
                star_size_slider,
                star_size_text,
            ],
            spacing=10,
        ),
        padding=10,
    )

    # Slider control for adjusting searchlight effect strength
    searchlight_slider = ft.Slider(
        min=0,  # 0 = disabled
        max=4,  # Maximum searchlight strength
        value=game.settings.searchlight_divisor,  # Default value
        divisions=4,
        label="{value}",
        on_change=lambda e: searchlight_changed(e),
        disabled=True,  # prevent Flutter from capturing arrow keys natively
    )

    # Text display showing current searchlight setting
    searchlight_text = ft.Text(
        f"Searchlight size: {game.settings.searchlight_divisor}", size=12)

    # Container for searchlight controls
    searchlight_container = ft.Container(
        content=ft.Column(
            controls=[
                ft.Text("Adjust searchlight:", size=12),
                searchlight_slider,
                searchlight_text,
            ],
            spacing=10,
        ),
        padding=10,
    )

    # Function to backup all game data to clipboard
    async def backup_game_state():
        # Helper function to close dialog
        def close_dialog(e):
            dialog.open = False
            page.update()

        # Create success dialog
        dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text("Instructions"),
            content=ft.Text(
                "Data copied to clipboard. Paste this into a WhatsApp message  / email / etc to yourself.\n"
                "To restore data, on your new device, copy the message, and then click the Restore from clipboard button.",
                size=11,
            ),
            actions=[
                ft.TextButton("OK", on_click=close_dialog)
            ],
        )

        # Get paths to settings and game state files
        setpath = settings_f_path("settings.json")
        gamepath = settings_f_path("game_state.json")

        try:
            # Combine settings and game state into single object
            combined_data = {}
            if setpath is None:
                raise ValueError("Settings path is unavailable.")
            with open(setpath, 'r') as f:
                combined_data["settings"] = json.load(f)

            if gamepath and os.path.exists(gamepath):
                with open(gamepath, 'r') as f:
                    combined_data["game_state"] = json.load(f)

            # Convert to JSON and encrypt
            json_str = json.dumps(combined_data, indent=2, ensure_ascii=False)
            encrypted = encrypt_data(json_str)
            await page.clipboard.set(encrypted)

        except Exception as e:
            # Show error dialog if backup fails
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Error"),
                content=ft.Text(f"Error: {e}",
                                size=11,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog)
                ],
            )

        # Show success/error dialog
        page.overlay.append(dialog)
        dialog.open = True
        page.update()

    # Function to restore game data from clipboard
    async def restore_game_state():
        # Helper function to close dialog
        def close_dialog(e):
            dialog.open = False
            page.update()

        # Get paths for saving restored data
        setpath = settings_f_path("settings.json", forced=True)
        gamepath = settings_f_path("game_state.json", forced=True)

        try:
            # Get encrypted data from clipboard and decrypt
            encrypted = await page.clipboard.get()
            if not encrypted:
                raise ValueError("Clipboard is empty.")
            decrypted = decrypt_data(encrypted)
            combined_data = json.loads(decrypted)

            # Save settings if present
            if "settings" in combined_data:
                if setpath is None:
                    raise ValueError("Settings path is unavailable.")
                with open(setpath, 'w') as f:
                    json.dump(combined_data["settings"],
                              f, indent=2, ensure_ascii=False)

            # Save game state if present
            if "game_state" in combined_data:
                if gamepath is None:
                    raise ValueError("Game-state path is unavailable.")
                with open(gamepath, 'w') as f:
                    json.dump(combined_data["game_state"],
                              f, indent=2, ensure_ascii=False)

            # Show success dialog
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Success"),
                content=ft.Text(f"Data restored successfully. Please restart the app to apply changes.",
                                size=11,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog)
                ],
            )

        except Exception as e:
            # Show error dialog if restore fails
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Error"),
                content=ft.Text(f"Error: {e}",
                                size=11,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog)
                ],
            )

        # Show success/error dialog
        page.overlay.append(dialog)
        dialog.open = True
        page.update()

    # Container for backup/restore buttons
    sidebar_backup_btn = ft.Button(
        "Backup", on_click=lambda e: page.run_task(backup_game_state))
    sidebar_restore_btn = ft.Button(
        "Restore", on_click=lambda e: page.run_task(restore_game_state))
    sidebar_backup_container = ft.Container(content=sidebar_backup_btn, margin=2,
                                            padding=ft.Padding.only(left=5, right=5))
    sidebar_restore_container = ft.Container(content=sidebar_restore_btn, margin=2,
                                             padding=ft.Padding.only(left=5, right=5))
    sidebar_close_btn = ft.FilledButton(
        "Close",
        icon=ft.Icons.CLOSE,
        on_click=lambda e: toggle_sidebar(),
        style=ft.ButtonStyle(overlay_color=ft.Colors.TRANSPARENT),
    )
    sidebar_close_container = ft.Container(
        content=sidebar_close_btn,
        margin=2,
        padding=ft.Padding.only(left=5, right=5, bottom=75),
        alignment=ft.Alignment(0, 0),
    )

    # Set up theme-related values
    adjusted_color = base_color  # Will be adjusted in adjust_theme_shade function
    # Set initial theme mode from settings
    page.theme_mode = ft.ThemeMode.DARK if settings["theme"] == "dark" else ft.ThemeMode.LIGHT
    theme_switch.value = True if settings["theme"] == "light" else False
    switch_label.value = "Light theme" if settings["theme"] == "light" else "Dark theme"
    page.update()

    # Wrap ft.Column sidebar items in ft.Container so bgcolor highlighting works.
    # ft.Column has no bgcolor; only ft.Container supports it.
    def _sb_wrap(ctrl: ft.Control) -> ft.Container:
        return ft.Container(content=ctrl, border_radius=4, padding=4)

    switch_container           = _sb_wrap(switch_container)
    deadletter_container       = _sb_wrap(deadletter_container)
    more_settings_container    = _sb_wrap(more_settings_container)
    play_style_container       = _sb_wrap(play_style_container)
    share_container            = _sb_wrap(share_container)
    load_container             = _sb_wrap(load_container)
    anim_switch_container      = _sb_wrap(anim_switch_container)
    dicenums_switch_container  = _sb_wrap(dicenums_switch_container)
    altpath_switch_container   = _sb_wrap(altpath_switch_container)
    score_bubble_switch_container = _sb_wrap(score_bubble_switch_container)
    sound_switch_container        = _sb_wrap(sound_switch_container)
    focus_switch_container     = _sb_wrap(focus_switch_container)
    game_modes_container       = _sb_wrap(game_modes_container)

    # Rebuild bottom_section content so it uses the wrapped containers
    bottom_section.content = ft.Column(
        controls=[
            ft.Row(
                [more_settings_container, play_style_container],
                wrap=True, expand_loose=True, expand=True, width=sidebarwidthval * 0.8,
            ),
            ft.Row(
                [share_container, load_container],
                wrap=True, expand=True, width=sidebarwidthval * 0.8,
            ),
        ],
        width=sidebarwidthval * 0.98,
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        expand=True,
    )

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
    sound_switch_container.key    = "sb_12"
    credits_container.key         = "sb_13"
    focus_switch_container.key    = "sb_14"
    game_modes_container.key      = "sb_15"
    sidebar_backup_container.key  = "sb_16"
    sidebar_restore_container.key = "sb_17"
    sidebar_close_container.key   = "sb_18"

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
         "action": lambda: page.run_task(share_grid)},
        {"key": "sb_7",  "container": load_container,            "type": "button",
         "action": lambda: page.run_task(import_grid)},
        {"key": "sb_8",  "container": anim_switch_container,     "type": "toggle",
         "switch": do_anim_switch,      "handler": lambda: do_anim_switch.on_change},
        {"key": "sb_9",  "container": dicenums_switch_container, "type": "toggle",
         "switch": dicenums_switch,     "handler": lambda: dicenums_switch.on_change},
        {"key": "sb_10", "container": altpath_switch_container,  "type": "toggle",
         "switch": altpath_switch,      "handler": lambda: altpath_switch.on_change},
        {"key": "sb_11", "container": score_bubble_switch_container, "type": "toggle",
         "switch": score_bubble_switch, "handler": lambda: score_bubble_switch.on_change},
        {"key": "sb_12", "container": sound_switch_container,    "type": "toggle",
         "switch": sound_switch,        "handler": lambda: sound_switch.on_change},
        {"key": "sb_13", "container": credits_container,         "type": "button",
         "action": lambda: page.show_dialog(credits_view)},
        {"key": "sb_14", "container": focus_switch_container,    "type": "toggle",
         "switch": focus_switch,        "handler": lambda: focus_switch.on_change},
        {"key": "sb_15", "container": game_modes_container,      "type": "toggle",
         "switch": game_mode_switch,    "handler": lambda: game_mode_switch.on_change},
        {"key": "sb_16", "container": sidebar_backup_container,  "type": "button",
         "action": lambda: page.run_task(backup_game_state)},
        {"key": "sb_17", "container": sidebar_restore_container, "type": "button",
         "action": lambda: page.run_task(restore_game_state)},
        {"key": "sb_18", "container": sidebar_close_container,   "type": "button",
         "action": lambda: toggle_sidebar()},
    ]

    # Main sidebar container to hold all options and controls
    sidebar_column = ft.Column(
        controls=[
            # Sidebar header
            ft.Text("Options", size=20, font_family="headersfont"),
            ft.Divider(),  # Visual separator
            switch_container,  # Theme switch (light/dark) and label
            ft.Divider(),
            deadletter_container,  # Toggle for showing unused letters
            ft.Divider(),
            star_size_container,  # Controls for achievement star sizing
            searchlight_container,  # Controls for letter highlight effect
            ft.Divider(),
            bottom_section,  # Container for bottom buttons/controls
            ft.Divider(),
            anim_switch_container,  # Toggle for animations
            dicenums_switch_container,  # Toggle for dice position numbers
            altpath_switch_container,  # Toggle for alternate word paths
            score_bubble_switch_container,  # Toggle for score bubble display
            sound_switch_container,  # Toggle for audio on/off
            ft.Divider(),
            credits_container,  # Game credits display
            ft.Divider(),
            focus_switch_container,  # Auto-focus for input field
            ft.Divider(),
            game_modes_container,  # Game mode selection
            ft.Divider(),
            ft.Text("Transfer Everything", size=11,
                    font_family="headersfont"),
            sidebar_backup_container,   # Backup functionality
            sidebar_restore_container,  # Restore functionality
            sidebar_close_container,    # Close sidebar
        ],
        width=sidebarwidthval,  # Width based on screen size
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content overflows
        expand=True,  # Must fill the container height for scroll to be bounded
    )
    sidebar = ft.Container(
        content=sidebar_column,
        margin=0,
        padding=0,
        visible=False,  # Sidebar starts hidden
        left=0,  # Position sidebar at left edge
        top=60,  # Add top margin for header
        blend_mode=ft.BlendMode.SRC_OVER,
        border=ft.Border.only(  # Add borders on specific sides
            top=ft.border.BorderSide(1, border_color),
            bottom=ft.border.BorderSide(1, border_color),
            right=ft.border.BorderSide(1, border_color),
        ),
        height=60,
        border_radius=5,
        bgcolor=adjusted_color,  # Background color based on theme
        width=sidebarwidthval,
    )

    # Toggle button for help/hints functionality
    toggle_button2 = ft.IconButton(
        icon=ft.Icons.QUESTION_MARK,
        style=_no_focus_overlay,
    )

    # Toggle button for sidebar visibility
    toggle_button = ft.IconButton(
        icon=ft.Icons.CLOSE if sidebar.visible else ft.Icons.MENU,
    )

    def undo_selection(e):
        """Clear the current word selection and reset the grid display"""
        notifier(wipe=True)
        if game.state:  # Only process during active game
            grid = game.gridstates.grid
            if grid is None:
                return
            game.gridstates.selected_positions = []  # Clear selected positions
            game.words.current_word = ""  # Reset current word
            word_input.value = ""  # Clear input field
            game.gridstates.altpos = []  # Clear alternative paths
            on_input_change(e)  # Update UI for input change
            update_grid(grid_view, grid,
                        game.gridstates.dice_grid)
            page.update()

    def backtrack_one(e):
        """Remove last selected letter from current word"""
        if game.state and game.gridstates.selected_positions:
            grid = game.gridstates.grid
            if grid is None:
                return
            if word_input.value == "":
                return

            # Get last selected position
            last_pos = game.gridstates.selected_positions[-1]
            i, j = last_pos
            letter = grid[i][j]

            # Remove last position from selection
            game.gridstates.selected_positions.pop()

            # Handle special case for 'Qu' tiles
            if letter == '*':
                # Remove 'qu'
                game.words.current_word = game.words.current_word[:-2]
            else:
                # Remove single letter
                game.words.current_word = game.words.current_word[:-1]

            # Update UI
            word_input.value = game.words.current_word
            on_input_change(e)

            # Calculate new valid next positions
            valid_next = []
            if game.gridstates.selected_positions:
                last_i, last_j = game.gridstates.selected_positions[-1]
                valid_next = [(pos, direction) for pos, direction in get_adjacent_positions(last_i, last_j)
                              if pos not in game.gridstates.selected_positions]

                # Recalculate alternative paths
                game.gridstates.altpos = []

                # Find alternatives for first letter
                i, j = game.gridstates.selected_positions[0]
                letter = grid[i][j]
                for x in range(4):
                    for y in range(4):
                        if grid[x][y] == letter and (x, y) != (i, j):
                            game.gridstates.altpos.append([(x, y)])

                # Extend paths for subsequent letters
                for pos_idx in range(1, len(game.gridstates.selected_positions)):
                    curr_i, curr_j = game.gridstates.selected_positions[pos_idx]
                    letter_to_match = grid[curr_i][curr_j]
                    new_alt_paths = []

                    # Check each existing alternative path
                    for alt_path in game.gridstates.altpos:
                        last_pos = alt_path[-1]
                        adjacents = get_adjacent_positions(
                            last_pos[0], last_pos[1])

                        # Add valid next positions to paths
                        for (adj_pos, _) in adjacents:
                            x, y = adj_pos
                            if (grid[x][y] == letter_to_match and
                                    adj_pos not in alt_path):
                                new_path = alt_path + [adj_pos]
                                new_alt_paths.append(new_path)

                    game.gridstates.altpos = new_alt_paths
            else:
                game.gridstates.altpos = []

            # Update grid display with new state
            update_grid(
                grid_view,
                game.gridstates.grid,
                game.gridstates.dice_grid,
                selected_positions=game.gridstates.selected_positions,
                valid_next=valid_next
            )
            page.update()

    # Calculate height for progress bar based on grid size
    full_grid_height = int(
        round((((game.gridstates.true_page_height / 16) * ph_const)+5)*4, 0))

    # Container for progress bar background
    outer_container = ft.Container(
        width=34,
        height=full_grid_height,  # Match grid height
        bgcolor=ft.Colors.GREY_300,
        border_radius=8,
        padding=0,
        alignment=ft.Alignment.TOP_LEFT,
    )

    # Function to create vertical text with stroke effects
    def create_vertical_text(text: str, size: int = 40, color=ft.Colors.GREEN_100, stroke_color=ft.Colors.GREEN_ACCENT_700, weight=ft.FontWeight.BOLD, spacing: int = -10) -> ft.Column:
        """
        Creates a vertical column of decorated letters with stroke effect.
        Args:
            text: Text to display vertically
            size: Font size
            color: Fill color for letters
            stroke_color: Outline color for letters
            weight: Font weight
            spacing: Vertical spacing between letters
        Returns:
            ft.Column containing stacked letters with stroke effects
        """
        # Helper function to create a single decorated letter with stroke effect
        def create_decorated_letter(letter: str) -> ft.Stack:
            # Create stroke effect (outline) for letter
            stroke_text = ft.Text(
                spans=[
                    ft.TextSpan(
                        letter if letter != " " else "⠀",  # Use special character for spaces
                        ft.TextStyle(
                            size=size,
                            weight=weight,
                            foreground=ft.Paint(
                                color=stroke_color,
                                stroke_width=2,
                                stroke_join=ft.StrokeJoin.ROUND,
                                style=ft.PaintingStyle.STROKE,
                            ),
                            font_family="bigwordfont",
                        ),
                    ),
                ],
            )

            # Create fill text (inner part of letter)
            fill_text = ft.Text(
                spans=[
                    ft.TextSpan(
                        letter if letter != " " else "⠀",
                        ft.TextStyle(
                            size=size,
                            weight=weight,
                            color=color,
                            font_family="bigwordfont",
                        ),
                    ),
                ],
            )

            # Stack stroke and fill to create outlined letter
            return ft.Stack([stroke_text, fill_text])

        # Create container for each letter with specified spacing
        letters: list[ft.Control] = [
            ft.Container(
                content=create_decorated_letter(letter),
                margin=ft.Margin.only(
                                                    left = 0,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = spacing,
                                                )
            )
            for letter in text
        ]

        # Return column of letters
        return ft.Column(
            controls=letters,
            tight=True,
            spacing=0,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER
        )

    # Create the "BIG WORDS" vertical text display
    big_words_text = create_vertical_text(
        "BIG WORDS",
        size=16,
        color=ft.Colors.GREEN_200,
        stroke_color=ft.Colors.GREEN_900,
        spacing=-5,
        weight=ft.FontWeight.W_200,
    )

    # Create crown image for display above progress bar
    crown = ft.Image(
        src="crown_small.png",
        width=34,
        fit=ft.BoxFit.CONTAIN,
    )

    # Create animated progress bar container
    progress_container = ft.Container(
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_CENTER,
            end=ft.alignment.Alignment.BOTTOM_CENTER,
            colors=[ft.Colors.LIGHT_GREEN_300, ft.Colors.GREEN],
        ),
        width=34,
        height=0,  # Initial height
        border_radius=8,
        padding=0,
        animate=ft.Animation(1800, ft.AnimationCurve.BOUNCE_OUT),
    )

    # Container for progress markers
    markers_container = ft.Container(
        width=34,
        height=full_grid_height,
        content=ft.Stack([]),  # Empty stack to be filled with markers
        padding=0
    )

    # Stack all progress elements together
    progress_stack = ft.Stack(
        controls=[
            outer_container,  # Background container
            ft.Container(  # Progress bar
                content=progress_container,
                bottom=0,
            ),
            ft.Container(  # Progress markers
                content=markers_container,
                bottom=0,
                left=0,
                alignment=ft.alignment.Alignment.BOTTOM_CENTER,
            ),
            ft.Container(  # Crown image
                content=crown,
                top=-0,
                left=0,
                alignment=ft.Alignment.TOP_LEFT,
            ),
            ft.Container(
                content=ft.Column(
                    controls=[big_words_text],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    alignment=ft.MainAxisAlignment.END,
                    spacing=5,
                ),
                width=34,
                height=full_grid_height,
                alignment=ft.alignment.Alignment.BOTTOM_CENTER,
                padding=ft.Padding.only(
                                                    left=0,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = 72
                                                ),
            ),
        ],
        width=34,
        height=full_grid_height,
    )

    # Main container combining grid and progress display
    grid_container = ft.Container(
        content=ft.Row(
            controls=[
                grid_view,  # Game grid
                progress_stack,  # Progress indicators
            ],
            alignment=ft.MainAxisAlignment.START,
            spacing=8,
        ),
        padding=ft.Padding.only(
                                                    left=0,
                                                    top = 0,
                                                    right = 15,
                                                    bottom = 0
                                                ),
        width=game.gridstates.true_page_width,
    )

    # Function to create a star container with consistent styling
    def create_star_container(star_type, starsize):
        """Create a container with a star image
        star_type: 'blank', 'pink', 'purple', or 'gold' 
        starsize: size for width/height of container and image
        """
        return ft.Container(
            ft.Image(
                src=f"star_{star_type}.png",
                width=starsize,
                height=starsize
            ),
            width=starsize,
            height=starsize,
        )

    # Get initial star size and spacing based on title width
    starsize, star_spacing = calculate_star_metrics(imgtitle.width)

    # Initialize empty lists to store star containers
    top_row_stars = []
    bottom_row_stars = []

    # Create 8 blank stars for top row
    for _ in range(8):
        top_row_stars.append(create_star_container('blank', starsize))

    # Create 8 blank stars for bottom row
    for _ in range(8):
        bottom_row_stars.append(create_star_container('blank', starsize))

    # Create stack with title image and star rows
    logostack = ft.Stack([
        imgtitle_container,  # Game title image
        # Top row of stars
        ft.Row(controls=top_row_stars, top=2, alignment=ft.MainAxisAlignment.CENTER,
               spacing=star_spacing, expand=True),
        # Bottom row of stars
        ft.Row(controls=bottom_row_stars, bottom=2,
               alignment=ft.MainAxisAlignment.CENTER, spacing=star_spacing, expand=True),
    ])

    # Container for help/hint toggle button
    helpcontainer = ft.Container(
        content=toggle_button2,  # Help toggle button
        alignment=ft.Alignment.TOP_RIGHT,  # Align to top-right
        ink=True,  # Enable ink ripple effect
    )

    # Track expanded state of game controls
    is_expanded = True

    def notifier(wipe=False):
        if not wipe:
            messagechoices = ["<< Expand for game controls", "<< New Game / End Game", "View leaderboard >>", "Get hints at highlighted zone", "Click lightbulb for clue" if game.settings.hinting else "Click questionmark for help",
                              "Click questionmark for help", "Tap logo for high score", "Click hamburger for settings", "100% complete for Medals", "Searchlight shows valid next move", "See global high scores", "Opt in to leaderboard", "See the top 10 players"]
            weights = [6, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
            game_buttons_message.value = "" if is_expanded else random.choices(
                messagechoices, weights=weights, k=1)[0]

        def feature_highlight(msg, widget, default_color, front=False, wiped=False):
            if not wiped:
                if front:
                    widget.icon_color = ft.Colors.PINK_ACCENT_100 if game_buttons_message.value in msg else default_color
                else:
                    widget.bgcolor = ft.Colors.PINK_ACCENT_100 if game_buttons_message.value in msg else default_color
            else:
                if front:
                    widget.icon_color = default_color
                else:
                    widget.bgcolor = default_color

        feature_highlight(["<< Expand for game controls", "<< New Game / End Game"],
                          expand_icon, ft.Colors.PRIMARY_CONTAINER, wiped=wipe)
        feature_highlight(["View leaderboard >>", "See global high scores", "Opt in to leaderboard",
                          "See the top 10 players"], leaderboard_icon, ft.Colors.PRIMARY_CONTAINER, wiped=wipe)
        feature_highlight(["Get hints at highlighted zone"],
                          hint_visualiser, ft.Colors.INDIGO_400, wiped=wipe)
        feature_highlight(["Click lightbulb for clue" if game.settings.hinting else "Click questionmark for help"],
                          toggle_button2, ft.Colors.PRIMARY, front=True, wiped=wipe)
        feature_highlight(["Click hamburger for settings"],
                          toggle_button, ft.Colors.PRIMARY, front=True, wiped=wipe)

        page.update()
        return

    # Toggle visibility of game control buttons
    def toggle_expand(e):
        nonlocal is_expanded
        is_expanded = not is_expanded
        buttons_container.visible = is_expanded  # Show/hide buttons
        # Update chevron icon direction
        expand_icon.icon = ft.Icons.CHEVRON_LEFT_OUTLINED if is_expanded else ft.Icons.CHEVRON_RIGHT_OUTLINED
        # Update helper message
        notifier()

    # Chevron icon button for expanding/collapsing controls
    expand_icon = ft.IconButton(
        icon=ft.Icons.CHEVRON_RIGHT,
        on_click=toggle_expand,
        icon_color=ft.Colors.SECONDARY,
        bgcolor=ft.Colors.PRIMARY_CONTAINER,
        icon_size=20,
        scale=0.7,
        style=ft.ButtonStyle(
            padding=10,
        )
    )

    # Leaderboard icon button (functionality to be added)
    leaderboard_icon = ft.IconButton(
        icon=ft.Icons.LEADERBOARD,
        icon_color=ft.Colors.SECONDARY,
        bgcolor=ft.Colors.PRIMARY_CONTAINER,
        icon_size=20,
        scale=0.7,
        on_click=lambda e: toggle_scores_pagelet(e),
        style=ft.ButtonStyle(
            padding=10,
        )
    )

    # Container for game control buttons
    buttons_container = ft.Container(
        visible=True,
        content=ft.Row(
            controls=[new_game_btn, show_all_btn],
            alignment=ft.MainAxisAlignment.CENTER,
        )
    )

    # Text for control expansion message
    game_buttons_message = ft.Text("")

    # Container for control expansion message
    buttonmessagecontainer = ft.Container(
        width=game.gridstates.true_page_width*0.88,
        height=40,
        content=game_buttons_message,
        alignment=ft.Alignment.CENTER,
    )

    # Layout container for game controls section
    controls_layout = ft.Container(
        width=game.gridstates.true_page_width*0.88,
        content=ft.Stack(
            controls=[
                buttonmessagecontainer,  # Message layer

                # Game buttons layer
                ft.Container(
                    content=buttons_container,
                    alignment=ft.Alignment.CENTER
                ),

                # Expand/collapse button layer
                ft.Container(
                    padding=ft.Padding.only(
                                                    left=10,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = 0
                                                ),
                    width=50,
                    content=expand_icon,
                    alignment=ft.Alignment.CENTER_LEFT,
                ),

                # Leaderboard button layer
                ft.Container(
                    padding=ft.Padding.only(
                                                    left=0,
                                                    top = 0,
                                                    right = 10,
                                                    bottom = 0
                                                ),
                    width=50,
                    content=leaderboard_icon,
                    alignment=ft.Alignment.CENTER_RIGHT,
                    right=0,
                ),
            ],
        )
    )

    # Create duplicate containers for landscape mode
    duplicate_found_words_container = ft.Container(
        content=ft.Column(
            # Initialize with the found words title
            controls=[found_words_display2],
            scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content exceeds container height
            spacing=6,  # Space between elements in the column
            width=FALLBACK_WIDTH-game.gridstates.true_page_width,
        ),
        expand=True,
        height=container_height,  # Fixed height based on screen size
        border=ft.Border.all(1, ft.Colors.GREY_400),  # Set border properties
        border_radius=3,  # Rounded corners for the container
        padding=ft.Padding.only(
                                                    left=8,
                                                    top = 4,
                                                    right = 8,
                                                    bottom = 0
                                                ),  # Padding inside the container
        margin=ft.Margin.only(
                                                    left = 3,
                                                    top = 3,
                                                    right = 3,
                                                    bottom = 3,
                                                ),  # Margin above the container
    )

    duplicate_word_list = create_container(
        content=ft.Column(
            scroll=ft.ScrollMode.AUTO,
            controls=[ft.Text("")]
        ),
        border=ft.Border.all(1, ft.Colors.GREY_400),
        border_radius=5,
        padding=ft.Padding.only(left=8, bottom=85, right=8, top=8),
        margin=ft.Margin.only(
                                                    left = 5,
                                                    top = 5,
                                                    right = 5,
                                                    bottom = 5,
                                                ),
        width=FALLBACK_WIDTH-game.gridstates.true_page_width
    )

    # Create a container for the duplicate content
    right_stuff = ft.Container(
        content=ft.Column(
            controls=[
                duplicate_found_words_container,
                duplicate_word_list,
            ],
            spacing=5,
            tight=True,
        ),
        right=0,
        top=0,
        width=500,
        visible=False  # Initially hidden
    )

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

    # --- Landscape/portrait sync helpers ---
    def sync_found_words(text):
        """Update both portrait and landscape found words displays."""
        found_words_display.value = text
        found_words_display2.value = text
        if isinstance(found_words_container.content, ft.Column):
            found_words_container.content.controls[0] = found_words_display
        if isinstance(duplicate_found_words_container.content, ft.Column):
            duplicate_found_words_container.content.controls[0] = found_words_display2

    def _portrait_wl_width():
        return int(round(game.gridstates.true_page_width * 0.98, 0))

    def _landscape_wl_width():
        return int(round(FALLBACK_WIDTH - game.gridstates.true_page_width * 0.98, 0))

    def set_word_list_content(make_controls, **column_kwargs):
        """Set content for both word lists using a factory that creates controls.

        make_controls(is_landscape) is called twice to produce independent
        control trees (Flet controls can only have one parent).
        """
        word_list.content = ft.Column(
            controls=make_controls(False),
            scroll=ft.ScrollMode.AUTO,
            width=_portrait_wl_width(),
            expand=True,
            **column_kwargs,
        )
        duplicate_word_list.content = ft.Column(
            controls=make_controls(True),
            scroll=ft.ScrollMode.AUTO,
            width=_landscape_wl_width(),
            expand=True,
            **column_kwargs,
        )

    main_header_row = ft.Row(
        [
            ft.Container(
                content=toggle_button,
                alignment=ft.Alignment.TOP_LEFT,
                padding=ft.Padding.only(
                                                    left=0,
                                                    top = 0,
                                                    right = -0,
                                                    bottom = 0
                                                ),
            ),
            ft.Container(
                content=logostack,
                alignment=ft.Alignment.CENTER,
                expand=True,
            ),
            helpcontainer
        ],
        alignment=ft.MainAxisAlignment.CENTER,
    )

    # Main content layout container
    main_content = ft.Container(
        content=ft.Column(
            [
                # Header row with sidebar toggle, logo/stars, and help button
                main_header_row,
                score_stack,  # Score display
                # Game controls section
                ft.Container(
                    content=controls_layout,
                    alignment=ft.Alignment.CENTER_LEFT
                ),
                grid_container,  # Game grid
                input_row,  # Word input
                found_words_container,  # Found words list
                word_list,  # Word list display (portrait only)
            ],
            alignment=ft.MainAxisAlignment.START,
            horizontal_alignment=ft.CrossAxisAlignment.START,
            spacing=10,
        ),
        width=FALLBACK_HEIGHT,
    )

    # Add main UI components to page
    page.add(
        ft.SafeArea(
            ft.Stack(
                [
                    mid_gap_logo,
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
                    main_content,  # Main game interface
                    sidebar,  # Collapsible sidebar
                    right_stuff,
                    ft.Row(
                        controls=[
                            reward_stack,  # Reward animations
                        ],
                        alignment=ft.MainAxisAlignment.START,
                    )
                ],
                expand=True,
            )
        )
    )

    # --- Audio (pygame.mixer — works in both python main.py and flet build) ---
    _snd_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "sounds")
    _SFX: dict[str, pygame.mixer.Sound] = {}
    if AUDIO_ENABLED:
        for _snd_name in ("addaletter", "alreadyfound", "bigword",
                          "completegame", "newgame", "notaword", "wordaccepted"):
            _snd_path = os.path.join(_snd_dir, f"{_snd_name}.mp3")
            if os.path.exists(_snd_path):
                _SFX[_snd_name] = pygame.mixer.Sound(_snd_path)
        _theme_path = os.path.join(_snd_dir, "themesong.mp3")
        if os.path.exists(_theme_path):
            pygame.mixer.music.load(_theme_path)
            pygame.mixer.music.set_volume(0.35)
            if settings.get("sound_on", True):
                pygame.mixer.music.play(loops=-1)

    def play(name: str) -> None:
        """Play a named SFX non-blocking. No-op if audio off or sound missing."""
        if not settings.get("sound_on", True):
            return
        snd = _SFX.get(name)
        if snd:
            snd.play()

    # Remove padding and spacing from page
    page.padding = 0
    page.spacing = 0

    def update_star(position, new_color):
        """
        Update a star using a single position number
        position: index 0-15 (0-7 top row, 8-15 bottom row)
        new_color: 'pink', 'purple', 'gold', or 'blank'
        """
        starsize, star_spacing = calculate_star_metrics(imgtitle.width)
        new_star = create_star_container(new_color, starsize)

        if position < 8:
            # Top row
            top_row_stars[position] = new_star
            top_row = logostack.controls[1]
            if isinstance(top_row, ft.Row):
                top_row.controls[position] = new_star
                top_row.spacing = star_spacing
        elif position < 16:
            # Bottom row
            bottom_pos = position - 8
            bottom_row_stars[bottom_pos] = new_star
            bottom_row = logostack.controls[2]
            if isinstance(bottom_row, ft.Row):
                bottom_row.controls[bottom_pos] = new_star
                bottom_row.spacing = star_spacing
        else:
            return

        # Force update of both the star lists and the logostack
        logostack.update()
        page.update()

    def deliver_medals(wipe=False):
        if not wipe:
            settings = load_settings()
            all_medals = settings['medals']
            if len(all_medals) > 0:
                all_medals = sorted(filter_valid_medals(all_medals), reverse=True)
                if all_medals:
                    for pos, medal in enumerate(all_medals):
                        update_star(pos, medal_colour(medal))
        else:
            for pos in range(0, 16):
                medalcolour = 'blank'
                update_star(pos, medalcolour)

    deliver_medals()

    def show_highscore(e):
        hint = ""
        if e:
            hint = "Click the Wordiculum logo to see your highscore at any time. Long press to see your rank and other details."

        if type(settings["uuid"]) != str:
            leaderhint = "Opt in to the leaderboard (bar chart) to submit your high score and see the scores of others."
        else:
            leaderhint = "You are opted in to the leaderboard. Click the leaderboard icon (bar chart) to see the scores of others."

        # Get the high score for the current game mode
        current_highscore = settings["high_score"][game.settings.playstyle]

        # Display a snackbar with the high score
        if game.settings.playstyle == 0:
            gamemodename = "Classic"
        elif game.settings.playstyle == 1:
            gamemodename = "Blitz"
        else:
            gamemodename = "Rush"
        show_snack(page, f"{leaderhint} Your high score for {gamemodename} mode is {current_highscore}. {hint}", bgcolor=ft.Colors.SURFACE_TINT)

    def update_highscore(e):
        """Update the high score for the current game mode."""
        if int(game.scores.total_score) > int(game.scores.highscoreval):
            game.scores.highscoreval = game.scores.total_score
            # Update the high score for the current game mode in the settings
            settings["high_score"][game.settings.playstyle] = int(
                game.scores.highscoreval)
            save_settings(settings)

    def get_nickname():
        """Get player nickname from manager settings, falling back to random name."""
        try:
            name = manager.settings.get("nickname", None)
            return name if name else None
        except (KeyError, TypeError, AttributeError):
            return None

    def ranking():
        """
        Display ranking information including medals and titles.
        Loads medal data from settings and shows a formatted snackbar with medal counts and scores.
        """
        settings = load_settings()
        all_medals = settings['medals']
        grouped = group_medals(all_medals)
        gold_medals = grouped['gold']
        purple_medals = grouped['purple']
        pink_medals = grouped['pink']

        # Initialize list to hold UI elements for medal display
        medal_rows = []

        # Create header text explaining medal threshold
        headertext = ft.Text(
            f"Each grid with a score above {
                PINK_MEDAL[0]-1} gives you a medal.",
            weight=ft.FontWeight.BOLD,
            size=14,
            color=ft.Colors.SECONDARY,
        )

        medal_rows.append(headertext)

        # Create row for gold medals if any exist
        if gold_medals:
            medal_rows.append(
                ft.Row(
                    controls=[
                        ft.Image(
                            src="star_gold.png",
                            width=20,
                            height=20,
                        ),
                        ft.Text(
                            f"Gold ({GOLD_MEDAL[0]} and above): {len(gold_medals)}, Scores: {
                                ', '.join(map(str, sorted(gold_medals, reverse=True)))}",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=ft.Colors.SECONDARY,
                            expand=True,
                            width=game.gridstates.true_page_width*0.99,
                            text_align=ft.TextAlign.LEFT,
                            no_wrap=False,
                        )
                    ],
                    spacing=8,
                )
            )

        # Create row for purple medals if any exist
        if purple_medals:
            medal_rows.append(
                ft.Row(
                    controls=[
                        ft.Image(
                            src="star_purple.png",
                            width=20,
                            height=20,
                        ),
                        ft.Text(
                            f"Purple ({PURPLE_MEDAL[0]} - {PURPLE_MEDAL[1]}): {len(purple_medals)}, Scores: {
                                ', '.join(map(str, sorted(purple_medals, reverse=True)))}",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=ft.Colors.SECONDARY,
                            expand=True,
                            width=game.gridstates.true_page_width*0.99,
                            text_align=ft.TextAlign.LEFT,
                            no_wrap=False,
                        )
                    ],
                    spacing=8,
                )
            )

        # Create row for pink medals if any exist
        if pink_medals:
            medal_rows.append(
                ft.Row(
                    controls=[
                        ft.Image(
                            src="star_pink.png",
                            width=20,
                            height=20,
                        ),
                        ft.Text(
                            f"Pink ({PINK_MEDAL[0]} - {PINK_MEDAL[1]}): {len(pink_medals)}, Scores: {
                                ', '.join(map(str, sorted(pink_medals, reverse=True)))}",
                            weight=ft.FontWeight.BOLD,
                            size=13,
                            color=ft.Colors.SECONDARY,
                            expand=True,
                            width=game.gridstates.true_page_width*0.99,
                            text_align=ft.TextAlign.LEFT,
                            no_wrap=False,
                        )
                    ],
                    spacing=8,
                )
            )

        # Add text showing player titles based on medals
        titles_text = ft.Text(format_title_info(all_medals, get_nickname()),
                              size=13,
                              expand=True,
                              width=game.gridstates.true_page_width*0.99,
                              text_align=ft.TextAlign.LEFT,
                              no_wrap=False,
                              )

        medal_rows.append(titles_text)

        # Create and display snackbar with all medal information
        show_snack(page, content=ft.Column(controls=medal_rows, spacing=5, tight=True),
                   bgcolor=ft.Colors.LIGHT_BLUE, duration=12000, show_close_icon=True)

    # Initialize long press state
    game.settings.is_long_press = False

    def handle_long_press(e):
        """Handle long press on title image - shows detailed ranking info"""
        game.settings.is_long_press = True
        ranking()
        page.update()

    def handle_click(e):
        """Handle normal click on title image - shows high score if not long pressed"""
        if not game.settings.is_long_press:
            show_highscore(False)
        game.settings.is_long_press = False
        page.update()

    # Attach click handlers to title image container
    imgtitle_container.on_click = handle_click
    imgtitle_container.on_long_press = handle_long_press

    show_highscore(True)
    # Functions

    def get_alternative_paths(current_positions, grid):
        """
        Maintains and updates list of alternative paths based on current selection,
        allowing paths that share positions with the current selection.

        Args:
        current_positions (list): List of currently selected positions
        grid (list): The game grid

        Returns:
        list: List of alternative path lists
        """
        if not current_positions:
            return []

        # If this is the first letter
        if len(current_positions) == 1:
            i, j = current_positions[0]
            letter = grid[i][j]
            alt_paths = [[(i, j)]]  # Start with current position
            # Find all other instances of this letter
            for x in range(4):
                for y in range(4):
                    if grid[x][y] == letter and (x, y) != (i, j):
                        alt_paths.append([(x, y)])
            return alt_paths

        # For subsequent letters
        letter_to_match = grid[current_positions[-1]
                               [0]][current_positions[-1][1]]
        current_alt_paths = game.gridstates.altpos
        new_alt_paths = []

        # For each existing alternative path
        for alt_path in current_alt_paths:
            last_pos = alt_path[-1]
            # Get adjacent positions to the last position in this alternative path
            adjacents = get_adjacent_positions(last_pos[0], last_pos[1])

            # Check each adjacent position
            for (adj_pos, _) in adjacents:
                x, y = adj_pos
                # If it matches the letter and isn't already in this specific alt_path
                if (grid[x][y] == letter_to_match and
                        adj_pos not in alt_path):  # Only check against current alt_path
                    # Create new path with this position added
                    new_path = alt_path + [adj_pos]
                    new_alt_paths.append(new_path)

        return new_alt_paths

    def create_letter_tile(letter, dice_num=None, highlighted=False, selected=False, alternative=False, i=None, j=None, path=None, highlighted_start=None, pinkbubbles=False, valid_next=None, bigarrows=False, opacity_level: float = 1.0, is_cursor=False, cursor_valid=False):
        """  
        Create a clickable letter tile with directional indicators for highlighted words.  
        """

        is_dead = (i, j) in game.words.dead_positions

        # Modify the TILETHEME assignment in create_letter_tile function
        TILETHEME = (ft.Colors.ORANGE if selected
                     # 10% green opacity
                     else ft.Colors.with_opacity(opacity_level, ft.Colors.GREEN) if highlighted
                     else ft.Colors.INVERSE_SURFACE if is_dead and game.settings.dead_reveal
                     else (ft.Colors.BLUE_GREY_900 if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.BLUE_100))

        GRADTHEME = ft.Colors.DEEP_ORANGE_ACCENT if is_dead and game.settings.dead_reveal else ft.Colors.LIME_300

        if game.settings.searchlight_divisor == 0:
            GRAD_LVL_A = 1
            GRAD_LVL_B = 1
            GRAD_LVL_C = 1
        else:
            GRAD_LVL_A = round(
                1 - round(game.settings.searchlight_divisor / 13.5, 2), 2)
            GRAD_LVL_B = round(
                1 - round(game.settings.searchlight_divisor / 8.9, 2), 2)
            GRAD_LVL_C = round(
                1 - round(game.settings.searchlight_divisor / 6.2, 2), 2)
            if GRAD_LVL_A > 0.87:
                GRAD_LVL_A = 0.87

        if (i, j) not in game.words.letter_usage:
            game.words.letter_usage[(i, j)] = 0

        # Get position counts
        # new_position_counts = game.count_remaining_uses()
        # new_uses_remaining = new_position_counts.get((i, j), 0)
        times_used = game.words.letter_usage.get((i, j), 0)
        # (f"Letter: {letter}. Times used: {times_used}, uses remaining: {new_uses_remaining}")

        letter = letter.upper()
        letter = "Qu" if letter == "*" else letter

        tile_dim_ph, tile_dim_const = game.gridstates.letter_tile_dims

        # First, create a function to get the gradient based on direction

        def get_direction_gradient(direction):
            if is_dead:
                fade = GRAD_LVL_C if direction in [
                    "N", "S", "E", "W"] else GRAD_LVL_B
            else:
                fade = GRAD_LVL_C if direction in [
                    "N", "S", "E", "W"] else GRAD_LVL_A
            # Define gradient begin and end points based on compass direction
            begin, end = GRADIENT_MAP.get(
                direction, (ft.Alignment.CENTER, ft.Alignment.CENTER))
            return ft.LinearGradient(
                begin=begin,
                end=end,
                colors=[TILETHEME, TILETHEME, GRADTHEME],
                stops=[0, fade, 1],
            )

        # Check if this position is in valid_next and get its direction
        next_direction = None
        if valid_next:
            for pos, direction in valid_next:
                if pos == (i, j):
                    next_direction = direction
                    break

        # Modify the tile's background based on whether it's a valid next position
        if next_direction:
            tile_background = get_direction_gradient(next_direction)
        else:
            tile_background = TILETHEME

        # Create the main letter text
        letter_text = ft.Text(
            letter,
            size=int(round(tile_dim_ph / 30, 0)),
            color=ft.Colors.ON_INVERSE_SURFACE if is_dead and game.settings.dead_reveal else (
                ft.Colors.WHITE if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.BLACK),
            weight=ft.FontWeight.BOLD,
            font_family="dicefont",
        )

        # Create the dice number text
        dice_text = ft.Text(
            str(dice_num) if dice_num is not None else "",
            size=int(round(tile_dim_ph / 80, 0)),
            color=ft.Colors.ON_INVERSE_SURFACE if is_dead and game.settings.dead_reveal else ft.Colors.ON_SURFACE_VARIANT,
            opacity=0.4,
            weight=ft.FontWeight.NORMAL,
        )

        # Add directional arrow if this tile is part of a highlighted path
        arrow_text = None
        if path and (i, j) in path:  # Check if path is not None before using it
            idx = path.index((i, j))
            if idx < len(path) - 1:
                next_i, next_j = path[idx + 1]
                direction = (next_i - i, next_j - j)
                arrow_text = ft.Text(
                    DIRECTION_ARROWS.get(direction, ""),
                    size=int(round(tile_dim_ph / 14, 0)),
                    # color=ft.Colors.ON_SECONDARY_CONTAINER if selected else ft.Colors.ON_SECONDARY,
                    color=ft.Colors.WHITE70,
                    weight=ft.FontWeight.BOLD,
                    font_family="arrows_font",
                    opacity=0.2 if page.theme_mode == ft.ThemeMode.DARK else 0.4,
                )

        # Add a first-letter marker if this tile is the first letter in the path
        first_letter_marker = None
        # Check if this tile is the first letter or a hint start
        if (path and (i, j) == path[0]) or (highlighted_start and (i, j) == highlighted_start):
            first_letter_marker = ft.Text(
                "★",  # Use a star or any other marker
                size=int(round(tile_dim_ph / 50, 0)),
                color=ft.Colors.ON_SECONDARY_CONTAINER,  # Use a distinct color
                weight=ft.FontWeight.BOLD,
            )

    # Add an end marker if this tile is the last letter in the path
        end_marker = None
        if path and (i, j) == path[-1]:  # Check if this tile is the last letter
            end_marker = ft.Text(
                "●",  # End marker
                size=int(round(tile_dim_ph / 50, 0)),
                color=ft.Colors.ON_SECONDARY_CONTAINER,  # Use a distinct color
                weight=ft.FontWeight.BOLD,
            )

        dicenumbubble = ft.CircleAvatar(bgcolor=TILETHEME, radius=25,
                                        width=int(round(tile_dim_ph / 55, 0)),
                                        height=int(round(tile_dim_ph / 55, 0)),
                                        content=dice_text,
                                        expand=True,
                                        opacity=0.95,
                                        )

        # Stack the letter, dice number, and arrow
        content_stack_controls = [

            ft.Container(
                content=letter_text,
                alignment=ft.Alignment.CENTER,
                width=int(round(tile_dim_ph / 16, 0) * tile_dim_const),
                height=int(round(tile_dim_ph / 16, 0) * tile_dim_const),
            ),

            ft.Container(
                content=dicenumbubble if game.settings.show_dice_nums else None,
                padding=ft.Padding.only(
                                                    left=3,
                                                    top = 0,
                                                    right = 0,
                                                    bottom = 2
                                                ),
                alignment=ft.Alignment.BOTTOM_LEFT,
            ),

        ]

        # Add IDs to containers with animations
        if arrow_text:  # Only add the arrow container if arrow_text is not None
            arrow_container = ft.Container(
                content=arrow_text,
                alignment=ft.Alignment.TOP_CENTER,
                top=-(int(round(tile_dim_ph / 42, 0))),
                left=(int(round(tile_dim_ph / 95, 0))),
                margin=1,
                padding=1,
                expand=True,
                scale=ft.Scale(
                    scale=0.5) if game.settings.do_animations and not bigarrows else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.ELASTIC_IN) if game.settings.do_animations else None,
            )
            # Store the container with a unique ID based on grid position
            container_id = tile_animations.get_arrow_container_id(i, j)
            tile_animations.arrow_containers[container_id] = arrow_container
            content_stack_controls.append(arrow_container)

        if first_letter_marker:  # Only add the first-letter marker if it exists
            tile_animations.first_letter_container = ft.Container(
                content=first_letter_marker,
                alignment=ft.Alignment.TOP_LEFT,  # Position the marker in the top-left corner
                padding=ft.Padding.only(
                                                    left=2,
                                                    top = 2,
                                                    right = 0,
                                                    bottom = 0
                                                ),
                scale=ft.Scale(
                    scale=0.5) if game.settings.do_animations and not bigarrows and highlighted_start is None else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.BOUNCE_OUT)if game.settings.do_animations else None,
            )
            content_stack_controls.append(
                tile_animations.first_letter_container)

        if end_marker:  # Only add the end marker if it exists
            tile_animations.end_marker_container = ft.Container(
                content=end_marker,
                # Position the marker in the top-right corner
                alignment=ft.Alignment.BOTTOM_RIGHT,
                padding=ft.Padding.only(
                                                    left=0,
                                                    top = 2,
                                                    right = 2,
                                                    bottom = 0
                                                ),
                scale=ft.Scale(
                    scale=0.5) if game.settings.do_animations and not bigarrows else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.BOUNCE_OUT) if game.settings.do_animations else None,
            )
            content_stack_controls.append(tile_animations.end_marker_container)

        content_stack_controls: list[ft.Control] = content_stack_controls

        content_stack = ft.Stack(
            controls=content_stack_controls
        )

        # Create the usage count text
        usage_text = ft.Text(
            str(times_used),
            size=int(round(tile_dim_ph / 70, 0)),
            color=ft.Colors.SURFACE,
            font_family="bigwordfont",
        )

        # Create the bubble
        bubble = ft.Container(
            content=ft.CircleAvatar(bgcolor=ft.Colors.YELLOW_700 if pinkbubbles and not is_dead else ft.Colors.SURFACE_TINT,
                                    width=int(round(tile_dim_ph / 43, 0)),
                                    height=int(round(tile_dim_ph / 43, 0)),
                                    content=usage_text,
                                    expand=True,
                                    opacity=0.7,
                                    ),
            alignment=ft.Alignment.TOP_RIGHT,
            right=0,
            top=0,
            width=int(round(tile_dim_ph / 43, 0)),
            height=int(round(tile_dim_ph / 43, 0)),
            expand=True,
        )

        nobubble = ft.Container()

        def tile_clicked(e):
            """Handle tile click events"""
            valid_next = []
            notifier(wipe=True)
            if game.state:  # Only process clicks if game is active
                if i is None or j is None:
                    return
                # Reset previous selections when starting a new word
                if game.words.wordcomplete:  # Only reset if this is the first tile clicked
                    game.gridstates.selected_positions = []  # Clear selected positions
                    game.words.current_word = ""  # Clear current word
                    game.gridstates.altpos = []  # Clear alternative paths
                    # Reset grid display
                    update_grid(grid_view, game.gridstates.grid,
                                game.gridstates.dice_grid)
                    game.words.wordcomplete = False

                valid_next = [(pos, direction) for pos, direction in get_adjacent_positions(i, j)
                              if pos not in [p for p, _ in game.gridstates.selected_positions]]

                valid_next = [(pos, direction) for pos, direction in valid_next
                              if pos not in game.gridstates.selected_positions]

                # Check if position is adjacent to last selected position or is first selection
                if (not game.gridstates.selected_positions or
                        is_adjacent(game.gridstates.selected_positions[-1], (i, j))):

                    # Check if the position has already been selected
                    if (i, j) in game.gridstates.selected_positions:
                        return

                    # Add position to selected positions
                    game.gridstates.selected_positions.append((i, j))
                    play("addaletter")

                    # Update alternative paths
                    grid = game.gridstates.grid
                    if grid is None:
                        return
                    game.gridstates.altpos = get_alternative_paths(
                        game.gridstates.selected_positions,
                        grid
                    )

                    # Update current word
                    letter_to_add = grid[i][j].upper()
                    if letter_to_add == "*":
                        letter_to_add = "QU"
                    elif (letter_to_add == "U" and game.words.current_word.endswith("QU")):
                        letter_to_add = ""  # Suppress the U if it follows QU
                    game.words.current_word += letter_to_add

                    # Update input field
                    word_input.value = game.words.current_word
                    on_input_change(e)
                    # Update grid to show selection
                    update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                                highlighted_positions=set(),
                                selected_positions=game.gridstates.selected_positions,
                                valid_next=valid_next)
                    page.update()
                else:
                    if game.gridstates.selected_positions[-1] == (i, j):
                        backtrack_one(e)
                    return

        dim_for_tile = int(round(tile_dim_ph / 16, 0) * tile_dim_const)
        regular_rad = dim_for_tile/6
        near_circle = dim_for_tile/2

        # Get position usage count from cache
        uses_remaining = game.words.position_counts.get((i, j), 0)

        # Calculate border radius based on remaining uses
        if game.settings.dead_reveal:
            if uses_remaining >= 4:
                border_radius_val = (regular_rad,) * 4  # All corners regular
            elif uses_remaining == 3:
                border_radius_val = (
                    near_circle, regular_rad, regular_rad, regular_rad)
            elif uses_remaining == 2:
                border_radius_val = (
                    near_circle, near_circle, regular_rad, regular_rad)
            elif uses_remaining == 1:
                border_radius_val = (
                    near_circle, near_circle, near_circle, regular_rad)
            elif is_dead:
                border_radius_val = (near_circle,) * 4  # All corners rounded
            else:  # uses_remaining == 0
                border_radius_val = (near_circle,) * 4  # All corners rounded
        else:
            # Default square-ish appearance
            border_radius_val = (regular_rad,) * 4

        # Create the clickable container
        tile = ft.Container(
            content=ft.Stack([
                content_stack,
                bubble if (highlighted or (is_dead and game.settings.dead_reveal)
                           or selected) and game.settings.show_score_bubbles and opacity_level == 1 else nobubble,
            ]),
            clip_behavior=ft.ClipBehavior.NONE,
            gradient=tile_background if isinstance(
                tile_background, ft.LinearGradient) else None,
            bgcolor=tile_background if not isinstance(
                tile_background, ft.LinearGradient) else None,
            opacity=0.85 if is_dead and game.settings.dead_reveal else 1,
            border_radius=ft.BorderRadius.only(top_left=border_radius_val[0], top_right=border_radius_val[1], bottom_right=border_radius_val[2], bottom_left=border_radius_val[3]),
            width=dim_for_tile,
            height=dim_for_tile,
            border=ft.Border.all(
                3 if is_cursor else (1.25 if selected or alternative else 1),
                ft.Colors.CYAN_300 if (is_cursor and cursor_valid) else
                ft.Colors.WHITE if is_cursor else
                ft.Colors.AMBER_500 if selected else
                ft.Colors.AMBER_400 if alternative and game.settings.show_alt_paths else
                ft.Colors.GREY_400
            ),
            on_click=tile_clicked,
        )

        return tile

    def update_reward():
        rewards_container.height = 300
        winning.height = 300
        winning2.height = 150
        winning3.height = 100
        winning4.height = 50
        winning.update()
        winning2.update()
        winning3.update()
        winning4.update()

    def downdate_reward():
        rewards_container.height = 0
        winning.height = 0
        winning2.height = 0
        winning3.height = 0
        winning4.height = 0
        winning4.update()
        winning3.update()
        winning2.update()
        winning.update()

    def create_maze_tile(letter: str, row: int, col: int,
                         tile_w: int = 120, tile_h: int = 100,
                         is_player: bool = False,
                         is_exit: bool = False,
                         is_selected: bool = False,
                         is_cursor: bool = False) -> ft.Container:
        """
        Render a single maze tile.

        Visual states (applied in priority order):
          is_player   -> blue  (player's current position)
          is_exit     -> green (destination)
          is_selected -> amber (tile is in current word path)
          plain       -> theme-appropriate grey
          is_cursor   -> white border ring (controller cursor, combinable with any state)
        """
        if is_player:
            bgcolor = ft.Colors.BLUE_400
            text_color = ft.Colors.WHITE
        elif is_exit:
            bgcolor = ft.Colors.GREEN_500
            text_color = ft.Colors.WHITE
        elif is_selected:
            bgcolor = ft.Colors.AMBER_400
            text_color = ft.Colors.BLACK
        else:
            if page.theme_mode == ft.ThemeMode.DARK:
                bgcolor = ft.Colors.BLUE_GREY_700
                text_color = ft.Colors.WHITE
            else:
                bgcolor = ft.Colors.BLUE_GREY_100
                text_color = ft.Colors.BLACK

        border = ft.border.all(3, ft.Colors.WHITE) if is_cursor else None
        display_letter = letter.replace("*", "Qu").upper()

        return ft.Container(
            content=ft.Text(
                display_letter,
                size=max(10, int(tile_w * 0.28)),
                weight=ft.FontWeight.BOLD,
                color=text_color,
                text_align=ft.TextAlign.CENTER,
            ),
            width=tile_w,
            height=tile_h,
            bgcolor=bgcolor,
            border_radius=tile_h * 0.5,
            border=border,
            alignment=ft.Alignment(0, 0),
            on_click=lambda e, r=row, c=col: maze_tile_clicked(r, c),
        )

    def _maze_tile_dims() -> tuple[int, int]:
        """
        Calculate maze tile width and height from current page dimensions.
        tile_w = page_width / 12 columns
        tile_h = (available_height / 6 rows) * 2/3  — keeps all 6 rows on screen at 1080p
        """
        tile_w = max(60, int(game.gridstates.true_page_width / MAZE_GRID_WIDTH))
        chrome_h = 230  # header ~60 + turn counter ~50 + input row ~70 + margins ~50
        available_h = max(300, game.gridstates.true_page_height - chrome_h)
        tile_h = max(40, int(available_h / MAZE_GRID_HEIGHT * 2 / 3))
        return tile_w, tile_h

    def update_maze_grid():
        """
        Re-render the full 12x6 maze grid into maze_grid_view.
        Reads maze_state for current_tile, exit_tile, selected path, and cursor.
        """
        mg = maze_state["game"]
        if mg is None or not mg.grid:
            return

        tile_w, tile_h = _maze_tile_dims()
        sel_set = set(tuple(p) for p in maze_state["selected"])
        cursor = maze_state["cursor"]

        rows = []
        for row_idx, grid_row in enumerate(mg.grid):
            tiles = []
            for col_idx, letter in enumerate(grid_row):
                pos = (row_idx, col_idx)
                tile = create_maze_tile(
                    letter, row_idx, col_idx,
                    tile_w=tile_w,
                    tile_h=tile_h,
                    is_player=(pos == mg.current_tile),
                    is_exit=(pos == mg.exit_tile),
                    is_selected=(pos in sel_set and pos != mg.current_tile),
                    is_cursor=(pos == cursor),
                )
                tiles.append(tile)
            rows.append(ft.Row(controls=tiles, spacing=4, tight=True))

        maze_grid_view.controls = rows
        maze_grid_view.update()

    def _maze_update_input_display():
        """Update the word input display text from the current selected path."""
        mg = maze_state["game"]
        if mg is None:
            maze_input_display.value = ""
            return
        letters = "".join(
            mg.grid[r][c].replace("*", "Qu").upper()
            for r, c in maze_state["selected"]
        )
        maze_input_display.value = letters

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

    def maze_tile_clicked(row: int, col: int):
        """
        Handle a tap on a maze tile.
        Adds the tile to the path if adjacent to the current tip and not already in path.
        """
        sel = maze_state["selected"]
        if not sel:
            return
        tip_r, tip_c = sel[-1]
        pos = (row, col)

        # Ignore: already somewhere in the path
        if pos in [tuple(p) for p in sel]:
            return

        # Must be adjacent to the current tip
        neighbors = {
            p for p, _ in get_adjacent_positions(
                tip_r, tip_c,
                grid_size=MAZE_GRID_WIDTH,
                grid_height=MAZE_GRID_HEIGHT,
            )
        }
        if pos not in neighbors:
            return

        sel.append(pos)
        _maze_update_input_display()
        update_maze_grid()
        page.update()

    def update_grid(grid_view, game_grid, dice_grid=None, highlighted_positions=None, selected_positions=None, path=None, highlighted_start=None, pinkbubbles=False, valid_next=None, bigarrows=False, opacity_level: float = 1.0, cursor_position=None):
        """Update the visual grid display with directional indicators."""

        alternative_positions = set()
        if game.gridstates.altpos:
            for alt_path in game.gridstates.altpos:
                if alt_path:  # Make sure path exists
                    # alternative_positions.add(alt_path[-1])  # Add last position of each path
                    alternative_positions.update(alt_path)

        # Precompute which positions the cursor can validly move to
        cursor_valid_set: set = set()
        if cursor_position is not None:
            if not (selected_positions or []):
                cursor_valid_set = {(r, c) for r in range(4) for c in range(4)}
            else:
                last = (selected_positions or [])[-1]
                cursor_valid_set = {
                    pos for pos, _ in get_adjacent_positions(last[0], last[1])
                    if pos not in (selected_positions or [])
                }

        grid_view.controls = [
            ft.Row(
                controls=[
                    create_letter_tile(
                        letter,
                        dice_grid[i][j] if dice_grid else None,
                        highlighted=(i, j) in (highlighted_positions or set()),
                        selected=(i, j) in (selected_positions or []),
                        alternative=(i, j) in alternative_positions,
                        i=i,  # Pass grid indices
                        j=j,
                        path=path,  # Pass the path for directional arrows etc
                        highlighted_start=highlighted_start,    # Pass the path for highlight start hint
                        pinkbubbles=pinkbubbles,
                        valid_next=valid_next,
                        bigarrows=bigarrows,
                        opacity_level=opacity_level,
                        is_cursor=cursor_position == (i, j),
                        cursor_valid=cursor_position == (i, j) and (i, j) in cursor_valid_set,
                    )
                    for j, letter in enumerate(row)
                ],
                spacing=5,
                alignment=ft.MainAxisAlignment.CENTER,
            )
            for i, row in enumerate(game_grid)
        ]
        page.update()

    # ── Controller / gamepad helpers ─────────────────────────────────────────

    def refresh_cursor():
        """Redraw the grid with the controller cursor at its current position."""
        if not controller_cursor["active"] or not game.gridstates.grid:
            return
        cursor_pos = (controller_cursor["row"], controller_cursor["col"])
        valid_next = None
        if game.gridstates.selected_positions:
            last = game.gridstates.selected_positions[-1]
            valid_next = [
                (pos, d) for pos, d in get_adjacent_positions(last[0], last[1])
                if pos not in game.gridstates.selected_positions
            ]
        update_grid(
            grid_view,
            game.gridstates.grid,
            game.gridstates.dice_grid,
            selected_positions=game.gridstates.selected_positions,
            valid_next=valid_next,
            cursor_position=cursor_pos,
        )

    def select_cursor_tile():
        """Select (or deselect) the tile currently under the controller cursor."""
        if not game.state:
            return
        i, j = controller_cursor["row"], controller_cursor["col"]
        notifier(wipe=True)
        # Clear a just-completed word before starting a new path
        if game.words.wordcomplete:
            game.gridstates.selected_positions = []
            game.words.current_word = ""
            game.gridstates.altpos = []
            game.words.wordcomplete = False
        # Tapping the last selected tile backtracks one step
        if game.gridstates.selected_positions and game.gridstates.selected_positions[-1] == (i, j):
            backtrack_one(None)
            refresh_cursor()
            return
        # Only allow valid adjacent tiles (or any tile for the first pick)
        if game.gridstates.selected_positions and not is_adjacent(game.gridstates.selected_positions[-1], (i, j)):
            return
        if (i, j) in game.gridstates.selected_positions:
            return
        game.gridstates.selected_positions.append((i, j))
        play("addaletter")
        grid = game.gridstates.grid
        if grid is None:
            return
        game.gridstates.altpos = get_alternative_paths(
            game.gridstates.selected_positions, grid
        )
        letter_to_add = grid[i][j].upper()
        if letter_to_add == "*":
            letter_to_add = "QU"
        elif letter_to_add == "U" and game.words.current_word.endswith("QU"):
            letter_to_add = ""
        game.words.current_word += letter_to_add
        word_input.value = game.words.current_word
        on_input_change(None)
        refresh_cursor()

    def handle_maze_keyboard(e: ft.KeyboardEvent):
        """
        Handle all keyboard/controller input while the maze pagelet is active.

        Cursor is always on the tip of the current path (maze_state["cursor"]).
        Arrow keys move the cursor to an adjacent tile in that direction from the tip.
        """
        mg = maze_state["game"]
        if mg is None:
            return

        key = e.key
        sel = maze_state["selected"]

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
                maze_state["dialog_focus"] = n - 1  # Quit (always last button)
                _maze_dialog_activate()
            return

        # ── Solution view navigation ──────────────────────────────────────────────
        if maze_state["solution_viewing"]:
            if key == "Arrow Left":
                maze_solution_prev()
            elif key == "Arrow Right":
                maze_solution_next()
            elif key in ("Enter", "Game Button A", "F6", "Escape", "Game Button B"):
                exit_solution_view()
            return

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

        # ── Escape: cancel path back to current tile ───────────────────────────
        if key in ("Escape", "Game Button B"):
            if len(sel) > 1:
                maze_state["selected"] = [mg.current_tile]
                maze_state["cursor"] = mg.current_tile
                _maze_update_input_display()
                update_maze_grid()
                page.update()
            return

        # ── Delete/Backspace: undo last tile ───────────────────────────────────
        if key in ("Delete", "Backspace", "Game Button X"):
            maze_undo()
            if maze_state["selected"]:
                maze_state["cursor"] = maze_state["selected"][-1]
                update_maze_grid()
                page.update()
            return

        # ── Enter: confirm cursor tile or submit ───────────────────────────────
        if key in ("Enter", "Game Button A", "F6"):
            cursor = maze_state["cursor"]
            if cursor is None:
                return
            tip = sel[-1] if sel else None
            if cursor == tip:
                # Second Enter on tip = submit
                page.run_task(check_maze_move)
            else:
                # Cursor is a neighbor — add it to path (same logic as maze_tile_clicked)
                maze_tile_clicked(cursor[0], cursor[1])
                maze_state["cursor"] = maze_state["selected"][-1]
                update_maze_grid()
                page.update()
            return

        # ── Arrow keys: move cursor directionally from path tip ────────────────
        delta_map = {
            "Arrow Up":    (-1,  0),
            "Arrow Down":  ( 1,  0),
            "Arrow Left":  ( 0, -1),
            "Arrow Right": ( 0,  1),
        }
        if key not in delta_map:
            return

        dr, dc = delta_map[key]
        cursor = maze_state["cursor"]
        if cursor is None:
            maze_state["cursor"] = mg.current_tile
            cursor = mg.current_tile

        nr, nc = cursor[0] + dr, cursor[1] + dc

        # Clamp to grid bounds
        if not (0 <= nr < MAZE_GRID_HEIGHT and 0 <= nc < MAZE_GRID_WIDTH):
            return

        # Only allow moving to tiles adjacent to the path tip
        tip = sel[-1] if sel else mg.current_tile
        neighbors = {
            p for p, _ in get_adjacent_positions(
                tip[0], tip[1],
                grid_size=MAZE_GRID_WIDTH,
                grid_height=MAZE_GRID_HEIGHT,
            )
        }
        # The cursor can also stay on the tip itself
        neighbors.add(tip)

        if (nr, nc) not in neighbors:
            return

        maze_state["cursor"] = (nr, nc)
        update_maze_grid()
        page.update()

    def _sidebar_update_focus():
        """Highlight the focused sidebar item and scroll to it."""
        idx = sidebar_nav["focus"]
        for i, item in enumerate(SIDEBAR_ITEMS):
            focused = i == idx
            item["container"].bgcolor = ft.Colors.PRIMARY_CONTAINER if focused else None
            item["container"].border = ft.Border.all(2, ft.Colors.PRIMARY) if focused else None
            item["container"].update()

    def _sidebar_activate():
        """Activate the currently focused sidebar item."""
        item = SIDEBAR_ITEMS[sidebar_nav["focus"]]
        if item["type"] == "toggle":
            sw = item["switch"]
            sw.value = not sw.value
            handler = item["handler"]()   # lambda returns the on_change callable
            if handler is not None:
                class _Ev:
                    control: object = None
                ev = _Ev()
                ev.control = sw
                handler(ev)
            sw.update()
        elif item["type"] == "slider":
            pass  # sliders activated via left/right, not A
        elif item["type"] == "button":
            item["action"]()

    async def _sidebar_scroll_to_focus():
        """Scroll the sidebar so the focused item is visible."""
        idx = sidebar_nav["focus"]
        # Approximate 80px per item slot.  Subtract half the visible height so the
        # focused item lands near the middle of the viewport rather than at the top.
        offset = max(0, idx * 80 - 200)
        await sidebar_column.scroll_to(offset=offset, duration=200)

    def _sidebar_nav_key(key: str):
        """Route a key press to sidebar navigation."""
        n = len(SIDEBAR_ITEMS)
        if key == "Arrow Up":
            sidebar_nav["focus"] = (sidebar_nav["focus"] - 1) % n
            _sidebar_update_focus()
            page.update()
            page.run_task(_sidebar_scroll_to_focus)  # type: ignore[unused-coroutine]
        elif key == "Arrow Down":
            sidebar_nav["focus"] = (sidebar_nav["focus"] + 1) % n
            _sidebar_update_focus()
            page.update()
            page.run_task(_sidebar_scroll_to_focus)  # type: ignore[unused-coroutine]
        elif key in ("Arrow Left", "Arrow Right"):
            item = SIDEBAR_ITEMS[sidebar_nav["focus"]]
            if item["type"] == "slider":
                sl = item["slider"]
                delta = -1 if key == "Arrow Left" else 1
                new_val = max(item["min"], min(item["max"], (sl.value or 0) + delta))
                if new_val != sl.value:
                    sl.value = new_val
                    class _Ev:
                        control: object = None
                    ev = _Ev()
                    ev.control = sl
                    item["on_change"](ev)
                    sl.update()
                    page.update()
            elif item["type"] == "toggle":
                _sidebar_activate()

    _mode_detail_map = {
        "Classic": classic_txt,
        "Blitz":   blitz_txt,
        "Rush":    rush_txt,
        "Maze":    "Navigate a 12\u00d76 letter grid by spelling words. Reach the exit tile in the fewest turns.",
    }

    def _dialog_nav_update_focus():
        """Highlight the focused container and update preview text.
        Caller must call page.update() afterwards."""
        idx = dialog_nav["focus"]
        for i, c in enumerate(_DIALOG_NAV_CONTAINERS):
            c.bgcolor = ft.Colors.PRIMARY_CONTAINER if i == idx else None
        mode = _DIALOG_MODE_KEYS[idx % len(_DIALOG_MODE_KEYS)]
        game_mode_text.value = f"Game mode chosen:  {mode}"
        game_mode_detail.value = _mode_detail_map[mode]

    def _apply_mode_and_close_dialog():
        """Close sidebar/pagelet, apply selected mode, close dialog."""
        mode = game_mode_select.value or "Classic"
        _ps_map = {0: "Classic", 1: "Blitz", 2: "Rush"}
        current_mode = "Maze" if maze_pagelet.visible else _ps_map.get(game.settings.playstyle, "Classic")
        close_playstyle_dialog()
        if mode == current_mode:
            page.update()
            return
        if sidebar.visible:
            toggle_sidebar()
        if maze_pagelet.visible:
            close_maze_pagelet()
        if mode == "Maze":
            open_maze_pagelet()  # handles its own page.update()
        elif mode == "Classic":
            game.settings.playstyle = 0
            imgtitle.src = "wordiculumsmall.png"
            deliver_medals()
            page.update()
        elif mode == "Blitz":
            game.settings.playstyle = 1
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumblitzsmall.png"
            deliver_medals(True)
            page.update()
        elif mode == "Rush":
            game.settings.playstyle = 2
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumrushsmall.png"
            deliver_medals(True)
            page.update()

    def _dialog_nav_confirm():
        """Controller A/Enter: apply the D-pad-focused mode and close dialog."""
        _apply_mode_and_close_dialog()

    # ── Keyboard focus stack ─────────────────────────────────────────────────
    # The top of _focus_stack owns all key events.  Anything that opens a modal
    # layer pushes its name; closing it pops.  _current_focus() falls back to
    # scanning visible/open state so stale stack entries can't cause lockout.

    def _push_focus(name: str):
        if not _focus_stack or _focus_stack[-1] != name:
            _focus_stack.append(name)

    def _pop_focus(name: str):
        if name in _focus_stack:
            _focus_stack.remove(name)

    def _current_focus() -> str | None:
        """Return whichever layer currently owns the keyboard."""
        if _focus_stack:
            return _focus_stack[-1]
        # Fallback: derive from actual UI state (handles stale / missed pops)
        if getattr(playstyle_dialog, "open", False):
            return "playstyle_dialog"
        if getattr(settings_dialog, "open", False):
            return "settings_dialog"
        if sidebar.visible:
            return "sidebar"
        return None

    def on_controller_key(e: ft.KeyboardEvent):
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
        # Maze mode intercepts all keyboard input when the pagelet is active
        if maze_pagelet.visible:
            handle_maze_keyboard(e)
            return

        key = e.key

        # ── Modal layer dispatch — top of _focus_stack owns the keyboard ───────
        _focus = _current_focus()
        if _focus == "playstyle_dialog":
            if key in ("Enter", "Game Button A", "F6"):
                _dialog_nav_confirm()
            elif key in ("Escape", "Game Button B"):
                close_playstyle_dialog()
                page.update()
            return
        if _focus == "sidebar":
            if key in ("Escape", "Game Button B", "F1"):
                toggle_sidebar()
                page.update()
            elif key in ("F6", "Game Button A", "Enter"):
                _sidebar_activate()
            elif key in ("Arrow Up", "Arrow Down", "Arrow Left", "Arrow Right"):
                _sidebar_nav_key(key)
            return
        if _focus == "settings_dialog":
            if key in ("Escape", "Game Button B", "F3", "Game Button Left1"):
                close_settings_dialog()
                page.update()
            return

        # Helper: is any modal layer currently open?
        def _dialog_open():
            return _current_focus() is not None

        # ── Global: Escape closes any open dialog ────────────────────────────
        if key in ("Escape", "Game Button B"):
            if getattr(settings_dialog, "open", False):
                close_settings_dialog()
                return
            # Fall through to in-game backtrack logic below

        # ── Global shortcuts (work regardless of controller-mode active flag) ─
        if key in ("F1",):
            toggle_sidebar()
            page.update()
            return

        if key in ("F9",):
            toggle_scores_pagelet(None)
            return

        if key in ("F3", "Game Button Left1"):
            # Settings – only accessible when no game is running (mirrors UI)
            if not game.state:
                if getattr(settings_dialog, "open", False):
                    close_settings_dialog()
                else:
                    open_settings_dialog(None)
            return

        if key in ("F4", "Game Button Start"):
            # New Game when idle, End Game when active
            if game.state:
                if not show_all_btn.disabled:
                    page.run_task(show_all_words, None)
            else:
                if not new_game_btn.disabled:
                    page.run_task(new_game, None)
            return

        if key in ("F5", "Game Button Select"):
            # Play Style dialog – only when no active game
            if not game.state:
                if getattr(playstyle_dialog, "open", False):
                    close_playstyle_dialog()
                else:
                    open_playstyle_dialog(None)
            return

        # ── Navigation – activates controller mode on first arrow key press ──
        # Suppress grid navigation while any dialog is open
        if key in ("Arrow Up", "Arrow Down", "Arrow Left", "Arrow Right"):
            if _dialog_open():
                return
            if not controller_cursor["active"]:
                controller_cursor["active"] = True
            row, col = controller_cursor["row"], controller_cursor["col"]
            if key == "Arrow Up":
                row = max(0, row - 1)
            elif key == "Arrow Down":
                row = min(3, row + 1)
            elif key == "Arrow Left":
                col = max(0, col - 1)
            elif key == "Arrow Right":
                col = min(3, col + 1)
            controller_cursor["row"] = row
            controller_cursor["col"] = col
            refresh_cursor()
            return

        # All remaining in-game actions only apply when controller mode is active
        if not controller_cursor["active"] or _dialog_open():
            return

        if key in ("F6", "Game Button A"):
            # Select tile at cursor
            select_cursor_tile()

        elif key in ("Escape", "Game Button B"):
            # Backtrack one tile; deactivate cursor if path is already empty
            if game.state and game.gridstates.selected_positions:
                backtrack_one(None)
                refresh_cursor()
            else:
                controller_cursor["active"] = False
                if game.gridstates.grid:
                    update_grid(
                        grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                        selected_positions=game.gridstates.selected_positions,
                    )

        elif key in ("F7", "Game Button X"):
            # Clear entire selection
            if game.state:
                undo_selection(None)
                refresh_cursor()

        elif key in ("F8", "Game Button Y"):
            # Submit current word
            if game.state:
                page.run_task(check_word, None)

        elif key in ("F2", "Game Button Right1"):
            # Trigger hint check (available in Classic mode after 77% completion)
            if game.state:
                page.run_task(hint_now_check)

    page.on_keyboard_event = on_controller_key

    # ── End controller helpers ───────────────────────────────────────────────

    async def trigger_animations():
        """Trigger scale animations for containers."""
        try:
            if not game.settings.do_animations:
                return  # Exit if animations are disabled

            containers = [
                container for container in tile_animations.arrow_containers.values()
                if container and container.page  # Only include containers that are on the page
            ] + [
                container for container in [tile_animations.first_letter_container, tile_animations.end_marker_container]
                if container and container.page  # Only include containers that are on the page
            ]

            if not containers:  # If no valid containers, exit
                return

            # Perform the animation sequence
            # Start from 0.5 since that's our initial scale
            scale_sequence = [0.5, 1]
            for scale in scale_sequence:
                for container in containers:
                    container.scale = scale
                page.update()

            await asyncio.sleep(0.35)

            # Update opacity for arrow containers
            for container in tile_animations.arrow_containers.values():
                if container and container.page:
                    container.opacity = 0.65

            # Clear the arrow containers after animation
            tile_animations.arrow_containers.clear()
            page.update()

        except (AttributeError, RuntimeError):
            pass

    def update_progress_markers(total_height, num_divisions):
        if num_divisions <= 1:
            return []

        marker_controls = []

        # Create markers for all divisions except the last one (100%)
        for i in range(1, num_divisions):
            # Calculate position as percentage from top
            relative_position = 1 - (i / num_divisions)

            marker = ft.Container(
                content=ft.Container(
                    width=30,
                    height=2,
                    bgcolor=ft.Colors.BLUE_GREY_200,
                ),
                right=0,  # Align to right side of progress bar
                top=relative_position * total_height,  # Position relative to stack height
            )
            marker_controls.append(marker)

        return marker_controls

    def big_word_progress_updater(do_proc=False):
        # update the progress bar visualisation for big words
        showcrown = False
        try:
            max_length = max(len(word) for word, _ in game.words.all_words)
            if max_length > 5:
                game.words.big_word_threshold = 5
            else:
                game.words.big_word_threshold = max_length-1

            game.words.large_word_count = sum(
                1 for word, _ in game.words.all_words if len(word) > game.words.big_word_threshold)
            big_found = sum(1 for word, _ in game.words.found_words if len(
                word) > game.words.big_word_threshold)
            if game.words.large_word_count > 0:
                big_find_progress = big_found / game.words.large_word_count

                # Update markers
                if isinstance(markers_container.content, ft.Column):
                    markers_container.content.controls = update_progress_markers(
                        outer_container.height,
                        game.words.large_word_count
                    )
            else:
                big_find_progress = 1
                if isinstance(markers_container.content, ft.Column):
                    markers_container.content.controls = []

            try:
                target_percent = float(big_find_progress)
                target_height = target_percent * (outer_container.height or 0)

                progress_container.height = target_height
                progress_container.update()
            except ValueError as e:
                progress_container.height = 0
                progress_container.update()

            # put code to stick a crown on top of progress bar if all big words are found
            if big_found == game.words.large_word_count:
                showcrown = True
        except ValueError:
            big_found = None

        if showcrown:
            crown.opacity = 1
        else:
            crown.opacity = 0

        num_to_find = len(game.words.all_words)

        hint_visualiser.value = HINT_THRESHOLD / \
            100 if game.settings.playstyle == 0 and game.settings.test_grid == False else 1
        if do_proc:
            num_found = len(game.words.found_words)
            try:
                perc = round(((100/num_to_find)*num_found)/100, 2)
            except ZeroDivisionError:
                perc = 0
            score_visualiser.value = perc
            score_under.value = perc
            page.update()

        return big_found

    async def hint_now_check():
        if game.settings.hinting == True:
            toggle_button2.icon = ft.Icons.LIGHTBULB_OUTLINE_ROUNDED
            page.update()

        if not game.settings.hinting:  # check if hinting is enabled
            if percentage_threshold() and game.settings.test_grid == False:
                game.settings.hinting = True
                toggle_button2.icon = ft.Icons.LIGHTBULB_OUTLINE_ROUNDED
                toggle_button2.tooltip = "Click to toggle word percentage display"
                show_snack(page, "Hinting now available. Tap the lightbulb for a hint. Long press lightbulb to regenerate the clues.", bgcolor=ft.Colors.SURFACE_TINT)
                await asyncio.sleep(1.5)

    def add_medal():
        if game.scores.total_score >= PINK_MEDAL[0]:
            settings = load_settings()
            all_medals = settings['medals']
            if len(all_medals) > 0:
                all_medals = filter_valid_medals(all_medals)
            all_medals.append(game.scores.total_score)
            settings['medals'] = all_medals
            save_settings(settings)
            if game.settings.playstyle == 0:
                deliver_medals()
            submit_medals_to_leaderboard(manager)

    async def smooth_progress(progress_bar, start_val: float, end_val: float, step: float = 0.001, delay_ms: int = 25):
        """
        Smoothly updates a progress bar from start_val to end_val

        Args:
            progress_bar: Flet ProgressBar control
            start_val: Starting value (between 0 and 1)
            end_val: Ending value (between 0 and 1)
            step: Increment step (default 0.001)
            delay_ms: Delay between updates in milliseconds (default 25ms)
        """
        current = start_val
        if not game.settings.do_animations or game.settings.playstyle != 0:
            delay_ms = 1

        # Determine if we're increasing or decreasing
        increment = step if end_val > start_val else -step

        while abs(current - end_val) > step:
            current += increment
            if current > 0:
                progress_bar.value = current
                progress_bar.update()
                await asyncio.sleep(delay_ms / 1000)

        # Ensure we hit the exact end value
        progress_bar.value = end_val
        progress_bar.update()

    async def check_word(e, passedword=None):
        """
        Check if the entered word is valid and update the game state accordingly.

        Args:
            e (ft.ControlEvent): The event object from the submit button or enter key.

        This function verifies the word against the game's word list, updates the score, and provides feedback to the user.
        """
        big_word_progress_updater()
        await hint_now_check()
        on_resize(None)
        notifier()

        champion = False
        if game.state:  # Proceed only if the game is active
            validword = False
            word3 = "".join(
                    word_input.value.split()).lower()
            if passedword == None:
                word1 = "".join(
                    word_input.value.split()).lower()  # Normalize the input word
            else:
                word1 = passedword
            word2 = (
                word1.replace("qu", "*") if "qu" in word1 else word1
            )  # Handle 'Qu' as '*' for matching
            word_check_list = [word1, word2]  # List of words to check
            # Check if the word length is below the minimum threshold
            for word in word_check_list:
                effective_length = len(word)
                # Only need to check for * since qu would have been converted
                if '*' in word:
                    effective_length += 1
                if effective_length < game.settings.word_length_min:
                    if len(word) > 0:
                        show_snack(page, f"Word too short! Minimum length is {game.settings.word_length_min}.", bgcolor=ft.Colors.SURFACE_TINT)
                    else:
                        page.overlay[:] = [c for c in page.overlay if not isinstance(c, ft.SnackBar)]
                        page.update()
                        game.words.wordcomplete = True
                        on_input_change(e)
                        undo_selection(None)
                        game.gridstates.selected_positions = []
                        return
                    word_input.value = ""  # Clear the input field
                    game.words.wordcomplete = True
                    on_input_change(e)
                    undo_selection(None)
                    game.gridstates.selected_positions = []
                    return  # Exit the function early
            chances = 0
            for word in word_check_list:
                # First check if word has already been found
                if any(word == found_word for found_word, _ in game.words.found_words):
                    chances += 1
                    if chances == 2:
                        play("alreadyfound")
                        message_display.value = "Word already found!"  # Display already found message
                        message_display.color = ft.Colors.ORANGE    # Set message color to orange
                        # Refresh grid without highlights
                        update_grid(grid_view, game.gridstates.grid,
                                    game.gridstates.dice_grid)
                        undo_selection(None)
                        game.gridstates.selected_positions = []
                        break
                    else:
                        continue

                # Then check if it's a valid word in the grid
                for found_word, path in game.words.all_words:
                    if word == found_word:  # Remove the second condition as we already checked for duplicates
                        score_add = len(word)  # Score is based on word length
                        # Add the word and its path to found words
                        game.words.found_words.add((found_word, path))
                        game.scores.total_score += score_add  # Update the total score
                        update_highscore(None)
                        # Number of words found
                        num_found = len(game.words.found_words)
                        # Number of words that can be found
                        num_to_find = len(game.words.all_words)

                        # Update letter usage counts
                        game.update_letter_usage(path)
                        game.gridstates.altpos = []
                        # Update remaining words and dead letters
                        game.update_remaining_words((found_word, path))
                        game.words.dead_letter_set = game.find_dead_letters()
                        game.words.dead_positions = {
                            (i, j) for i, j, _, _ in game.words.dead_letter_set}

                        num_to_find = len(game.words.all_words)
                        num_found = len(game.words.found_words)

                        try:
                            perc = round(((100/num_to_find)*num_found)/100, 2)
                            lastperc = perc - 0.01
                        except ZeroDivisionError:
                            perc = 0
                            lastperc = 0

                        # Colour the bubbles
                        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                                    selected_positions=game.gridstates.selected_positions,
                                    pinkbubbles=True)
                        page.update()

                        # Move highlight bar
                        await smooth_progress(score_under, lastperc, perc)
                        if game.settings.do_animations and game.settings.playstyle == 0:
                            await asyncio.sleep(0.15)

                        big_found = big_word_progress_updater()
                        max_length = max(len(word)
                                         for word, _ in game.words.all_words)
                        if len(word) == max_length:
                            play("bigword")
                            message_display.color = ft.Colors.LIME_ACCENT_700
                            bigalert = f"You Found the Biggest Word! ({big_found} of {
                                game.words.large_word_count})"
                        elif len(word) > game.words.big_word_threshold:
                            play("bigword")
                            message_display.color = ft.Colors.CYAN_ACCENT_100
                            bigalert = f"You Found a Big Word!({big_found} of {
                                game.words.large_word_count})"
                        else:
                            play("wordaccepted")
                            message_display.color = ft.Colors.GREEN
                            bigalert = ""
                        word_or_words = "words" if num_found != 1 else "word"
                        score_display.value = f"Score: {game.scores.total_score} (Found {num_found} {
                            word_or_words})"
                        # CHECK IF ALL WORDS ARE FOUND AND END THE GAME IF SO
                        if num_found == num_to_find:
                            play("completegame")
                            message_display.value = f"Found word: {word.replace(
                                '*', 'qu')} (+{score_add} points). Game Over! You found all {num_to_find} words! {bigalert}"
                            champion = True
                            submit_score_to_leaderboard(game, manager, force=True)
                            add_medal()
                            # add score to medals in settings
                        else:
                            message_display.value = f"Found word: {word.replace(
                                '*', 'qu')} (+{score_add} points). {bigalert}"
                        found_text = "Found words: " + ", ".join(
                            sorted(word for word, _ in game.words.found_words)
                        ).replace("*", "qu")
                        sync_found_words(found_text)
                        # After adding word to found_words
                        game.update_remaining_words((found_word, path))
                        game.words.dead_letter_set = game.find_dead_letters()
                        game.words.dead_positions = {
                            (i, j) for i, j, _, _ in game.words.dead_letter_set}
                        # Save the game state after a word is successfully found
                        save_game_state(game)
                        submit_score_to_leaderboard(game, manager)
                        # Highlight the path of the found word on the grid

                        update_grid(
                            grid_view,
                            game.gridstates.grid,
                            game.gridstates.dice_grid,
                            highlighted_positions=set(path),
                            path=path,
                            pinkbubbles=True,

                        )
                        validword = True
                        if game.settings.playstyle == 2:
                            add_time_to_rush_timer(len(word))

                        if game.settings.do_animations and game.settings.playstyle == 0:
                            await asyncio.sleep(0.15)

                        if game.settings.do_animations and game.settings.playstyle == 0:
                            await trigger_animations()
                            page.update()
                            await asyncio.sleep(0.05)

                        # Move highlight bar
                        await smooth_progress(score_visualiser, lastperc, perc)

                        if game.settings.do_animations and game.settings.playstyle == 0:
                            await asyncio.sleep(0.15)
                            update_grid(
                                grid_view,
                                game.gridstates.grid,
                                game.gridstates.dice_grid,
                                highlighted_positions=set(path),
                                path=path,
                                pinkbubbles=False,
                                bigarrows=True,)
                            await asyncio.sleep(0.15)

                        update_grid(
                            grid_view,
                            game.gridstates.grid,
                            game.gridstates.dice_grid,
                            highlighted_positions=set(path),
                            path=path,
                            pinkbubbles=False,
                            bigarrows=True,
                            opacity_level=0.25

                        )

                        break  # Exit the inner loop since the word is found
                else:
                    continue  # Continue to next word in word_check_list if this word wasn't found
                break  # Exit outer loop if we found and processed a word
            else:
                # do some more checking for QU words that have already found and would end up being reported as not in list
                if "*" in word3 or "qu" in word3:
                    for found_word, path in game.words.all_words:
                        if word3 == found_word.replace("*", "qu"):
                            # Display already found message
                            message_display.value = f"Word already found ({
                                word3.replace("*", "qu")})!"
                            message_display.color = ft.Colors.ORANGE    # Set message color to orange
                            validword = False
                            undo_selection(None)
                            game.gridstates.selected_positions = []
                            break
                        else:
                            play("notaword")
                            message_display.value = "Word not in list!"
                            message_display.color = ft.Colors.RED
                            undo_selection(None)
                            game.gridstates.selected_positions = []
                else:
                    # If no word was found or matched
                    play("notaword")
                    message_display.value = "Word not in list!"
                    message_display.color = ft.Colors.RED
                    undo_selection(None)
                    game.gridstates.selected_positions = []
                update_grid(grid_view, game.gridstates.grid,
                            game.gridstates.dice_grid)

            word_input.value = ""  # Clear the input field

            # Display a snackbar with the feedback message
            show_snack(page, message_display.value, bgcolor=message_display.color)
            message_display.value = ""
            game.words.wordcomplete = True

            if champion:
                # END OF GAME CONGRATULATIONS REWARD
                update_reward()
                await asyncio.sleep(2.5)
                downdate_reward()
                await show_all_words(None)

            if game.settings.plurals and validword and game.settings.playstyle == 0:
                for found_word, path in game.words.all_words:
                    if word1+"s" == found_word:
                        if any(word1+"s" == found_word for found_word, _ in game.words.found_words):
                            on_input_change(e)
                            return
                        await check_word(None, passedword=word1+"s")
            on_input_change(e)
            game.gridstates.selected_positions = []

    def is_adjacent(pos1, pos2):
        """Check if two positions are adjacent (including diagonally)"""
        i1, j1 = pos1
        i2, j2 = pos2
        return (abs(i1 - i2) <= 1 and
                abs(j1 - j2) <= 1 and
                (i1, j1) != (i2, j2))

    def dead_changed(e):
        if e is not None:  # Only update settings if event is from switch
            settings["dead_letters"] = bool(dead_switch.value)
            debounced_save_settings(settings)
            dead_switch.value = settings["dead_letters"]
            game.settings.dead_reveal = settings["dead_letters"]
            update_grid(grid_view, game.gridstates.grid,
                        game.gridstates.dice_grid)
            page.update()

    def game_mode_changed(e):
        """
        Handle changes in the game mode switch.

        Args:
            e (ft.ControlEvent): The event object from the game mode switch.

        This function updates the word list display based on whether the user wants to see the maximum possible score.
        """

        if e is not None:  # Only update settings if event is from switch
            settings["show_max_score"] = bool(game_mode_switch.value)
            debounced_save_settings(settings)
            game_mode_switch.value = settings["show_max_score"]
            page.update()
        if game.settings.playstyle == 0:
            if (
                isinstance(word_list.content, ft.Column) and len(word_list.content.controls) < 1
            ) or game.state == True:
                if game_mode_switch.value:
                    max_score = sum(
                        len(word) for word, _ in game.words.all_words
                    )
                    gm_str1 = f"Max Possible Words / Score: {len(game.words.all_words)} / {max_score}"
                    gm_str2 = f"Big Word Threshold: {game.words.big_word_threshold+1}"
                else:
                    gm_str1 = ""
                    gm_str2 = ""
                gm_str3 = f"Min Word length threshold: {game.settings.word_length_min}"

                if game.settings.longest:
                    if len(game.words.all_words) > 0:
                        max_length = max(len(word)
                                         for word, _ in game.words.all_words)
                        gm_str4 = f"The longest word is {max_length} letters long."
                    else:
                        gm_str4 = "Word threshold too high for this grid"
                else:
                    gm_str4 = ""

                gm_strings = [s for s in [gm_str1, gm_str3, gm_str4, gm_str2] if s]

                # Update the word list container with max score information
                set_word_list_content(
                    lambda _land: [ft.Text(s) for s in gm_strings]
                )
        elif game.settings.playstyle == 1:  # Blitz Mode
            # Add a countdown timer
            blitz_timer = Countdown(
                BLITZTIMER, on_complete=lambda: end_blitz_game())
            blitz_timer2 = Countdown(
                BLITZTIMER, on_complete=lambda: end_blitz_game())

            def _make_timer_controls(is_landscape, timer=blitz_timer, timer2=blitz_timer2):
                t = timer2 if is_landscape else timer
                controls: list[ft.Control] = [ft.Text("Blitz \n Mode", size=22,
                        color=ft.Colors.BLUE_800, weight=ft.FontWeight.W_600,
                        font_family="timerfont"), t]
                return [ft.Row(controls, wrap=True)]

            set_word_list_content(
                _make_timer_controls,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            )
        elif game.settings.playstyle == 2:
            # Initialize the rush timer with 25 seconds
            game.rush_timer = Countdown(
                RUSHTIME,  # Initial time in seconds
                # Callback to end the game when time runs out
                on_complete=lambda: end_rush_game()
            )
            game.rush_timer2 = Countdown(
                RUSHTIME,  # Initial time in seconds
                # Callback to end the game when time runs out
                on_complete=lambda: end_rush_game()
            )
            def _make_rush_timer_controls(is_land, timer=game.rush_timer, timer2=game.rush_timer2):
                active_timer = timer2 if is_land else timer
                controls: list[ft.Control] = [
                    ft.Text("Rush \n Mode", size=22,
                            color=ft.Colors.BLUE_800, weight=ft.FontWeight.W_600,
                            font_family="timerfont"),
                ]
                if isinstance(active_timer, Countdown):
                    controls.append(active_timer)
                return [ft.Row(controls, wrap=True)]

            set_word_list_content(
                _make_rush_timer_controls,
                alignment=ft.MainAxisAlignment.CENTER,
                horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            )
        page.update()  # Refresh the page to reflect changes

    # Assign the game mode switch event handler
    game_mode_switch.on_change = game_mode_changed
    dead_switch.on_change = dead_changed

    # Function to add time to the rush timer
    def add_time_to_rush_timer(word_length):
        if isinstance(game.rush_timer, Countdown):
            game.rush_timer.seconds += RUSH_MULTIPLIER * \
                word_length  # Add 3 seconds per letter
            game.rush_timer.update()  # Update the timer display
        if isinstance(game.rush_timer2, Countdown):
            game.rush_timer2.seconds += RUSH_MULTIPLIER * \
                word_length  # Add 3 seconds per letter
            game.rush_timer2.update()  # Update the timer display

    # Function to end the rush game
    def end_rush_game():
        submit_btn.disabled = True  # Disable the submit button
        update_settings_icon()

        show_snack(page, "Time's up! The game has ended.", bgcolor=ft.Colors.CYAN_ACCENT_100)

        # Schedule the `show_all_words` coroutine
        undo_selection(None)
        asyncio.create_task(show_all_words(None))

    def end_blitz_game():
        """
        End the Blitz game when the timer reaches zero.
        """
        submit_btn.disabled = True  # Disable the submit button
        update_settings_icon()

        show_snack(page, "Time's up! The game has ended.", bgcolor=ft.Colors.CYAN_ACCENT_100)

        # Schedule the `show_all_words` coroutine
        undo_selection(None)
        asyncio.create_task(show_all_words(None))

    def update_scores_pagelet_theme():
        """Update theme colors for all containers in scores pagelet"""
        bg_color, _ = get_theme_bgcolor()

        # Update all containers in scores tabs
        if isinstance(scores_tabs.content, ft.Column):
            tabs_view = scores_tabs.content.controls[1]  # TabBarView
            if isinstance(tabs_view, ft.TabBarView):
                for tab_content in tabs_view.controls:
                    if isinstance(tab_content, ft.Container) and isinstance(tab_content.content, ft.Column):
                        for container in tab_content.content.controls:
                            if isinstance(container, ft.Container):
                                container.bgcolor = bg_color

                                # Update nested containers (grid items)
                                if isinstance(container.content, ft.GridView):
                                    for grid_item in container.content.controls:
                                        if isinstance(grid_item, ft.Container):
                                            grid_item.bgcolor = bg_color

        # Call refresh_scores to regenerate content with new theme
        refresh_scores(None)
        page.update()

    def theme_changed(e):
        """
        Handle changes in the theme switch.

        Args:
            e (ft.ControlEvent): The event object from the theme switch.

        This function toggles between light and dark themes, updates the UI, and provides feedback to the user.
        """

        # Toggle the theme mode
        page.theme_mode = (
            ft.ThemeMode.DARK
            if page.theme_mode == ft.ThemeMode.LIGHT
            else ft.ThemeMode.LIGHT
        )

        settings["theme"] = "light" if page.theme_mode == ft.ThemeMode.LIGHT else "dark"
        debounced_save_settings(settings)

        # Determine if the new theme is dark
        is_dark = page.theme_mode == ft.ThemeMode.DARK
        base_color = "#1E1E1E" if is_dark else "#FFFFFF"
        sidebar.bgcolor = adjust_theme_shade(base_color, is_dark)

        show_snack(page, "Light Theme" if page.theme_mode == ft.ThemeMode.LIGHT else "Dark Theme", bold=False)

        # Update the theme switch label to reflect the current theme
        switch_label.value = (
            "Light theme" if page.theme_mode == ft.ThemeMode.LIGHT else "Dark theme"
        )

        # Refresh the grid to update tile colors
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)

        # Update the word list if it's currently displayed
        if game.state == False:
            max_score = sum(len(word) for word in game.words.all_words)
            # Calculate progress percentage
            percentage = (
                round((100 / max_score) * game.scores.total_score,
                      2) if max_score > 0 else 0
            )

            # Header text showing all possible words and player progress
            header_text = f"All possible words (Max score: {max_score}, Your score: {game.scores.total_score}, Progress: {percentage}%)"

            # Update the word list container with all possible words and progress information
            set_word_list_content(
                lambda _land: [
                    ft.Text(header_text, size=16, weight=ft.FontWeight.BOLD),
                    format_word_columns(game.words.all_words, page),
                ]
            )
        big_word_progress_updater()
        update_scores_pagelet_theme()
        page.update()  # Refresh the page to reflect changes

    # Assign the theme switch event handler
    theme_switch.on_change = theme_changed

    def handle_newgame_buttons():
        """Toggle enabled/disabled state of game control buttons"""
        if new_game_btn.disabled == False:
            # Disable both buttons if new game button is currently enabled
            new_game_btn.disabled = True
            show_all_btn.disabled = True
        else:
            # Enable both buttons if new game button is currently disabled
            new_game_btn.disabled = False
            show_all_btn.disabled = False

    # Initialize button states on startup
    handle_newgame_buttons()

    async def prog():
        """
        Animate progress bars while waiting for new game to initialize.
        Clears progress values to show indeterminate state.
        """
        while not game.state:
            # Set progress bars to indeterminate state
            score_visualiser.value = None
            score_under.value = None
            await asyncio.sleep(0.2)  # Short delay between animation frames
            page.update()  # Update UI to show animation frame

    async def wordlistcheck():
        # During game initialization or at appropriate points:
        updated, message = check_wordlist_update(game)
        if updated:
            # Reload the wordlist into the game object
            persistent_dir = get_persistent_storage_path()
            wordlist_file = os.path.join(persistent_dir, "wordlist.txt")
            game.full_dict = game.load_wordlist(wordlist_file)
            game._trie = game._build_trie(game.full_dict)
            # Optionally notify user
            show_snack(page, "Word list has been updated")

    async def new_game(e):
        """
        Initialize and start a new game.

        Args:
            e: Button click event object
        """
        play("newgame")
        asyncio.create_task(wordlistcheck())
        # Reset game state and UI
        undo_selection(None)  # Clear any selected letters
        game.reset_game_values()  # Reset game statistics
        on_resize(None)  # Update UI layout for current window size
        game.settings.hinting = False  # Disable hints for new game

        # Show loading message while initializing
        loading_msg = ("Finding all words, and loading random dictionary defintions.\n"
                       "Please wait until this message disappears before entering any words.")
        set_word_list_content(lambda _land: [ft.Text(loading_msg)])
        page.update()  # Update UI to show loading message

        # Load high score for current game mode
        game.scores.highscoreval = int(
            settings["high_score"][game.settings.playstyle])

        # Update button states
        handle_newgame_buttons()

        # Reset progress bar
        progress_container.height = 0

        # Update container dimensions
        on_resize(None)

        # Reset game state
        game.state = False
        # Start the progress indicator task
        prog_task = asyncio.create_task(prog())

        # Enable user input controls
        submit_btn.disabled = False

        # Generate new grid asynchronously using a separate thread
        grid_task = asyncio.create_task(
            asyncio.to_thread(game.generate_new_grid))
        game.gridstates.grid, game.gridstates.dice_grid = await grid_task

        # Initialize second grid for handling Q/Qu letter combinations
        game.gridstates.grid2 = [[None for _ in range(4)] for _ in range(4)]
        if any("*" in sublist for sublist in game.gridstates.grid):
            game.gridstates.grid2 = game.create_q_grid(game.gridstates.grid)

        # Initialize game logic in background thread
        init_task = asyncio.create_task(
            asyncio.to_thread(game.initialize_game))

        # Remove words without definitions if enabled
        if len(game.words.all_words) > 0 and game.settings.test_grid == False:
            removedlen, val_of = await game.post_initialize()
            if removedlen is not None:  # Only update if words were removed
                # Reset remaining words to match filtered word list
                game.words.remaining_words = game.words.all_words.copy()
                game.rebuild_position_counts()
            # Show notification about removed words
            report_removed(removedlen, val_of)

        # Reset game state and update score display
        game.words.found_words.clear()
        game.scores.total_score = 0
        num_found = len(game.words.found_words)
        word_or_words = "words" if num_found != 1 else "word"
        score_visualiser.value = 0
        score_under.value = 0
        score_display.value = f"Score: {game.scores.total_score} (Found {num_found} {word_or_words})"
        message_display.value = ""
        # Update container sizes based on screen height
        if game.gridstates.true_page_height > 600:
            container_height = int(
                round(game.gridstates.true_page_height * 0.12, 0))
        else:
            container_height = int(
                round(game.gridstates.true_page_height * 0.085, 0))

        # Update found words container dimensions and content
        sync_found_words("Found words:")
        found_words_container.height = container_height
        found_words_container.width = int(
            round(game.gridstates.true_page_width * 0.98, 0))

        # Refresh grid display with new layout
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)
        page.update()

        # Wait for game initialization to complete
        await init_task

        # Initialize dead letter detection
        await game.dead_find()
        show_dead_letters()
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid)

        # Start dictionary loading task for classic mode (non-test games)
        if game.settings.playstyle == 0 and game.settings.test_grid == False:
            game.dictionary_task = asyncio.create_task(
                create_dictionary(game.words.all_words))

        # Perform final UI updates
        big_word_progress_updater(do_proc=True)  # Update progress indicators
        update_settings_icon()  # Update settings button state
        handle_newgame_buttons()  # Update game control buttons
        game.state = True  # Set game as active
        await prog_task  # Wait for progress animation to complete
        game_mode_changed(None)  # Update game mode display
        game.scores.temphighscore = game.scores.highscoreval  # Store current high score
        toggle_expand(None)  # Reset expanded/collapsed state of controls
        page.update()  # Refresh all UI elements

    # Update the game mode display if necessary
    new_game_btn.on_click = new_game

    async def new_maze_game():
        """
        Two-phase maze startup:

        Phase 1 (blocks briefly):
          Generate grid -> place start/exit -> reachability BFS.
          Repositions start/exit up to 20 times if unreachable.
          Falls back to full grid regeneration if still failing.
          Shows the grid as soon as a valid path exists.

        Phase 2 (background, non-blocking):
          Runs bfs_optimal in a thread to find the minimum turn count.
          Updates the 'Best: N' display when complete.
          Player can already interact with the grid during this phase.
        """
        # Cancel any in-flight par task from a previous game
        if maze_state["par_task"] is not None and not maze_state["par_task"].done():
            maze_state["par_task"].cancel()

        # Reset state
        maze_state["selected"] = []
        maze_state["cursor"] = None
        maze_state["game"] = None
        maze_state["history"] = []
        maze_state["solution_viewing"] = False
        maze_state["solution_step"] = 0
        maze_state["btn_mode"] = False
        maze_state["btn_focus"] = 0
        maze_state["dialog_open"] = False
        maze_state["dialog_buttons"] = []
        maze_state["dialog_focus"] = 1
        maze_gameplay_row.visible = True
        maze_solution_row.visible = False
        maze_turn_display.value = "Turns: 0  |  Best: —"
        maze_input_display.value = ""
        maze_grid_view.controls = []
        page.update()

        MAX_REPOSITION = 20
        MAX_REGEN = 5

        for _regen in range(MAX_REGEN):
            mg = MazeGame(game._trie, game.full_dict)
            await asyncio.to_thread(mg.generate_grid)

            for _attempt in range(MAX_REPOSITION):
                mg.place_start_exit()
                assert mg.start_tile is not None and mg.exit_tile is not None
                reachable = await asyncio.to_thread(
                    mg.bfs_reachable, mg.start_tile, mg.exit_tile
                )
                if reachable:
                    break
            else:
                continue  # try a fresh grid

            # Reachable - hand control to the player
            maze_state["game"] = mg
            assert mg.current_tile is not None
            maze_state["selected"] = [mg.current_tile]
            maze_state["cursor"] = mg.current_tile
            update_maze_grid()
            maze_turn_display.value = "Turns: 0  |  Best: —"
            page.update()

            # Phase 2 - calculate optimal turns in background
            async def _calculate_par(mg=mg):
                assert mg.start_tile is not None and mg.exit_tile is not None
                opt = await asyncio.to_thread(
                    mg.bfs_optimal, mg.start_tile, mg.exit_tile
                )
                if opt is not None and maze_state["game"] is mg:
                    mg.optimal_turns = opt
                    turns = mg.turns_taken
                    maze_turn_display.value = f"Turns: {turns}  |  Best: {opt}"
                    maze_turn_display.update()

            maze_state["par_task"] = asyncio.create_task(_calculate_par())
            return  # success

        # All regen attempts failed
        show_snack(page, "Could not generate a solvable maze. Please try again.")
        close_maze_pagelet()

    async def check_maze_move():
        """
        Validate the current selected path as a word-move.
        Always costs 1 turn (valid or not).
        On valid: move player to last tile, check for win.
        On invalid: show snackbar, reset path to current tile.
        """
        mg = maze_state["game"]
        if mg is None:
            return
        path = list(maze_state["selected"])
        if len(path) < 2:
            show_snack(page, "Trace a path first — tap tiles to spell a word.")
            return

        is_valid, word = mg.validate_move(path)
        mg.turns_taken += 1

        if not is_valid:
            # Reset path to current tile only
            maze_state["selected"] = [mg.current_tile]
            _maze_update_input_display()
            update_maze_grid()
            best_str = f"{mg.optimal_turns}" if mg.optimal_turns is not None else "—"
            maze_turn_display.value = f"Turns: {mg.turns_taken}  |  Best: {best_str}"
            show_snack(page, f"Not a valid word — turn wasted (turn {mg.turns_taken})")
            page.update()
            return

        # Valid move — push to history and advance player
        maze_state["history"].append(mg.current_tile)
        mg.current_tile = path[-1]
        maze_state["selected"] = [mg.current_tile]
        maze_state["cursor"] = mg.current_tile
        _maze_update_input_display()
        update_maze_grid()
        best_str = f"{mg.optimal_turns}" if mg.optimal_turns is not None else "—"
        maze_turn_display.value = f"Turns: {mg.turns_taken}  |  Best: {best_str}"
        page.update()

        if mg.is_win():
            await show_maze_win()
            return

        # Check for dead end
        if not mg.get_moves_from(mg.current_tile):
            show_snack(page, "Dead end! No valid moves from here. Retreat (+1 turn) or Restart.")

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

        if result_dialog not in page.overlay:
            page.overlay.append(result_dialog)
        result_dialog.open = True
        page.update()
        _maze_dialog_update_focus()  # buttons must be on the page before calling update()

    async def show_all_words(e):
        show_all_btn.disabled = True
        on_resize(None)
        submit_score_to_leaderboard(game, manager, force=True)
        """
        Display all possible words in the grid when the game ends.

        Args:
            e (ft.ControlEvent): The event object from the end game button.

        This function disables input, calculates the maximum score, and shows all words found in the grid.
        """
        if game.state != False:  # Proceed only if the game is active
            game.state = False  # Set game state to ended
            submit_btn.disabled = True  # Disable the submit button
            update_settings_icon()
            found_words_container.height = (
                10  # Reduce container height to hide found words
            )
            if game.settings.playstyle == 0 and game.settings.test_grid == False and game.dictionary_task is not None:
                game.dic = await game.dictionary_task
            # Extract the word part of the tuple and Calculate maximum possible score based on all possible words
            max_score = sum(len(word) for word, _ in game.words.all_words)
            # Total number of possible words
            numwords = len(game.words.all_words)
            # Number of words found by the player
            num_found = len(game.words.found_words)
            if game.scores.total_score == 0:
                num_found = 0
            percentage = (
                round((100 / max_score) * game.scores.total_score,
                      2) if max_score > 0 else 0
            )  # Calculate progress percentage

            # Header text showing all possible words and player progress
            header_str1 = f"All possible words (Max score: {max_score}, Your score: {game.scores.total_score}, Progress: {percentage}%)"
            header_str2 = f"You found {num_found} out of {numwords} words"

            # Update the word list container with all possible words and progress information
            set_word_list_content(
                lambda _land: [
                    ft.Column([
                        ft.Text(header_str1, size=16, weight=ft.FontWeight.BOLD),
                        ft.Text(header_str2),
                    ]),
                    format_word_columns(game.words.all_words, page),
                ]
            )

            save_game_state(game, reset=True)
            if int(game.scores.temphighscore) < int(game.scores.highscoreval):
                show_snack(page, f"You got a new High Score! Old:{game.scores.temphighscore}, New: {game.scores.highscoreval}", bold=False)
            else:
                page.update()

    # Assign the end game button event handler
    show_all_btn.on_click = show_all_words

    def format_word_columns(words, page: ft.Page):
        """
        Format the list of words into columns for display.

        Args:
            words (list): List of tuples containing words and their paths.
            page (ft.Page): The Flet page object for UI adjustments.

        Returns:
            ft.Column: A Flet column with formatted rows of words.

        This function organizes words into columns based on screen width and makes them clickable for highlighting.
        """
        game_ref = game
        grid_view_ref = grid_view

        async def word_clicked(e):
            """
            Handle the click event on a word in the word list.

            Args:
                e (ft.ControlEvent): The event object from the clicked word.

            This function highlights the path of the clicked word on the grid if the game has ended.
            """
            if not game_ref.state:  # Proceed only if the game has ended
                # Get the word from the TextSpan's data
                word = e.control.data

                # Find the word's path from the all_words set
                for w, path in game_ref.words.all_words:
                    if w == word:
                        # Extract positions to highlight
                        highlighted_positions = set(path)
                        update_grid(
                            grid_view_ref,
                            game_ref.gridstates.grid,
                            game_ref.gridstates.dice_grid,
                            highlighted_positions,
                            path=path  # Pass the path for directional arrows
                        )
                        if game.settings.do_animations:
                            await trigger_animations()
                            page.update()
                        break

                # Show the word definition if playstyle is 0
                if game.settings.playstyle == 0 and game.settings.test_grid == False:
                    word_def = game.dic.get(word)
                    if word_def:
                        random.shuffle(word_def)
                        word_def_disp = word_def[0]
                        show_snack(page, f"{word.replace('*', 'qu')} : {word_def_disp}", bold=False)

        def highlight_word(e):
            """
            Highlight the word when the mouse enters its area.

            Args:
                e (ft.ControlEvent): The event object from the mouse enter event.

            This function changes the text color to blue when the mouse hovers over a word.
            """
            e.control.style.color = ft.Colors.BLUE  # Change text color to blue on hover
            e.control.update()  # Update the text control to reflect color change

        def unhighlight_word(e):
            """
            Unhighlight the word when the mouse exits its area.

            Args:
                e (ft.ControlEvent): The event object from the mouse exit event.

            This function restores the original color of the word based on whether it was found or not.
            """
            # Restore original color based on whether word was found
            word = e.control.data  # Retrieve the original word from the TextSpan's data
            if any(word == found_word for found_word, _ in game_ref.words.found_words):
                e.control.style.color = (
                    ft.Colors.GREEN
                )  # Green color if the word was found
            else:  # Set text color based on the current theme
                e.control.style.color = (
                    ft.Colors.BLACK
                    if page.theme_mode == ft.ThemeMode.LIGHT
                    else ft.Colors.WHITE
                )
            e.control.update()  # Update the text control to reflect color change

        # Determine the number of columns based on page width for responsive design
        if game.gridstates.true_page_width < 320:
            cols = 2
        elif game.gridstates.true_page_width < 600:
            cols = 4
        elif game.gridstates.true_page_width < 900:
            cols = 6
        else:
            cols = 8

        # Extract only the word part from the tuples in `words`
        # Prepare the words for display by replacing '*' with 'qu' and sorting them
        display_words = [
            (word.replace("*", "qu"), word)
            for word, _ in sorted(words, key=lambda x: x[0])
        ]

        rows = -(-len(display_words) // cols)  # Calculate the number of rows
        columns = []

        # Distribute words evenly across columns
        for col in range(cols):
            column_words = display_words[col * rows: (col + 1) * rows]
            if column_words:
                columns.append(column_words)

        formatted_rows = []  # Initialize list to hold formatted rows

        # Iterate through each row index
        for row_idx in range(rows):
            row_texts = []  # Initialize list to hold texts for the current row
            for col in columns:
                if row_idx < len(col):
                    # Unpack both versions
                    display_word, original_word = col[row_idx]
                    text_color = (
                        ft.Colors.GREEN
                        if any(
                            original_word == found_word
                            for found_word, _ in game_ref.words.found_words
                        )
                        else (
                            ft.Colors.BLACK
                            if page.theme_mode == ft.ThemeMode.LIGHT
                            else ft.Colors.WHITE
                        )
                    )  # Determine text color based on whether the word was found and the current theme

                    # Create clickable text with TextSpan
                    text = ft.Text(
                        disabled=False,  # Make the text clickable
                        spans=[
                            ft.TextSpan(
                                # Show display version
                                f"{display_word} ({len(original_word)})",
                                ft.TextStyle(
                                    color=text_color,
                                    size=14,
                                    weight=ft.FontWeight.BOLD,
                                    decoration=ft.TextDecoration.UNDERLINE,  # Underline text to indicate clickable
                                ),
                                data=original_word,  # Store original word as data
                                on_click=word_clicked,  # Assign click event handler
                                on_enter=highlight_word,  # Assign mouse enter event handler
                                on_exit=unhighlight_word,  # Assign mouse exit event handler
                            )
                        ],
                    )
                    # Add the text control to the current row
                    row_texts.append(text)

            if row_texts:
                # Add the row of texts to the formatted rows
                formatted_rows.append(
                    ft.Row(
                        controls=row_texts,  # Include all texts in the row
                        spacing=20,  # Space between words in the row
                        wrap=True,  # Allow words to wrap to the next line if needed
                    )
                )

        return ft.Column(
            controls=formatted_rows, spacing=5
        )  # Return the formatted column of rows

    def toggle_sidebar():
        """
        Toggle the visibility of the sidebar.

        This function changes the sidebar's visibility and updates the toggle button icon accordingly.
        """
        sidebar.visible = not sidebar.visible  # Toggle visibility
        if sidebar.visible:
            _push_focus("sidebar")
            sidebar_nav["focus"] = 0
            _sidebar_update_focus()
        else:
            _pop_focus("sidebar")
        toggle_button.icon = (
            ft.Icons.CLOSE
            if sidebar.visible
            else ft.Icons.MENU  # Change icon based on visibility
        )
        update_settings_icon(False)
        page.update()  # Update the page to reflect changes
    toggle_button.on_click = lambda e: toggle_sidebar()

    def percentage_threshold():
        if game.settings.playstyle == 0:
            max_score = sum(len(word) for word, _ in game.words.all_words)
            # Calculate progress percentage as decimal (0-1)
            percentage = (game.scores.total_score /
                          max_score) if max_score > 0 else 0
            # Compare with HINT_THRESHOLD as percentage
            if (percentage * 100) > HINT_THRESHOLD:
                return True
            # when the hint threshold is exceeded start hinting
            # this should be > but flipto < for testing
            notfound = []
            for x, _ in game.words.all_words:
                if x not in [word for word, _ in game.words.found_words]:
                    notfound.append(x)
            # or when there are under five words left start hinting
            # this should be < but flip to > for testing
            if len(notfound) < 6:
                return True
        return False

    async def help_or_hint(e):
        """
        Display a hint for an unfound word when hints are available.
        Shows word pattern, definition, and optionally the first letter.

        Args:
            e: Event object from help/hint button click
        """

        # Check if player has reached the score threshold for hints
        if game.settings.test_grid == False:
            if percentage_threshold() and game.state:
                # Wait for dictionary task to complete and get definitions

                if game.dictionary_task is None:
                    return
                game.dic = await game.dictionary_task

                # Build list of words not yet found
                notfound = []
                for x, _ in game.words.all_words:
                    if x not in [word for word, _ in game.words.found_words]:
                        notfound.append(x)

                # Randomly select a word to hint
                random.shuffle(notfound)

                # Get definition for the selected word based on current hint level
                word_def = game.dic.get(notfound[0])
                wordhintdef = str(word_def[game.settings.hintinglevel])

                # Convert word to circle pattern (○ for vowels, ● for consonants)
                hashed = str(word_to_circles(notfound[0]))

                # Find the path for this word in the grid
                hint_word_path = None
                for word, path in game.words.all_words:
                    if word == notfound[0]:
                        hint_word_path = path
                        break

                # Reveal first letter if few words remain
                # Note: Comment indicates logic should be reversed for production
                if len(notfound) < FIRST_LETTER_REVEAL:
                    # Show first letter in pattern
                    hashed = hashed[:0] + notfound[0][0] + hashed[1:]
                    note_on_first_letter = f"First letter revealed: ({notfound[0][0]})"

                    # Highlight word's starting position on grid
                    update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                                highlighted_start=hint_word_path[0] if hint_word_path else None)
                else:
                    # Calculate remaining clues until first letter reveal
                    remain = len(notfound)-FIRST_LETTER_REVEAL
                    note_on_first_letter = f"First letter will be revealed in {remain + 1} clues"

                # Replace actual word with circle pattern in definition
                word_def_obfuscate = case_insensitive_replace(
                    wordhintdef, notfound[0], hashed)

                hint_close_btn = ft.IconButton(
                    icon=ft.Icons.CLOSE,
                    icon_color=ft.Colors.ON_PRIMARY,
                )
                hint_content = ft.Row(
                    controls=[
                        ft.Column(
                            controls=[
                                ft.Text(
                                    f"{hashed} : {word_def_obfuscate}\n"
                                    "vowels are ○ and consonants are ●\n"
                                    f"{note_on_first_letter}\n"
                                    f"word is {len(hashed)} letters long",
                                    size=14,
                                ),
                            ],
                            expand=True
                        ),
                        ft.Column(
                            controls=[
                                ft.IconButton(
                                    icon=ft.Icons.RESTART_ALT,
                                    icon_color=ft.Colors.ON_PRIMARY,
                                    on_click=lambda _: page.run_task(
                                        handle_long_press_help,
                                        None,
                                        helpcontainer
                                    ),
                                ),
                                hint_close_btn,
                            ],
                            alignment=ft.MainAxisAlignment.START,
                            spacing=0
                        )
                    ],
                    alignment=ft.MainAxisAlignment.SPACE_BETWEEN
                )
                snack = show_snack(page, content=hint_content, show_close_icon=False, duration=30000)
                hint_close_btn.on_click = lambda _: close_snack(snack, page)
            else:
                page.show_dialog(bs)
        else:
            page.show_dialog(bs)

    async def handle_long_press_help(e, control=None):
        active_control = control if control is not None else e.control
        if game.settings.playstyle == 0:
            if game.settings.hinting:
                game.settings.hintinglevel = game.settings.hintinglevel + \
                    1 if game.settings.hintinglevel < 4 else 0
                # Rotate in 30-degree steps from 0 to 360
                # Go slightly past 360 for smoother finish
                for angle in range(0, 390, 30):
                    active_control.rotate = ft.Rotate(angle=angle)
                    active_control.update()
                    await asyncio.sleep(0.05)  # Brief pause between rotations

                # Reset rotation to 0
                active_control.rotate = ft.Rotate(angle=0)
                active_control.update()

    # Set up other button and control event handlers
    toggle_button2.on_click = help_or_hint
    helpcontainer.on_long_press = handle_long_press_help
    word_input.on_submit = check_word
    submit_btn.on_click = check_word

    on_resize(None)
    big_word_progress_updater(do_proc=True)
    # Initial grid setup
    update_grid(grid_view, game.gridstates.grid)

    # Define BottomSheet and helper snack functions

    def helpersnack(e):
        """
        Display a snackbar with a welcome message.

        Args:
            e (ft.ControlEvent): The event object from the bottom sheet dismissal.

        This function shows a snackbar to welcome the player to the game.
        """
        show_snack(page, "Enjoy playing Wordiculum")

    bs = ft.BottomSheet(
        on_dismiss=helpersnack,
        content=ft.Container(
            padding=16,
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Text(
                                "Grid Setup",
                                weight=ft.FontWeight.BOLD,
                                size=13,),
                            ft.Text(
                                "You have a 4 x 4 grid of random letters. Each die shows one letter (Qu can be used as a Q or Qu)", size=12,),
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        controls=[
                            ft.Text(
                                "Word Formation Rules",
                                weight=ft.FontWeight.BOLD,
                                size=13,),
                            ft.Text(
                                "Start with any letter in the grid. Move to any adjacent letter (including diagonals).", size=12,),
                            ft.Text(
                                "Each letter cube can only be used once per word. Must form an unbroken chain/path. Words can be any length.", size=12,),
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        controls=[
                            ft.Text(
                                "Valid Movements",
                                weight=ft.FontWeight.BOLD,
                                size=13,),
                            ft.Text(
                                "Up, down, left, right. Diagonally in any direction.", size=12,),
                        ],
                        wrap=True,
                    ),
                    ft.Row(
                        controls=[
                            ft.Text(
                                "Enter words you find and score 1 point per letter", size=12,),
                            ft.Button(
                                "OK, let's play",
                                height=20,
                                bgcolor=ft.Colors.SECONDARY_CONTAINER,
                                on_click=lambda _: page.pop_dialog()
                            ),
                            ft.Button(
                                "More Detail",
                                height=20,
                                bgcolor=ft.Colors.SECONDARY_CONTAINER,
                                on_click=lambda e: page.run_task(
                                    open_detailed_help_from_bs, e)
                            ),
                        ],
                        wrap=True,
                        expand=3,
                        auto_scroll=True,
                    )
                ],
            )
        )
    )

    async def open_detailed_help_from_bs(e):
        """Handle transition from bottom sheet to detailed help."""
        page.pop_dialog()  # Close bottom sheet first
        page.update()

        await asyncio.sleep(0.1)

        if detailed_help not in page.overlay:
            page.overlay.append(detailed_help)
            detailed_help.open = True
            page.update()

    # Create the detailed help dialog
    detailed_help = ft.AlertDialog(
        modal=True,
        title=ft.Text("Wordiculum Guide", size=20,
                      weight=ft.FontWeight.BOLD, font_family="headersfont"),
        content=ft.Container(
            content=ft.Column(
                controls=[
                    ft.Text("Basic Gameplay", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "Find words by connecting adjacent letters in any direction (including diagonals). "
                        "Each letter can only be used once per word."
                    ),

                    ft.Divider(),
                    ft.Text("Input Methods", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Tapping: Touch letters on the grid to form words\n"
                        "• Typing: Type words directly into the input field\n"
                        "• Clear Selection: Use the block icon to reset your current word\n"
                        "• Backtrack: Click on the last selected letter to remove it"
                    ),

                    ft.Divider(),
                    ft.Text("Visual Aids", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Score bubbles show points for each letter as you select them\n"
                        "• Alternative paths are highlighted when available\n"
                        "• Dead letters (unused in any word) can be ghosted out\n"
                        "• Searchlight beam size is adjustable\n"
                        "• Star size for achievements can be customized\n"
                        "• Animations can be toggled on/off\n"
                        "• Dice numbers in corners can be shown/hidden"
                    ),

                    ft.Divider(),
                    ft.Text("Special Q/Qu Rules", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "Words containing Q can be found two ways:\n"
                        "• Using [Qu] as one tile: Scores regular points (QUEEN = 4 points)\n"
                        "• Using separate [Q][U] tiles: Scores more points (QUEEN = 5 points)"
                    ),

                    ft.Divider(),
                    ft.Text("Found Word Path on Grid", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Toggle animations on/off in the sidebar\n"
                        "• When enabled, shows smooth letter selection animations\n"
                        "• First letter is a star\n"
                        "• Arrow indicators show valid path and direction\n"
                        "• End marker (dot) shows completion of word"
                    ),

                    ft.Divider(),
                    ft.Text("Medal and Ranking System", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Earn a medal if you 100% complete a grid with a score above 74\n"
                        "• Stars appear above the game title to show achievements\n"
                        "• Different colors represent different accomplishments\n"
                        "• Earn titles as you gain more medals and title points\n"
                        "• Earn ranks and peerage titles\n"
                        "• Earn prestige titles, and role titles"
                    ),

                    ft.Divider(),
                    ft.Text("Hint System", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        f"• Available in Classic mode after gaining {HINT_THRESHOLD}% of the points\n"
                        "• Question mark icon changes to lightbulb when hints are available\n"
                        "• Shows word pattern using ○ for vowels and ● for consonants\n"
                        "• Shows number of letters in word, shows dictionary definition\n"
                        "• First letter revealed after multiple hints, and position shown on grid\n"
                        "• Long-press help icon to get a different definition (if it exists)"
                    ),

                    ft.Divider(),
                    ft.Text("Progress Features", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Progress bar above grid shows percentage of words found\n"
                        "• Score tracker shows current points and found word count\n"
                        "• 'BIG WORDS' vertical text shows progress on longer words\n"
                        "• High score tracking for each game mode\n"
                        "• Medal system for exceptional performance"
                    ),

                    ft.Divider(),
                    ft.Text("Game Modes", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        f"• Classic: Relaxed mode, no time limit, word definitions available\n"
                        f"• Blitz: {BLITZTIMER} second time limit, find as many words as you can\n"
                        f"• Rush: Start with {RUSHTIME} seconds, each found word adds time"
                    ),

                    ft.Divider(),
                    ft.Text("Settings (Sidebar)", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Light/Dark theme toggle: Switch between light and dark color themes\n"
                        "• Auto-Focus for faster typing: Automatically focus input field for keyboard users\n"
                        "• Show Max Score option: Display the maximum possible score for the current grid\n"
                        "• Share Grid: Copy current grid to clipboard for sharing via messaging apps\n"
                        "• Load Grid: Import a shared grid from clipboard\n"
                        "• More Settings: Additional options (only available between games)\n"
                        "• Game Modes: Switch between Classic, Blitz, and Rush modes (only available between games)\n"
                        "• Toggle animations: Enable/disable word path animations on the grid\n"
                        "• Show dead letters: Ghost out letters not used in any valid word\n"
                        "• Star size: Adjust the size of achievement stars using slider\n"
                        "• Searchlight beam: Adjust the size of the searchlight effect or turn it off\n"
                        "• Show dice numbers: Toggle visibility of dice position numbers in corners\n"
                        "• Show alternate paths: Highlight alternative valid paths for word formation\n"
                        "• Show score bubbles: Toggle visibility of point values when selecting letters\n"
                        "• Transfer Everything: Backup or restore all game data via clipboard\n"
                    ),

                    ft.Divider(),
                    ft.Text("More Settings", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Minimum word length (2 - 6 letters). Hate finding all the 2 letter words? You can change the lower threshold here. \n"
                        "• Play test grids. A grid with a HUGE max score, a grid with ZERO words, and a grid showing the [Qu] / [Q][U] alternte word path routes.\n"
                        "• Restore Game: Manually restore your last unfinished game. \n"
                        "• Restore Method: Auto restore or manual. \n"
                        "• Auto-Plural Finder: Automatically finds plurals of found words. If you find the singular and there is an S on the grid adjacent to the last letter the game will submit this word too. If it is a valid plural it gets added in to your find word list and you are given the points. \n"
                        "• Reveal length of longest word. Do you want to know if you are trying to find\n"
                        "[U] [N] [S] [O] [I] [L] \n"
                        "or [D] [I] [S] [C] [O] [M] [B] [O] [B] [U] [L] [A] [T] [I] [N] [G]?\n"
                        "Both of which are possible with the grid\n"
                        "[T] [A] [O] [C]\n"
                        "[L] [I] [S] [M]\n"
                        "[U] [N] [B] [I]\n"
                        "[B] [O] [G] [D]\n"
                        "• Remove words with no dictionary definitions from the list of words to find: makes the hinting system useful if your hint has a definition"
                    ),

                    ft.Divider(),
                    ft.Text("Data Management", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Automatic save after each correct word\n"
                        "• Backup all game data (settings, progress, medals) to clipboard\n"
                        "• Restore data on new devices using clipboard\n"
                        "• Share grids with other players\n"
                        "• Import shared grids to play the same puzzle"
                    ),

                    ft.Divider(),
                    ft.Text("End Game Features", size=18,
                            weight=ft.FontWeight.BOLD, font_family="headersfont"),
                    ft.Text(
                        "• Shows all possible words with their paths\n"
                        "• Displays score percentage and total points\n"
                        "• Words are clickable to show paths and definitions\n"
                        "• Green words indicate found words\n"
                        "• Word lengths shown in parentheses"
                    ),
                ],
                scroll=ft.ScrollMode.AUTO,
                spacing=10,
            ),
            width=int(round(game.gridstates.true_page_width * 0.8, 0)),
            height=int(round(game.gridstates.true_page_height * 0.8, 0)),
            padding=20,
        ),
        actions=[
            ft.TextButton("Close", on_click=lambda e: close_detailed_help()),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    # Function to close the detailed help dialog

    def close_detailed_help():
        """Close the detailed help dialog."""
        detailed_help.open = False
        page.update()

    handle_newgame_buttons()
    # Final page update

    page.update()

    # Check if auto-restore is enabled
    if game.settings.restore_method == 0:  # auto - restore
        # Try to load saved game state
        saved_state = load_game_state()
        if saved_state is not None:
            # Update game with saved state data
            update_game_state(game, saved_state)
            # Update progress display
            big_word_progress_updater(do_proc=True)

            # Store remaining words before reinitializing
            saved_remaining_words = game.words.remaining_words
            # Reinitialize game with restore flag
            game.initialize_game(is_restore=True)
            # Restore saved remaining words after initialization
            game.words.remaining_words = saved_remaining_words

            # Filter undefined words if enabled
            removedlen, val_of = await game.post_initialize()
            if removedlen is not None:  # Only filter if words were removed
                # Filter remaining_words to only include words still in all_words
                saved_remaining_words = {word_tuple for word_tuple in saved_remaining_words
                                         if word_tuple[0] in {w[0] for w in game.words.all_words}}
                game.words.remaining_words = saved_remaining_words
            game.rebuild_position_counts()
            # Show notification about removed words
            report_removed(removedlen, val_of)

            # Initialize dictionary task for classic mode
            if game.settings.playstyle == 0 and game.settings.test_grid == False:
                game.dictionary_task = asyncio.create_task(
                    create_dictionary(game.words.all_words))

            # Update UI elements
            update_display(game)  # Update score and found words display
            reset_game_state(game)  # Reset temporary game state
            game_mode_changed(None)  # Update game mode display
            await hint_now_check()  # Check if hints should be enabled

            # Update dead letters display
            await game.dead_find()
            show_dead_letters()

            # Refresh grid display
            update_grid(grid_view, game.gridstates.grid,
                        game.gridstates.dice_grid)

            # Update settings and high score
            update_settings_icon()
            game.scores.temphighscore = game.scores.highscoreval

        # Handle window resize
        on_resize(None)


if __name__ == "__main__":
    ft.run(main, assets_dir="assets")
