"""
Wordiculum

A Boggle-like word game using the Flet framework. Generates a 4x4 grid of letters;
players find words by connecting adjacent letters (including diagonals). Uses a Trie
data structure for efficient word finding. UI built with Flet for responsive interaction.
"""
import flet as ft
import random
import os
import json
import asyncio
import ast
from word_feedback import WordFeedback, AcceptedWord
from pathlib import Path

from config import (
    LEADERBOARD_TERMS, API_KEY, URL_BASE, MODE_NAMES, VERS, CHANGE_LOG,
    CREDITTEXT, GRADIENT_MAP, VOWELS, FIRST_LETTER_REVEAL, NAMELIST,
    MEDAL_POINTS, RANK_TITLES, PRESTIGE_TITLES, PEERAGE_TITLES, ROLE_TITLES,
    ASSETS_DIR, WORDNET_PATH, BLITZTIMER, RUSHTIME, RUSH_MULTIPLIER, HINT_THRESHOLD,
    TIMEOUTLIMIT, MIN_DIM, TILE_DIMS, TILE_DIM_FACTOR,
    PINK_MEDAL, PURPLE_MEDAL, GOLD_MEDAL, DIRECTION_ARROWS, DEFAULT_SETTINGS,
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
    case_insensitive_replace, close_snack, filter_found_words, landscape_board_layout,
    create_app_theme, create_stat_row, board_hud_snapshot, thermometer_caption, BoardCelebration,
)


def show_snack(page, text=None, bgcolor=None, content=None, bold=True, size=14, **kwargs):
    """Display a snackbar notification. Pass text for simple messages, or content for custom controls."""
    if content is None:
        content = ft.Text(
            text or "",
            size=size,
            weight=ft.FontWeight.BOLD if bold else None,
        )
    snack = ft.SnackBar(content=content, bgcolor=bgcolor, **kwargs)
    page.overlay.clear()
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
    Wait until page.width / page.height report real values, then return
    (width, height) as integers — width is always ≤ height (portrait convention).

    Uses page.width/page.height only, not page.window.*, so it works on
    Android where window properties are always None.  Polls up to
    0.5 s to give Flutter time to deliver dims after the
    first render.  Saves valid dims to settings for faster future starts.
    """
    settings = load_settings()
    stored_width, stored_height = settings["page_dims"]

    def _ordered(w, h):
        """Return (smaller, larger) so width is always the short axis."""
        d1, d2 = int(round(w, 0)), int(round(h, 0))
        return (d2, d1) if d1 > d2 else (d1, d2)

    def _valid(w, h):
        return w is not None and h is not None and w >= MIN_DIM and h >= MIN_DIM

    def _should_save(pw, ph, sw, sh):
        return _valid(pw, ph) and (pw, ph) != (sw, sh)

    # Fast path: page already has valid dims (common on warm restarts).
    if _valid(page.width, page.height):
        pw, ph = _ordered(page.width, page.height)
        if _should_save(pw, ph, stored_width, stored_height):
            settings["page_dims"] = [pw, ph]
            debounced_save_settings(settings)
        sv_w = stored_width if _valid(stored_width, stored_height) else 0
        sv_h = stored_height if _valid(stored_width, stored_height) else 0
        return pw, ph

    # Poll: Flutter sends dims asynchronously after the first page render.
    timeout = 0
    while not _valid(page.width, page.height) and timeout < 5:
        await asyncio.sleep(0.1)
        timeout += 1

    if _valid(page.width, page.height):
        pw, ph = _ordered(page.width, page.height)
        if _should_save(pw, ph, stored_width, stored_height):
            settings["page_dims"] = [pw, ph]
            debounced_save_settings(settings)
        sv_w = stored_width if _valid(stored_width, stored_height) else 0
        sv_h = stored_height if _valid(stored_width, stored_height) else 0
        return pw, ph

    # Fallback: stored dims from a previous session on the same device.
    if _valid(stored_width, stored_height):
        return stored_width, stored_height

    # Last resort: portrait-friendly default for mobile.
    return 400, 800


async def nudge_window_layout(page: ft.Page):
    """Trigger a second desktop resize pass for layouts that settle late."""
    await asyncio.sleep(1.5)

    width = page.window.width
    height = page.window.height
    if width is None or height is None:
        return

    page.window.width = width + 1
    page.window.height = height + 1
    page.update()
    await asyncio.sleep(0.2)
    page.window.width = width
    page.window.height = height
    page.update()


def preload_ui():
    """Show honest loading feedback while the local game is prepared."""
    return ft.Container(
        content=ft.Column(
            controls=[
                ft.Text("Wordiculum", size=32, weight=ft.FontWeight.BOLD, font_family="headersfont"),
                ft.Text("Experiment with words", size=16),
                ft.ProgressRing(width=28, height=28, stroke_width=3),
                ft.Text("Preparing your game…", size=14),
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=16,
        ),
        alignment=ft.Alignment.CENTER,
        padding=24,
        expand=True,
    )


async def main(page: ft.Page):
    """
    Main function to set up and run the Wordiculum game using Flet.

    Args:
        page (ft.Page): The Flet page object to build the UI on.

    This function initializes the game, sets up the UI components, and defines event handlers for user interactions.
    """

    # Set the page title and theme
    page.title = "Wordiculum: Experiment with words"
    clipboard = ft.Clipboard()
    # Flet 1.1.4/Python 3.12 can collect services held only by handler closures.
    # Page.data is Python-only: retain one service for this page's lifetime.
    page.data = {"clipboard": clipboard}
    if page.platform == ft.PagePlatform.ANDROID and not page.web:
        await page.set_allowed_device_orientations([ft.DeviceOrientation.PORTRAIT_UP])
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

    page.theme = create_app_theme()

    # Apply theme  from settings
    page.theme_mode = ft.ThemeMode.DARK if settings["theme"] == "dark" else ft.ThemeMode.LIGHT
    page.update()

    # Show the preloading UI
    page.add(preload_ui())
    page.update()

    # Wait for the page dimensions to stabilize
    page_width, page_height = await wait_for_dimensions(page)

    # Clear the preloading UI
    page.controls.clear()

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
        """Keep the live grid and input usable while reusing existing orientation controls."""
        width, height = page.width, page.height
        if not width or not height:
            width, height = load_settings()["page_dims"]
        if not width or not height:
            return
        is_landscape = width > height
        padding = getattr(getattr(page, "media", None), "padding", None)
        vertical_padding = (getattr(padding, "top", 0) or 0) + (getattr(padding, "bottom", 0) or 0)
        layout = landscape_board_layout(width, height, vertical_padding) if is_landscape else None
        game.gridstates.true_page_width = layout["left_width"] if layout else min(width, height)
        game.gridstates.true_page_height = max(width, height)
        if layout:
            right_stuff.width = layout["right_width"]
        set_container_widths()
        input_row.width = game.gridstates.true_page_width * 0.98
        grid_container.width = game.gridstates.true_page_width
        grid_container.padding = ft.Padding.only(
            right=15, top=24 if game.settings.playstyle == 0 else 0)
        if layout:
            game.gridstates.letter_tile_dims = [layout["tile_base"] * 16, 1.3]
            grid_height = 4 * int(layout["tile_base"] * 1.3) + 15
            main_content.content.controls = portrait_controls[3:]
            right_stuff.content.controls = portrait_controls[:3] + landscape_controls
            main_content.content.spacing = 8
            main_content.height = layout["available_height"]
            right_stuff.height = layout["available_height"]
            right_stuff.content.scroll = ft.ScrollMode.AUTO
            right_stuff.content.spacing = 8
            duplicate_found_words_container.width = layout["right_width"]
            duplicate_word_list.width = layout["right_width"]
            duplicate_found_words_container.height = max(48, layout["available_height"] * 0.22)
            duplicate_word_list.height = max(80, layout["available_height"] * 0.35)
            for panel in (duplicate_found_words_container, duplicate_word_list):
                if isinstance(panel.content, ft.Column):
                    panel.content.width = layout["right_width"]
            controls_layout.width = layout["right_width"]
            buttonmessagecontainer.width = layout["right_width"]
            for score_control in (score_stack, score_vis_container, score_display_container,
                                  score_visualiser, hint_visualiser, score_under,
                                  words_progress_stack, points_progress_stack, points_visualiser):
                score_control.width = layout["right_width"] * 0.95
        else:
            full_height = int(round((((height / 16) * ph_const) + 5) * 4))
            # Reserve page insets, row padding,25px meter,gap and the three tile gaps.
            tile_budget = max(1, width - 26 - 15 - 25 - 10 - 15)
            tile_base = min(int(round(max(815, full_height * 3.3) / 16)),
                            max(1, int(tile_budget / (4 * 1.3))))
            game.gridstates.letter_tile_dims = [tile_base * 16, 1.3]
            grid_height = full_height
            right_stuff.content.controls = landscape_controls
            main_content.content.controls = portrait_controls
            main_content.content.spacing = 10
            main_content.height = None
        for indicator in (outer_container, markers_container, progress_stack):
            indicator.height = grid_height
        right_stuff.visible = is_landscape
        word_list.visible = not is_landscape and not (game.settings.playstyle == 0 and game.state)
        duplicate_word_list.visible = not (game.settings.playstyle == 0 and game.state)
        found_words_container.visible = not is_landscape
        layout_play_panels()
        valid_next = None
        if game.gridstates.selected_positions:
            valid_next = get_adjacent_positions(*game.gridstates.selected_positions[-1])
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                    selected_positions=game.gridstates.selected_positions,
                    highlighted_positions=set(), valid_next=valid_next)
        big_word_progress_updater(do_proc=True)
        page.update()

    def layout_play_panels():
        """Use remaining portrait space; keep the board scrollable with a short/keyboard viewport."""
        width, height = page.width or 0, page.height or 0
        padding = getattr(getattr(page, "media", None), "padding", None)
        usable_height = height - (getattr(padding, "top", 0) or 0) - (getattr(padding, "bottom", 0) or 0)
        fill = (0 < width <= height and usable_height >= 600 and game.settings.playstyle == 0
                and game.state and not word_list.visible)
        found_words_container.expand = fill
        main_content.content.scroll = None if fill else ft.ScrollMode.AUTO
        if fill:
            main_content.height = usable_height
            found_words_container.height = None
        elif found_words_container.height is None:
            found_words_container.height = max(80, height * 0.12)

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

        # Prefer page.width/height (works on Android); fall back to
        # page.window.* (desktop) then stored true_page dims.
        window_width = page.width or page.window.width or game.gridstates.true_page_width
        window_height = page.height or page.window.height or game.gridstates.true_page_height

        if window_width > MIN_DIM:
            width_holder = int(round(window_width))
        else:
            width_holder = int(round(game.gridstates.true_page_width))

        # Get window height, using minimum dimension threshold
        if window_height > MIN_DIM:
            height_holder = int(round(window_height))
        else:
            height_holder = int(round(game.gridstates.true_page_height))

        # Set default dimensions if page width is too small
        if game.gridstates.true_page_width < MIN_DIM:
            height_holder = 800
            width_holder = 500

        # Calculate sidebar width based on orientation
        if width_holder > height_holder:
            # 25% of width for landscape
            sidebarwidthval = int(round(width_holder*0.25, 0))
        else:
            # 45% of width for portrait
            sidebarwidthval = int(round(width_holder*0.45, 0))

        # Set title image width
        if width_holder >= 450:
            imgtitle.width = 270  # Fixed width for larger screens
        else:
            # Proportional width for smaller screens
            imgtitle.width = int(round(width_holder * 0.55, 0))
        if width_holder > height_holder:
            imgtitle.width = min(imgtitle.width, max(80, right_stuff.width - 116))

        # Set height proportion constant based on window height
        if height_holder > 750:
            ph_const = 1.3  # Larger constant for taller windows
        else:
            ph_const = 1.1  # Smaller constant for shorter windows

        full_grid_height = int(
            round((((height_holder / 16) * ph_const)+5)*4, 0))



        # Adjust font sizes based on window height
        if height_holder > 600:
            score_display.size = 14
            found_words_display.size = 14
            found_words_display2.size = 14
        else:
            score_display.size = 14
            found_words_display.size = 14
            found_words_display2.size = 14

        # Calculate progress bar dimensions
        full_grid_height = int(
            round((((height_holder / 16) * ph_const)+5)*4, 0))
        outer_container.height = full_grid_height
        markers_container.height = full_grid_height
        progress_stack.height = full_grid_height

        # Calculate width for containers that need to be nearly full width
        main_content.width = game.gridstates.true_page_width
        main_content.alignment = ft.Alignment.CENTER
        NEAR_FULL_WID = int(round(game.gridstates.true_page_width * 0.98, 0))
        found_words_container.height = full_grid_height/2
        # Set widths for various UI containers
        sidebar.width = sidebarwidthval
        found_words_container.width = NEAR_FULL_WID
        if isinstance(found_words_container.content, ft.Column):
            found_words_container.content.width = NEAR_FULL_WID
        if isinstance(word_list.content, ft.Column):
            word_list.content.width = NEAR_FULL_WID
        word_list.width = NEAR_FULL_WID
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

        # Set widths for score-related containers
        score_stack.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        score_vis_container.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        score_display_container.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        score_visualiser.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        hint_visualiser.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        score_under.width = int(
            round(game.gridstates.true_page_width * 0.85, 0))
        score_display.width = None
        for bar in (words_progress_stack, points_progress_stack, points_visualiser):
            bar.width = score_stack.width

        # Set sidebar height
        sidebar.height = int(round(height_holder * .85, 0))

        # scores pagelet sizing
        scores_pagelet.width = int(
            round(width_holder * 0.96, 0))
        scores_pagelet.alignment = ft.Alignment.TOP_CENTER
        scores_pagelet.height = int(
            round(height_holder * 0.90, 0))
        scores_tabs.width = int(
            round(width_holder * 0.90, 0))
        scores_tabs.height = int(
            round(height_holder * 0.78, 0))
        # scores_tabs.grid_items.width = int(round(game.gridstates.true_page_height * 0.4, 0))
        playerdetails.width = int(round(game.gridstates.true_page_width, 0))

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
        if len(logostack.controls) > 2:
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
        score_display.size = 14

        # Update control layout dimensions
        controls_layout.width = NEAR_FULL_WID
        buttonmessagecontainer.width = NEAR_FULL_WID
        page.update()

        # Update big word progress
        big_word_progress_updater()



    # Initialize main game instance
    game = await asyncio.to_thread(WordiculumGame)

    # Controller/gamepad navigation state.
    # 'active' shows the cursor; first arrow key press activates it.
    controller_cursor = {"active": False, "row": 1, "col": 1}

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

    # Session-only display preferences; never added to the saved game schema.
    score_hud_state = {"thermometer": 0}
    score_sync_lock = asyncio.Lock()

    async def sync_scores(force=False):
        """Serialize checkpoint/end-game requests without holding up word input."""
        async with score_sync_lock:
            return await asyncio.to_thread(submit_score_to_leaderboard, game, manager, force=force)

    # Independent word and point progress; both maximums follow Show Max Score.
    score_display = ft.Text("0 points", size=14, font_family="headersfont",
                            text_align=ft.TextAlign.CENTER, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS)
    score_metric_label = ft.Text("0 words found", size=14, font_family="headersfont",
                                 text_align=ft.TextAlign.CENTER, max_lines=1,
                                 overflow=ft.TextOverflow.ELLIPSIS)
    bar_width = game.gridstates.true_page_width * 0.85
    score_visualiser = ft.ProgressBar(
        bgcolor=ft.Colors.TRANSPARENT, color=ft.Colors.with_opacity(0.35, ft.Colors.BLUE_300),
        value=0, height=28, width=bar_width, border_radius=10)
    score_under = ft.ProgressBar(
        bgcolor=ft.Colors.TRANSPARENT, color=ft.Colors.with_opacity(0.35, ft.Colors.BLUE_400),
        value=0, height=28, width=bar_width, border_radius=10)
    hint_visualiser = ft.ProgressBar(
        bgcolor=ft.Colors.with_opacity(0.08, ft.Colors.BLUE_300),
        color=ft.Colors.with_opacity(0.16, ft.Colors.BLUE_300),
        value=1, height=28, width=bar_width, border_radius=10)
    points_visualiser = ft.ProgressBar(
        bgcolor=ft.Colors.with_opacity(0.06, ft.Colors.PINK_300),
        color=ft.Colors.with_opacity(0.35, ft.Colors.PINK_300),
        value=0, height=28, width=bar_width, border_radius=10)
    score_vis_container = ft.Container(
        content=score_metric_label, width=bar_width, height=28,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.45, ft.Colors.BLUE_300)),
        border_radius=10, alignment=ft.Alignment.CENTER)
    score_display_container = ft.Container(
        content=score_display, width=bar_width, height=28,
        border=ft.Border.all(1, ft.Colors.with_opacity(0.45, ft.Colors.PINK_300)),
        border_radius=10, alignment=ft.Alignment.CENTER)
    words_progress_stack = ft.Stack(
        [hint_visualiser, score_under, score_visualiser, score_vis_container],
        width=bar_width, height=28)
    points_progress_stack = ft.Stack(
        [points_visualiser, score_display_container], width=bar_width, height=28)
    score_stack = ft.Column(
        [words_progress_stack, points_progress_stack], width=bar_width,
        height=60, spacing=4, horizontal_alignment=ft.CrossAxisAlignment.CENTER)

    def score_hud_values():
        return board_hud_snapshot(
            game.words.all_words, game.words.found_words, game.scores.total_score,
            show_max=bool(game_mode_switch.value),
        )

    def refresh_score_hud(update_bars=True):
        values = score_hud_values()
        points = board_hud_snapshot(
            game.words.all_words, game.words.found_words,
            score_hud_state.get("feedback_points", game.scores.total_score),
            metric="points", show_max=bool(game_mode_switch.value))
        score_metric_label.value = values["label"]
        score_display.value = points["label"]
        points_visualiser.value = points["fraction"]
        foreground = ft.Colors.WHITE if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.BLACK
        score_display.color = score_metric_label.color = game_buttons_message.color = foreground
        # Hint availability and its marker remain word-based.
        hint_visualiser.visible = game.settings.playstyle == 0
        if update_bars:
            score_visualiser.value = values["fraction"]
            score_under.value = values["fraction"]
        return values

    def refresh_thermometer():
        label, description = thermometer_caption(
            game.words.all_words, game.words.big_word_threshold, score_hud_state["thermometer"])
        big_words_text.controls = create_vertical_text(
            label, size=16 if score_hud_state["thermometer"] == 0 else 13,
            color=ft.Colors.GREEN_200, stroke_color=ft.Colors.GREEN_900,
            spacing=-5, weight=ft.FontWeight.W_200).controls
        thermometer_target.tooltip = description + " Tap to cycle board facts."

    def cycle_thermometer(e):
        score_hud_state["thermometer"] = (score_hud_state["thermometer"] + 1) % 4
        refresh_thermometer()
        page.update()

    manager = LeaderboardManager()
    # Account and preference callbacks must not save competing stale snapshots.
    settings.update(manager.settings)
    manager.settings = settings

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
        margin=ft.Margin.only(top=5),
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
        await clipboard.set(account_info)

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
            clipboard_text = await clipboard.get() or ""

            # Check if it's our formatted account info
            if not clipboard_text.startswith("WORDICULUM_ACCOUNT_INFO"):
                invalid_format_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Invalid Format"),
                    content=ft.Text(
                        "Invalid account info format. Please copy the exact text that was provided when you backed up your account."),
                    actions=[
                        ft.TextButton("OK", on_click=lambda e: close_dialog(
                            e, invalid_format_dialog) , height=48,)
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
                            e, missing_uuid_dialog) , height=48,)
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
                            "OK", on_click=lambda e: close_dialog(e, success_dialog) , height=48,)
                    ],
                )

                # Update any UI elements that display account info
                update_display_fn(opt_in_switch.value)

                page.overlay.append(success_dialog)
                success_dialog.open = True
                page.update()

            # Verify with server
            success, message = await asyncio.to_thread(verify_player, uuid, nickname)

            if not success:
                # UUID verification failed
                verify_dialog = ft.AlertDialog(
                    modal=True,
                    title=ft.Text("Verification Failed"),
                    content=ft.Text(f"{message}\n\n Sorry!"),
                    actions=[
                        ft.TextButton(
                            "Damn :(", on_click=lambda e: close_dialog(e, verify_dialog) , height=48,)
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
                        "OK", on_click=lambda e: close_dialog(e, error_dialog) , height=48,)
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
            result, error = await asyncio.to_thread(api_request, params=params)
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
                    2: ft.Colors.with_opacity(0.7, ft.Colors.WHITE),
                    3: ft.Colors.ORANGE_400
                }.get(i, ft.Colors.LIGHT_BLUE_300)
                player_uuid = score['player_id']

                # Create controls list for the column
                column_controls = [
                    ft.Icon(ft.Icons.EMOJI_EVENTS, size=30, color=medal_color),
                    ft.Text(f"#{i} Global", size=13,
                            weight=ft.FontWeight.BOLD),
                    ft.Text(score['nickname'], size=12),
                    ft.Text(f"{ranking_text}: {score['score']}", size=12),
                ]

                # Only add medals count for Classic mode
                if mode_id == 1:
                    column_controls.append(
                        ft.Text(f"Medals: {score['medals_count']}", size=12))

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

            page_width = page.width or game.gridstates.true_page_width
            page_height = page.height or game.gridstates.true_page_height
            is_landscape = page_width > page_height

            runz = 4 if is_landscape else 1.5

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
                    bottom=game.gridstates.true_page_height)
            )

        score_tab_views = ft.TabBarView(controls=[], expand=True)

        def refresh_scores(e):
            # First load the latest settings to get updated high scores
            settings = load_settings()
            manager.settings.update(settings)  # Keep the shared settings identity
            # Update each tab's content
            score_tab_views.controls[0] = create_mode_container(
                "Classic", 1, ft.Icons.EMOJI_EVENTS, ft.Colors.PINK_300)
            score_tab_views.controls[1] = create_mode_container(
                "Blitz", 2, ft.Icons.BOLT, ft.Colors.BLUE)
            score_tab_views.controls[2] = create_mode_container(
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
                            on_click=refresh_scores,
                            height=48, width=48,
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
                            on_click=refresh_scores,
                            height=48, width=48,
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
            url="https://www.wordiculum.com" , height=48,)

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
                                      color=ft.Colors.with_opacity(0.45, ft.Colors.BLACK), min_lines=2,
                                      text_style=ft.TextStyle(
                                          color=ft.Colors.BLACK, weight=ft.FontWeight.BOLD),
                                      label_style=ft.TextStyle(
                                          color=ft.Colors.with_opacity(0.45, ft.Colors.BLACK), weight=ft.FontWeight.BOLD),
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
            ),
            height=48,
        )

        nicknamecontainer = ft.Container(
            content=ft.ResponsiveRow(
                controls=[nickname_field, nickname_submit],
                spacing=10,
                height=30, width=game.gridstates.true_page_width*2, expand=True
            ), padding=ft.Padding.only(left=2, top=5, right=2, bottom=5),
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
            opt_in_switch.value = bool(e.control.value)
            requested_opt_in = opt_in_switch.value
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
                        opt_in_status = False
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
                status_text.value = ("Please tick 'I consent' before opting into the leaderboard."
                                     if requested_opt_in else "Opted out of leaderboard")
                nickname_field.visible = False
                nickname_submit.visible = False
                nicknamecontainer.height = 30
                opt_in_status = False
                opt_in_switch.value = False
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

        sub_meds = ft.Button("submit medals" , height=48,)
        sub_scores = ft.Button("submit scores" , height=48,)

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
                    ft.TextButton("Cancel", on_click=close_dlg , height=48,),
                    ft.TextButton("Delete", on_click=confirm_delete , height=48,),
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
            visible=manager.settings.get('uuid') is not None,
            height=48,
        )


# Add these buttons to your leaderboard settings UI
        UUIDbackup_button = ft.Button(
            "Backup Account Info",
            on_click=lambda _: page.run_task(copy_account_info_to_clipboard, page, manager),
            icon=ft.Icons.BACKUP,
            height=48,
        )

        UUIDrestore_button = ft.Button(
            "Restore Account Info",
            on_click=lambda _: page.run_task(
                restore_account_info_from_clipboard,
                page,
                manager,
                update_settings_display,  # Pass the function as a parameter
                opt_in_switch
            ),
            icon=ft.Icons.RESTORE,
            height=48,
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

        score_tab_controls: list[ft.Control] = [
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
                    bottom=game.gridstates.true_page_height*1.5)
            ),
        ]
        score_tab_views.controls = score_tab_controls

        scores_tabs = ft.Tabs(
            selected_index=0,
            animation_duration=300,
            length=4,
            content=ft.Column(
                controls=[
                    ft.TabBar(
                        tabs=[
                            ft.Tab("Classic"),
                            ft.Tab("Blitz"),
                            ft.Tab("Rush"),
                            ft.Tab("Leaderboard Settings"),
                        ]
                    ),
                    score_tab_views,
                ],
                expand=True,
                spacing=0,
            ),
            expand=1,
        )
        scores_tabs.data = score_tab_views

        scores_pagelet = ft.Container(
            content=ft.Column(
                controls=[
                    ft.Row(
                        controls=[
                            ft.Text("High Scores", size=22,
                                    weight=ft.FontWeight.BOLD),
                            ft.IconButton(
                                icon=ft.Icons.CLOSE,
                                on_click=lambda e: [setattr(scores_pagelet, 'visible', False),
                                                    setattr(
                                    main_content, 'visible', True),
                                    page.update()],
                                height=48, width=48,
                            )
                        ],
                        alignment=ft.MainAxisAlignment.SPACE_BETWEEN,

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
            height=game.gridstates.true_page_height*3,
            width=game.gridstates.true_page_width*0.95,
        )

        return scores_pagelet, scores_tabs, refresh_scores

    scores_pagelet, scores_tabs, refresh_scores = create_scores_pagelet()

    def toggle_scores_pagelet(e):
        on_resize(None)
        scores_pagelet.visible = not scores_pagelet.visible
        main_content.visible = not main_content.visible
        if sidebar.visible:
            toggle_sidebar()
        refresh_scores(None)
        on_resize(None)
        page.update()

    def on_input_change(e, *, preserve_feedback=False):
        """
        Handle changes to the word input field and update found words display.

        Args:
            e (ft.ControlEvent): The input change event
        """

        feedback = (grid_view.data or {}).get("feedback")
        if feedback and not preserve_feedback and feedback.cancel(refresh=False):
            update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                        selected_positions=game.gridstates.selected_positions, instant=True)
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
        on_change=on_input_change
    )

    # Message Display (for feedback like "Found word" or "Word not in list")
    message_display = ft.Text(
        "",  # Initialize with an empty message
        color=ft.Colors.GREEN,  # Default text color
    )

    # Found Words Display Title
    found_words_display = ft.Text(
        "No words found yet.",  # Initial text indicating where found words will be listed
        size=14,  # Font size based on screen size
        style=ft.TextStyle(height=1.45),
    )
    # Found Words Display Title
    found_words_display2 = ft.Text(
        "No words found yet.",  # Initial text indicating where found words will be listed
        size=14,  # Font size based on screen size
        style=ft.TextStyle(height=1.45),
    )

    # Container for Displaying Found Words
    found_words_container = create_container(
        content=ft.Column(
            # Initialize with the found words title
            controls=[ft.Text("Found words · 0", size=14, font_family="headersfont"), found_words_display],
            scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content exceeds container height
            spacing=6,  # Space between elements in the column
            width=int(
                round(game.gridstates.true_page_width * 0.98, 0)
            ),  # Set width to 98% of page width for responsiveness
            expand=True,  # Allow the container to expand vertically
        ),
        height=container_height,  # Fixed height based on screen size
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ft.Colors.BLUE_300)),  # Set border properties
        border_radius=12,  # Rounded corners for the container
        padding=ft.Padding.all(12),  # Padding inside the container
        margin=ft.Margin.symmetric(horizontal=4, vertical=4),  # Margin above the container
        accent=ft.Colors.BLUE_300,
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
        result, error = await asyncio.to_thread(submit_word_to_api, word, API_KEY)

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
            height=48,
            width=56,
            tooltip="Animations" if setting_key == "do_animations" else label_text,
        )

        # Create the label below the switch
        label = ft.Text(
            label_text,
            size=12,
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

        # Redraw current content; the render signature includes do_animations.
        # Submission replaces marker controls, so never update the old instances.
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
        size=12,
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

    # Calculate sidebar width based on screen dimensions
    # First get valid width value
    page_width = page.width or game.gridstates.true_page_width
    page_height = page.height or game.gridstates.true_page_height

    if page_width > MIN_DIM:
        width_holder = int(round(page_width))
    else:
        width_holder = int(round(game.gridstates.true_page_width))

    # Get valid height value
    if page_height > MIN_DIM:
        height_holder = int(round(page_height))
    else:
        height_holder = int(round(game.gridstates.true_page_height))

    # Set sidebar width - narrower for landscape, wider for portrait
    if width_holder > height_holder:
        sidebarwidthval = int(round(width_holder*0.25, 0)
                              )  # 25% width in landscape
    else:
        sidebarwidthval = int(round(width_holder*0.45, 0)
                              )  # 45% width in portrait

    async def share_grid():
        """
        Share current game grid by copying to clipboard.
        For active games, resets found words and score to allow fresh start.
        For completed games, uses saved share state.
        """
        try:
            if game.state:
                sharevals = load_game_state()
            else:
                # Completed-board state is in writable storage, not bundled assets.
                sharevals = load_game_state(filename="share_state.json")
            if sharevals is None:
                raise ValueError("No saved grid available to share.")
            # Share a fresh board in both cases; never modify the stored progress.
            sharevals['found_words'] = {('', ())}
            sharevals['total_score'] = 0
            sharevals['selected_positions'] = []
            sharevals['current_word'] = ""
            sharevals['remaining_words'] = {('', ())}
            sharevals['letter_usage'] = {}
            sharevals['wordcomplete'] = False
            encrypted = encrypt_data(str(sharevals), gridshare=True)
            await clipboard.set(str(encrypted))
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
                data = await clipboard.get()
                if data is None:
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
                        create_dictionary(game.words.all_words, game.dic))

                # Update UI elements
                update_display(game)
                reset_game_state(game)

                # Clear empty found words if present
                if len(game.words.found_words) == 1:
                    if list(game.words.found_words)[0][0] == "":
                        game.words.found_words.clear()

                # Enable game controls
                game.state = True
                word_input.disabled = False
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
        height=48, width=48,
    )

    # Game modes label
    play_style_label = ft.Text(
        "Game Modes",
        size=12,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Game modes button with tooltip
    play_style_icon = ft.IconButton(
        icon=ft.Icons.AV_TIMER_ROUNDED,
        tooltip="Game Modes",
        height=48, width=48,
    )

    # Share functionality label
    share_label = ft.Text(
        "Share",
        size=12,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Share button with tooltip
    share_icon = ft.IconButton(
        icon=ft.Icons.IOS_SHARE,
        tooltip="Share your grid",
        height=48, width=48,
    )

    # Assign share function to button
    share_icon.on_click = lambda e: page.run_task(share_grid)

    # Load functionality label
    load_label = ft.Text(
        "Load",
        size=12,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )

    # Load button with tooltip
    load_icon = ft.IconButton(
        icon=ft.Icons.FILE_DOWNLOAD_SHARP,
        tooltip="Load shared grid",
        height=48, width=48,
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
        if celebration.cancel():
            downdate_reward()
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
        refresh_score_hud(update_bars=False)

        # Update found words list
        found_text = "Found words: " + ", ".join(
            sorted(word for word, _ in game.words.found_words)
        ).replace("*", "qu")
        sync_found_words(found_text)

        # Calculate and update progress percentage
        current_percentage = score_hud_values()["fraction"]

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
                        create_dictionary(game.words.all_words, game.dic))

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
    restore_game = ft.FilledButton("Restore Game", icon=ft.Icons.RESTORE)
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
        size=12,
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
        size=12,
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
        "Submit", on_click=validate_candidate_word , height=48,)  # Button to submit entered words

    # Create UI elements for undefined word filtering settings
    undefined_switch = ft.Switch(
        # Initialize switch value from settings
        value=settings["undefined_filter"])
    # Set game setting from stored settings
    game.settings.remove_undefined = settings["undefined_filter"]
    # Create label for undefined filter switch
    undefined_label = ft.Text(
        "Remove Undefined",
        size=12,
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
                        controls=[new_word, cand_submit_btn]), padding=ft.Padding.only(left=0, top=5, right=0, bottom=5)),
                    candidate_result_container

                ],
                spacing=4,
                scroll=ft.ScrollMode.AUTO,  # Enable scrolling for content
            ),
            width=int(round(game.gridstates.true_page_width * 0.95, 0)),
            expand=True,
        ),
        actions=[
            ft.TextButton("Close", on_click=lambda e: close_settings_dialog() , height=48,),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_settings_dialog(e):
        """Open the settings dialog and initialize control values"""
        feedback.cancel()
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
        page.update()

    def close_settings_dialog():
        """Close the settings dialog"""
        settings_dialog.open = False
        on_resize(None)

    # Assign click handler to settings icon
    settings_icon.on_click = open_settings_dialog

    def radiogroup_changed(e):
        """Handle changes to game mode selection"""
        # Update game mode text
        game_mode_text.value = f"Game mode chosen:  {e.control.value}"

        # Update game settings based on selected mode
        if e.control.value == "Classic":
            game_mode_detail.value = classic_txt
            game.settings.playstyle = 0
            imgtitle.src = "wordiculumsmall.png"
            deliver_medals()  # Show medals in classic mode
        elif e.control.value == "Blitz":
            game_mode_detail.value = blitz_txt
            game.settings.playstyle = 1
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumblitzsmall.png"
            deliver_medals(True)  # Hide medals in blitz mode
        elif e.control.value == "Rush":
            game_mode_detail.value = rush_txt
            game.settings.playstyle = 2
            hint_visualiser.value = 1
            imgtitle.src = "wordiculumrushsmall.png"
            deliver_medals(True)  # Hide medals in rush mode
        page.update()

    # Text descriptions for different game modes
    classic_txt = "Take your time to find as many words as possible. No pressure - end the game when you're ready. Perfect for learning and improving your word-finding skills."
    blitz_txt = f"Race against the clock! You have {BLITZTIMER} seconds to find as many words as possible. Can you beat your high score before time runs out?"
    rush_txt = f"Start with {RUSHTIME} seconds and hunt for words to survive! Each word you find adds precious seconds to your timer ({RUSH_MULTIPLIER} seconds per letter). How long can you keep going?"

    # UI elements for game mode selection
    game_mode_text = ft.Text()  # Text to display current game mode
    game_mode_detail = ft.Text()  # Text to display game mode details
    game_mode_select = ft.RadioGroup(content=ft.Column([
        ft.Radio(value="Classic", label="Classic"),
        ft.Radio(value="Blitz", label="Blitz"),
        ft.Radio(value="Rush", label="Rush")]), on_change=radiogroup_changed)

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
                ],
                spacing=10,
            ),
            width=int(round(game.gridstates.true_page_width*0.8, 0)), expand=True,),
        actions=[
            ft.TextButton(
                "Close", on_click=lambda e: close_playstyle_dialog() , height=48,),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    def open_playstyle_dialog(e):
        """Open dialog for selecting game play style"""
        feedback.cancel()
        on_resize(None)
        if playstyle_dialog not in page.overlay:
            page.overlay.append(playstyle_dialog)
        playstyle_dialog.open = True
        page.update()

    def close_playstyle_dialog():
        """Close the game play style dialog"""
        playstyle_dialog.open = False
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
            padding=ft.Padding.only(top=110),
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
            padding=ft.Padding.only(top=10),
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
            padding=ft.Padding.only(top=10),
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
            padding=ft.Padding.only(top=10),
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
            ft.TextButton("Close", on_click=lambda e: page.pop_dialog() , height=48,)
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )

    # Container with button to show credits
    credits_container = ft.Container(
        ft.Button("Show Credits", on_click=lambda e: page.show_dialog(credits_view),
                          bgcolor=ft.Colors.TERTIARY_CONTAINER, height=48,),
    )

    # Helper functions for creating UI components
    # Container for displaying the word list
    word_list = create_container(
        content=ft.Column(
            scroll=ft.ScrollMode.AUTO,
            height=200,
            controls=[ft.Text("")],
        ),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ft.Colors.PURPLE_300)),
        border_radius=12,
        height=200,
        expand=True,
        padding=ft.Padding.all(12),
        margin=ft.Margin.symmetric(horizontal=4, vertical=4),
        width=game.gridstates.true_page_width,
        accent=ft.Colors.PURPLE_300,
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
    submit_btn = ft.Button(
        "Submit", height=48, bgcolor=ft.Colors.PRIMARY, color=ft.Colors.ON_PRIMARY,
    )
    new_game_btn = ft.Button("New Game" , height=48,)  # Button to start a new game
    show_all_btn = ft.Button(
        "End Game",
        height=48,
    )  # Button to end the current game and show all words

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
        padding=ft.Padding.only(left=8, right=8),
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

    bottom_section.padding = ft.Padding.only(left=sidebarwidthval*0.1)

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
                size=12,
            ),
            actions=[
                ft.TextButton("OK", on_click=close_dialog , height=48,)
            ],
        )

        # Get paths to settings and game state files
        setpath = settings_f_path("settings.json")
        gamepath = settings_f_path("game_state.json")

        try:
            if setpath is None:
                raise ValueError("Settings path is unavailable.")

            # Combine settings and game state into single object
            combined_data = {}
            with open(setpath, 'r') as f:
                combined_data["settings"] = json.load(f)

            if gamepath and os.path.exists(gamepath):
                with open(gamepath, 'r') as f:
                    combined_data["game_state"] = json.load(f)

            # Convert to JSON and encrypt
            json_str = json.dumps(combined_data, indent=2, ensure_ascii=False)
            encrypted = encrypt_data(json_str)
            await clipboard.set(encrypted)

        except Exception as e:
            # Show error dialog if backup fails
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Error"),
                content=ft.Text(f"Error: {e}",
                                size=12,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog , height=48,)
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
            if setpath is None:
                raise ValueError("Settings path is unavailable.")

            # Get encrypted data from clipboard and decrypt
            encrypted = await clipboard.get()
            if encrypted is None:
                raise ValueError("Clipboard is empty.")
            decrypted = decrypt_data(encrypted)
            combined_data = json.loads(decrypted)

            # Save settings if present
            if "settings" in combined_data:
                with open(setpath, 'w') as f:
                    json.dump(combined_data["settings"],
                              f, indent=2, ensure_ascii=False)

            # Save game state if present
            if "game_state" in combined_data:
                if gamepath is None:
                    raise ValueError("Game state path is unavailable.")
                with open(gamepath, 'w') as f:
                    json.dump(combined_data["game_state"],
                              f, indent=2, ensure_ascii=False)

            # Show success dialog
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Success"),
                content=ft.Text(f"Data restored successfully. Please restart the app to apply changes.",
                                size=12,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog , height=48,)
                ],
            )

        except Exception as e:
            # Show error dialog if restore fails
            dialog = ft.AlertDialog(
                modal=True,
                title=ft.Text("Error"),
                content=ft.Text(f"Error: {e}",
                                size=12,),
                actions=[
                    ft.TextButton("OK", on_click=close_dialog , height=48,)
                ],
            )

        # Show success/error dialog
        page.overlay.append(dialog)
        dialog.open = True
        page.update()

    # Container for backup/restore buttons
    back_up_restore_container = ft.Container(
        content=ft.Row([
            ft.Button(
                "Backup", on_click=lambda e: page.run_task(backup_game_state) , height=48,),
            ft.Button(
                "Restore", on_click=lambda e: page.run_task(restore_game_state) , height=48,),
        ], spacing=10, alignment=ft.MainAxisAlignment.CENTER, wrap=True),
        padding=ft.Padding.only(left=5, top=0, right=5, bottom=75), margin=2
    )

    # Set up theme-related values
    adjusted_color = base_color  # Will be adjusted in adjust_theme_shade function
    # Set initial theme mode from settings
    page.theme_mode = ft.ThemeMode.DARK if settings["theme"] == "dark" else ft.ThemeMode.LIGHT
    theme_switch.value = True if settings["theme"] == "light" else False
    switch_label.value = "Light theme" if settings["theme"] == "light" else "Dark theme"
    page.update()

    # Main sidebar container to hold all options and controls
    sidebar = ft.Container(
        content=ft.Column(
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
                ft.Divider(),
                credits_container,  # Game credits display
                ft.Divider(),
                focus_switch_container,  # Auto-focus for input field
                ft.Divider(),
                game_modes_container,  # Game mode selection
                ft.Divider(),
                ft.Text("Transfer Everything", size=12,
                        font_family="headersfont"),
                back_up_restore_container,  # Backup/restore functionality
            ],
            width=sidebarwidthval,  # Width based on screen size
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content overflows
        ),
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
        width=48, height=48, tooltip="Game Play Guide",
    )

    # Toggle button for sidebar visibility
    toggle_button = ft.IconButton(
        icon=ft.Icons.CLOSE if sidebar.visible else ft.Icons.MENU,
        width=48, height=48, tooltip="Settings",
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
        width=25,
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
                margin=ft.Margin.only(bottom=spacing)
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
        width=25,
        fit=ft.BoxFit.CONTAIN,
    )

    # Create animated progress bar container
    progress_container = ft.Container(
        gradient=ft.LinearGradient(
            begin=ft.Alignment.TOP_CENTER,
            end=ft.Alignment.BOTTOM_CENTER,
            colors=[ft.Colors.LIGHT_GREEN_300, ft.Colors.GREEN],
        ),
        width=25,
        height=0,  # Initial height
        border_radius=8,
        padding=0,
        animate=ft.Animation(1800, ft.AnimationCurve.BOUNCE_OUT),
    )

    # Container for progress markers
    markers_container = ft.Container(
        width=25,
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
                alignment=ft.Alignment.BOTTOM_CENTER,
            ),
            ft.Container(  # Crown image
                content=crown,
                top=-0,
                left=0,
                alignment=ft.Alignment.TOP_LEFT,
            ),
            ft.Container(  # "BIG WORDS" text
                content=ft.Column(
                    controls=[
                        big_words_text,
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=5,
                ),
                bottom=10,
                left=5,
                alignment=ft.Alignment.BOTTOM_CENTER,
            ),
        ],
        width=25,
        height=full_grid_height,
    )

    thermometer_target = ft.Container(
        content=progress_stack, on_click=cycle_thermometer,
        tooltip="Tap thermometer: big-word threshold, longest length, longest-word count",
    )

    # Main container combining grid and progress display
    grid_container = ft.Container(
        content=ft.Row(
            controls=[
                grid_view,  # Game grid
                thermometer_target,  # Same meter; taps reveal existing board facts
            ],
            alignment=ft.MainAxisAlignment.CENTER,
            vertical_alignment=ft.CrossAxisAlignment.START,
        ),
        padding=ft.Padding.only(right=15),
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
        width=48, height=48,
        tooltip="Show or hide game controls",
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
        width=48, height=48,
        tooltip="Leaderboard",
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
        height=48,
        expand=True,
        content=game_buttons_message,
        alignment=ft.Alignment.CENTER,
    )

    # Layout container for game controls section
    controls_layout = ft.Container(
        width=game.gridstates.true_page_width*0.88,
        expand=True,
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
                    padding=ft.Padding.only(left=10),
                    width=58,
                    content=expand_icon,
                    alignment=ft.Alignment.CENTER_LEFT,
                ),

                # Leaderboard button layer
                ft.Container(
                    padding=ft.Padding.only(right=10),
                    width=58,
                    content=leaderboard_icon,
                    alignment=ft.Alignment.CENTER_RIGHT,
                    right=0,
                ),
            ],
        )
    )

    # Create duplicate containers for landscape mode
    landscape_panel_width = (page.width or game.gridstates.true_page_width) - game.gridstates.true_page_width

    duplicate_found_words_container = create_container(
        content=ft.Column(
            # Initialize with the found words title
            controls=[ft.Text("Found words · 0", size=14, font_family="headersfont"), found_words_display2],
            scroll=ft.ScrollMode.AUTO,  # Enable scrolling if content exceeds container height
            spacing=6,  # Space between elements in the column
            width=landscape_panel_width,
            expand=True,  # Allow the container to expand vertically
        ),
        height=container_height,  # Fixed height based on screen size
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ft.Colors.BLUE_300)),  # Set border properties
        border_radius=12,  # Rounded corners for the container
        padding=ft.Padding.all(12),  # Padding inside the container
        margin=ft.Margin.symmetric(horizontal=4, vertical=4),  # Margin above the container
        accent=ft.Colors.BLUE_300,
    )

    duplicate_word_list = create_container(
        content=ft.Column(
            scroll=ft.ScrollMode.AUTO,
            height=int(round(game.gridstates.true_page_height * 0.65, 0)),
            controls=[ft.Text("")], expand=True
        ),
        border=ft.Border.all(1, ft.Colors.with_opacity(0.30, ft.Colors.PURPLE_300)),
        border_radius=12,
        padding=ft.Padding.all(12),
        margin=ft.Margin.symmetric(horizontal=4, vertical=4),
        width=landscape_panel_width,
        accent=ft.Colors.PURPLE_300,
    )

    # Create a container for the duplicate content
    right_stuff = ft.Container(
        content=ft.Column([
            duplicate_found_words_container,
            duplicate_word_list
        ]),
        right=0,
        width=landscape_panel_width,
        visible=False  # Initially hidden
    )

    # --- Landscape/portrait sync helpers ---
    def sync_found_words(text):
        """Update both portrait and landscape found words displays."""
        body = text.removeprefix("Found words:").strip() or "No words found yet."
        found_words_display.value = body
        found_words_display2.value = body
        heading = f"Found words · {len(game.words.found_words)}"
        for panel, display in ((found_words_container, found_words_display),
                               (duplicate_found_words_container, found_words_display2)):
            if isinstance(panel.content, ft.Column):
                panel.content.controls[0].value = heading
                panel.content.controls[1] = display

    def _portrait_wl_width():
        return int(round(game.gridstates.true_page_width * 0.98, 0))

    def _landscape_wl_width():
        page_width = page.width or game.gridstates.true_page_width
        return int(round(page_width - game.gridstates.true_page_width * 0.98, 0))

    def set_word_list_content(make_controls, **column_kwargs):
        """Set content for both word lists using a factory that creates controls.

        make_controls(is_landscape) is called twice to produce independent
        control trees (Flet controls can only have one parent).
        """
        word_list.visible = not ((page.width or 0) > (page.height or 1))
        duplicate_word_list.visible = True
        layout_play_panels()
        word_list.content = ft.Column(
            controls=[ft.Text("This board", size=14, font_family="headersfont"), *make_controls(False)],
            scroll=ft.ScrollMode.AUTO,
            width=_portrait_wl_width(),
            expand=True,
            **column_kwargs,
        )
        duplicate_word_list.content = ft.Column(
            controls=[ft.Text("This board", size=14, font_family="headersfont"), *make_controls(True)],
            scroll=ft.ScrollMode.AUTO,
            width=_landscape_wl_width(),
            expand=True,
            **column_kwargs,
        )

    # Main content layout container
    main_content = ft.Container(
        content=ft.Column(
            [
                # Header row with sidebar toggle, logo/stars, and help button
                ft.Row(
                    [
                        ft.Container(
                            content=toggle_button,
                            alignment=ft.Alignment.TOP_LEFT,
                            padding=ft.Padding.only(right=-0),
                        ),
                        ft.Container(
                            content=logostack,
                            alignment=ft.Alignment.CENTER,
                            expand=True,
                        ),
                        helpcontainer
                    ],
                    alignment=ft.MainAxisAlignment.CENTER,
                ),
                score_stack,  # Score display
                # Game controls section
                ft.Container(
                    content=controls_layout,
                    alignment=ft.Alignment.CENTER
                ),
                grid_container,  # Game grid
                input_row,  # Word input
                found_words_container,  # Found words list
                word_list,  # Word list display
            ],
            alignment=ft.MainAxisAlignment.START,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
        ),
        expand=True,
    )

    portrait_controls = list(main_content.content.controls)
    landscape_controls = list(right_stuff.content.controls)

    celebration = BoardCelebration(page)
    def show_feedback_points(value):
        score_hud_state["feedback_points"] = value
        refresh_score_hud()

    def reconcile_feedback_points():
        score_hud_state.pop("feedback_points", None)
        refresh_score_hud()

    def publish_feedback(*, board=False, score=False):
        # Full-page traversal is too expensive for individual sprite waypoints.
        targets = [feedback.layer]
        if board:
            targets.append(grid_view)
        if score:
            targets.append(score_stack)
        page.update(*targets)

    feedback = WordFeedback(
        page, publish=publish_feedback,
        enabled=lambda: game.state and game.settings.playstyle == 0 and game.settings.do_animations
                        and not sidebar.visible and not scores_pagelet.visible,
        render=lambda highlighted, usage, instant, duration: update_grid(
            grid_view, game.gridstates.grid, game.gridstates.dice_grid,
            highlighted_positions=highlighted,
            selected_positions=game.gridstates.selected_positions,
            usage_override=usage, instant=instant, transition_ms=duration, feedback_frame=True,
            defer_update=True),
        show_points=show_feedback_points, reconcile=reconcile_feedback_points,
        tile_width=lambda: int(round(game.gridstates.letter_tile_dims[0] / 16)
                               * game.gridstates.letter_tile_dims[1]),
        padding_top=lambda: 24 if game.settings.playstyle == 0 else 0)
    grid_view.data = {"feedback": feedback}
    for name, control in (("header", portrait_controls[0]), ("score", score_stack),
                          ("controls", portrait_controls[2]), ("grid_container", grid_container),
                          ("grid", grid_view)):
        control.on_size_change = feedback.measure(name)
    page.on_disconnect = lambda e: (feedback.cancel(refresh=False), celebration.cancel(refresh=False))

    # Add main UI components to page
    page.add(
        ft.SafeArea(
            ft.Stack(
                [
                    ft.Container(
                        content=scores_pagelet,
                        expand=True,
                        height=game.gridstates.true_page_height,
                        width=game.gridstates.true_page_width,
                    ),
                    main_content,  # Main game interface
                    sidebar,  # Collapsible sidebar
                    right_stuff,
                    ft.Row(
                        controls=[
                            reward_stack,  # Reward animations
                        ],
                        alignment=ft.MainAxisAlignment.START,
                    ),
                    feedback.layer,
                    celebration.layer,
                ],
                expand=True,
            ),
            expand=True,
        )
    )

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

    def create_letter_tile(letter, dice_num=None, highlighted=False, selected=False, alternative=False, i=None, j=None, path=None, highlighted_start=None, pinkbubbles=False, valid_next=None, bigarrows=False, opacity_level: float = 1.0, is_cursor=False, cursor_valid=False, usage_override=None, instant=False, transition_ms=120):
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
        times_used = (usage_override if usage_override is not None else game.words.letter_usage).get((i, j), 0)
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
            size=int(round(tile_dim_ph / 30, 0)) * (1 + 0.40 * times_used / (times_used + 6)),
            color=ft.Colors.ON_INVERSE_SURFACE if is_dead and game.settings.dead_reveal else (
                ft.Colors.WHITE if page.theme_mode == ft.ThemeMode.DARK else ft.Colors.BLACK),
            weight=ft.FontWeight.BOLD,
            font_family="dicefont",
            no_wrap=True,
        )

        # Create the dice number text
        dice_text = ft.Text(
            str(dice_num) if dice_num is not None else "",
            size=int(round(tile_dim_ph / 80, 0)),
            color=ft.Colors.ON_INVERSE_SURFACE if is_dead and game.settings.dead_reveal else ft.Colors.ON_SURFACE_VARIANT,
            opacity=0.75,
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
                    color=ft.Colors.with_opacity(0.7, ft.Colors.WHITE),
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
        content_stack_controls: list[ft.Control] = [

            ft.Container(
                content=letter_text,
                alignment=ft.Alignment.CENTER,
                width=int(round(tile_dim_ph / 16, 0) * tile_dim_const),
                height=int(round(tile_dim_ph / 16, 0) * tile_dim_const),
            ),

            ft.Container(
                content=dicenumbubble if game.settings.show_dice_nums else None,
                padding=ft.Padding.only(left=3, bottom=2),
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
                    scale=0.5) if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) and not bigarrows else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.ELASTIC_IN) if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) else None,
            )
            # Store the container with a unique ID based on grid position
            container_id = tile_animations.get_arrow_container_id(i, j)
            tile_animations.arrow_containers[container_id] = arrow_container
            content_stack_controls.append(arrow_container)

        if first_letter_marker:  # Only add the first-letter marker if it exists
            tile_animations.first_letter_container = ft.Container(
                content=first_letter_marker,
                alignment=ft.Alignment.TOP_LEFT,  # Position the marker in the top-left corner
                padding=ft.Padding.only(left=2, top=2),
                scale=ft.Scale(
                    scale=0.5) if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) and not bigarrows and highlighted_start is None else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.BOUNCE_OUT)if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) else None,
            )
            content_stack_controls.append(
                tile_animations.first_letter_container)

        if end_marker:  # Only add the end marker if it exists
            tile_animations.end_marker_container = ft.Container(
                content=end_marker,
                # Position the marker in the top-right corner
                alignment=ft.Alignment.BOTTOM_RIGHT,
                padding=ft.Padding.only(right=2, top=2),
                scale=ft.Scale(
                    scale=0.5) if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) and not bigarrows else ft.Scale(scale=1),
                animate_scale=ft.Animation(
                    900, ft.AnimationCurve.BOUNCE_OUT) if (game.settings.do_animations and game.settings.playstyle == 0 and not instant) else None,
            )
            content_stack_controls.append(tile_animations.end_marker_container)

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
            presentation = (grid_view.data or {}).get("feedback")
            interrupted_feedback = bool(presentation and presentation.active)
            notifier(wipe=True)
            if game.state:  # Only process clicks if game is active
                if i is None or j is None:
                    return
                grid = game.gridstates.grid
                if grid is None:
                    return
                # Reset previous selections when starting a new word
                if game.words.wordcomplete:  # Only reset if this is the first tile clicked
                    game.gridstates.selected_positions = []  # Clear selected positions
                    game.words.current_word = ""  # Clear current word
                    game.gridstates.altpos = []  # Clear alternative paths
                    # Reset grid display
                    update_grid(grid_view, grid,
                                game.gridstates.dice_grid, instant=interrupted_feedback)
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

                    # Update alternative paths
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
                                valid_next=valid_next, instant=interrupted_feedback)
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
            border_radius=ft.BorderRadius.only(
                top_left=border_radius_val[0],
                top_right=border_radius_val[1],
                bottom_right=border_radius_val[2],
                bottom_left=border_radius_val[3]),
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
            # Zero disables new tweens. update_grid also replaces a previously
            # animated native tile to abandon an already-running interpolation.
            animate=ft.Animation(transition_ms, ft.AnimationCurve.EASE_OUT)
                    if (game.settings.do_animations and game.settings.playstyle == 0 and not instant)
                    else ft.Animation(0),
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

    def update_grid(grid_view, game_grid, dice_grid=None, highlighted_positions=None, selected_positions=None, path=None, highlighted_start=None, pinkbubbles=False, valid_next=None, bigarrows=False, opacity_level: float = 1.0, cursor_position=None, usage_override=None, instant=False, transition_ms=120, feedback_frame=False, defer_update=False):
        """Retain tile/row identity and rebuild only changed tile contents."""
        # Marker references describe this draw only, not content replaced by it.
        tile_animations.arrow_containers.clear()
        tile_animations.first_letter_container = None
        tile_animations.end_marker_container = None
        if not game_grid:
            return
        cache = grid_view.data if isinstance(grid_view.data, dict) else {}
        feedback = cache.get("feedback")
        if feedback and feedback.active and not feedback_frame:
            feedback.cancel(refresh=False)
            instant = True
        alternative_positions = {pos for alt in game.gridstates.altpos for pos in alt}
        selected_set = set(selected_positions or [])
        highlighted_set = set(highlighted_positions or [])
        next_directions = dict(valid_next or [])
        cursor_valid_set = set()
        if cursor_position is not None:
            if not selected_positions:
                cursor_valid_set = {(r, c) for r in range(4) for c in range(4)}
            else:
                last = selected_positions[-1]
                cursor_valid_set = {pos for pos, _ in get_adjacent_positions(*last)
                                    if pos not in selected_set}
        settings = game.settings
        shared_style = (page.theme_mode, tuple(game.gridstates.letter_tile_dims),
                        settings.dead_reveal, settings.searchlight_divisor,
                        settings.show_dice_nums, settings.show_score_bubbles,
                        settings.show_alt_paths, settings.do_animations, settings.playstyle, instant, transition_ms)
        cache = grid_view.data if isinstance(grid_view.data, dict) else {}
        previous = cache.get("tiles", {})
        current = {}
        rows = []
        for i, row in enumerate(game_grid):
            controls = []
            for j, letter in enumerate(row):
                pos = (i, j)
                dice_num = dice_grid[i][j] if dice_grid else None
                signature = (shared_style, letter, dice_num, pos in highlighted_set,
                             pos in selected_set, pos in alternative_positions,
                             tuple(path or []), pos == highlighted_start, pinkbubbles,
                             next_directions.get(pos), bigarrows, opacity_level,
                             cursor_position == pos, pos in cursor_valid_set,
                             pos in game.words.dead_positions,
                             (usage_override if usage_override is not None else game.words.letter_usage).get(pos, 0),
                             game.words.position_counts.get(pos, 0))
                old_signature, tile = previous.get(pos, (None, None))
                # Animated path controls register fresh marker references on each frame.
                if signature != old_signature or path or highlighted_start is not None:
                    new_tile = create_letter_tile(
                        letter, dice_num, highlighted=pos in highlighted_set,
                        selected=pos in selected_set, alternative=pos in alternative_positions,
                        i=i, j=j, path=path, highlighted_start=highlighted_start,
                        pinkbubbles=pinkbubbles, valid_next=valid_next, bigarrows=bigarrows,
                        opacity_level=opacity_level, is_cursor=cursor_position == pos,
                        cursor_valid=pos in cursor_valid_set, usage_override=usage_override,
                        instant=instant, transition_ms=transition_ms)
                    stop_native_tween = (tile is not None
                                         and new_tile.animate.duration == 0
                                         and getattr(tile.animate, "duration", 0) > 0)
                    if tile is None or stop_native_tween:
                        # A running implicit tween can keep its old interpolation
                        # when only duration changes and its colour target is the
                        # same. A fresh native control starts at the final fill.
                        tile = new_tile
                    else:
                        # Keep normal native identity so intended transitions run.
                        for attr in ("content", "gradient", "bgcolor", "opacity", "border_radius",
                                     "width", "height", "border", "animate", "on_click"):
                            setattr(tile, attr, getattr(new_tile, attr))
                current[pos] = (signature, tile)
                controls.append(tile)
            if i < len(grid_view.controls) and isinstance(grid_view.controls[i], ft.Row):
                row_control = grid_view.controls[i]
                if len(row_control.controls) != len(controls) or any(a is not b for a, b in zip(row_control.controls, controls)):
                    row_control.controls = controls
            else:
                row_control = ft.Row(controls=controls, spacing=5, alignment=ft.MainAxisAlignment.CENTER)
            rows.append(row_control)
        if len(grid_view.controls) != len(rows) or any(a is not b for a, b in zip(grid_view.controls, rows)):
            grid_view.controls = rows
        cache["tiles"] = current
        grid_view.data = cache
        if not defer_update:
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

    def on_controller_key(e: ft.KeyboardEvent):
        """
        Handle keyboard / gamepad input for cursor-based grid navigation.

        Suggested Xbox / generic controller mapping (Windows/Linux)
        ──────────────────────────────────────────────────────────────────────
        D-pad / Arrow keys   Move cursor  (first press activates controller mode)
        A  / F6              Select tile at cursor
        B  / Escape          Backtrack one tile  (or close dialog / deactivate cursor)
        X  / F7              Clear entire selection
        Y  / F8              Submit current word
        RB / F2              Hint  (Classic mode, ≥77% completion)
        LB / F3              Open / close Settings
        Start / F4           New Game  (idle)  |  End Game  (active)
        Back  / F5           Open / close Play Style dialog
        ──────────────────────────────────────────────────────────────────────
        F6/F7/F8 are used (not Enter/Delete/Space) to avoid conflicts with
        the word input text field.
        Use Steam Input (added as non-Steam game) to map controller buttons.
        """
        key = e.key

        # Helper: is any dialog overlay currently open?
        def _dialog_open():
            return (
                getattr(settings_dialog, "open", False) or
                getattr(playstyle_dialog, "open", False)
            )

        # ── Global: Escape closes any open dialog ────────────────────────────
        if key in ("Escape", "Game Button B"):
            if getattr(settings_dialog, "open", False):
                close_settings_dialog()
                return
            if getattr(playstyle_dialog, "open", False):
                close_playstyle_dialog()
                return
            # Fall through to in-game backtrack logic below

        # ── Global shortcuts (work regardless of controller-mode active flag) ─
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
        refresh_score_hud(update_bars=do_proc)
        refresh_thermometer()
        if do_proc:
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

    async def smooth_progress(progress_bar, start_val: float, end_val: float):
        """Bound feedback to 120ms; animation-off and timed modes update immediately."""
        steps = 4 if (game.settings.do_animations and game.settings.playstyle == 0
                      and start_val != end_val) else 1
        for index in range(1, steps + 1):
            progress_bar.value = (end_val if index == steps else
                                  start_val + (end_val - start_val) * index / steps)
            progress_bar.update()
            if index < steps:
                await asyncio.sleep(0.04)

    async def check_word(e, passedword=None, _feedback_jobs=None):
        """
        Check if the entered word is valid and update the game state accordingly.

        Args:
            e (ft.ControlEvent): The event object from the submit button or enter key.

        This function verifies the word against the game's word list, updates the score, and provides feedback to the user.
        """
        feedback_jobs = [] if _feedback_jobs is None else _feedback_jobs
        big_word_progress_updater()
        if game.settings.playstyle == 0:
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
                        page.overlay.clear()
                        page.update()
                        game.words.wordcomplete = True
                        on_input_change(e)
                        undo_selection(None)
                        game.gridstates.selected_positions = []
                        return
                    word_input.value = ""  # Clear the input field
                    if focus_switch.value:
                        page.run_task(word_input.focus)  # Auto-focus the input field if enabled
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
                        before_usage = dict(game.words.letter_usage)
                        before_points = game.scores.total_score
                        # Pin presentation before any committed-total HUD refresh.
                        # Automatic plurals share the first word's pending baseline.
                        if not feedback_jobs:
                            feedback.prepare(before_points)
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

                        perc = score_hud_values()["fraction"]
                        lastperc = score_visualiser.value or 0

                        big_found = big_word_progress_updater()
                        max_length = max(len(word)
                                         for word, _ in game.words.all_words)
                        if len(word) == max_length:
                            message_display.color = ft.Colors.LIME_ACCENT_700
                            bigalert = f"You Found the Biggest Word! ({big_found} of {
                                game.words.large_word_count})"
                        elif len(word) > game.words.big_word_threshold:
                            message_display.color = ft.Colors.CYAN_ACCENT_100
                            bigalert = f"You Found a Big Word!({big_found} of {
                                game.words.large_word_count})"
                        else:
                            message_display.color = ft.Colors.GREEN
                            bigalert = ""
                        word_or_words = "words" if num_found != 1 else "word"
                        refresh_score_hud(update_bars=False)
                        # CHECK IF ALL WORDS ARE FOUND AND END THE GAME IF SO
                        if num_found == num_to_find:
                            # Completion uses its own fanfare, not ordinary word feedback.
                            feedback.cancel(refresh=False)
                            message_display.value = f"Found word: {word.replace(
                                '*', 'qu')} (+{score_add} points). Game Over! You found all {num_to_find} words! {bigalert}"
                            champion = True
                            await sync_scores(force=True)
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
                        if num_found % 15 == 0 and not champion:
                            # Capture the checkpoint now; the worker may run after another word.
                            page.run_task(sync_scores, True)
                        validword = True
                        if game.settings.playstyle == 2:
                            add_time_to_rush_timer(len(word))
                        feedback_jobs.append(AcceptedWord(
                            found_word, tuple(path), before_usage, before_points, score_add))
                        # Timed/animation-off play never leaves accepted-word traces behind.
                        update_grid(grid_view, game.gridstates.grid,
                                    game.gridstates.dice_grid, instant=True)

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
                            message_display.value = "Word not in list!"
                            message_display.color = ft.Colors.RED
                            undo_selection(None)
                            game.gridstates.selected_positions = []
                else:
                    # If no word was found or matched
                    message_display.value = "Word not in list!"
                    message_display.color = ft.Colors.RED
                    undo_selection(None)
                    game.gridstates.selected_positions = []
                update_grid(grid_view, game.gridstates.grid,
                            game.gridstates.dice_grid)

            word_input.value = ""  # Input is released before presentation starts.
            game.words.current_word = ""
            game.gridstates.selected_positions = []
            game.gridstates.altpos = []
            if focus_switch.value:
                page.run_task(word_input.focus)  # Auto-focus the input field if enabled

            # Display a snackbar with the feedback message
            show_snack(page, message_display.value, bgcolor=message_display.color)
            message_display.value = ""
            game.words.wordcomplete = True
            refresh_score_hud()  # Reconcile a metric changed during asynchronous submission.

            if champion:
                # END OF GAME CONGRATULATIONS REWARD
                page.update()
                completed = await celebration.play(
                    len(game.words.all_words), game.scores.total_score,
                    animations=game.settings.do_animations and game.settings.playstyle == 0)
                if not completed:
                    return
                downdate_reward()
                await show_all_words(None)

            if game.settings.plurals and validword and game.settings.playstyle == 0:
                for found_word, path in game.words.all_words:
                    if word1+"s" == found_word:
                        if any(word1+"s" == found_word for found_word, _ in game.words.found_words):
                            # An already-found plural must not skip this accepted word's feedback.
                            break
                        await check_word(None, passedword=word1+"s", _feedback_jobs=feedback_jobs)
            # This is submission-owned cleanup, not new player input.
            on_input_change(e, preserve_feedback=bool(feedback_jobs) and not champion)
            game.gridstates.selected_positions = []
            if passedword is None and feedback_jobs and not champion:
                feedback.start(feedback_jobs)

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
            refresh_score_hud()
            if game.state:
                word_list.visible = False
                duplicate_word_list.visible = False
                layout_play_panels()
            page.update()
        elif game.settings.playstyle == 1:  # Blitz Mode
            # Add a countdown timer
            blitz_timer = Countdown(
                BLITZTIMER, on_complete=lambda: end_blitz_game())
            blitz_timer2 = Countdown(
                BLITZTIMER, on_complete=lambda: end_blitz_game())

            def _make_timer_controls(is_landscape, timer=blitz_timer, timer2=blitz_timer2):
                t = timer2 if is_landscape else timer
                return [ft.Row([ft.Text("Blitz \n Mode", size=22,
                        color=ft.Colors.BLUE_800, weight=ft.FontWeight.W_600,
                        font_family="timerfont"), t], wrap=True)]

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
                    ft.Text(
                        "Rush \n Mode",
                        size=22,
                        color=ft.Colors.BLUE_800,
                        weight=ft.FontWeight.W_600,
                        font_family="timerfont",
                    )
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
        word_input.disabled = True  # Disable word entry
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
        word_input.disabled = True  # Disable word entry
        submit_btn.disabled = True  # Disable the submit button
        update_settings_icon()

        show_snack(page, "Time's up! The game has ended.", bgcolor=ft.Colors.CYAN_ACCENT_100)

        # Schedule the `show_all_words` coroutine
        undo_selection(None)
        asyncio.create_task(show_all_words(None))

    def update_scores_pagelet_theme():
        """Update theme colors for all containers in scores pagelet"""
        bg_color, _ = get_theme_bgcolor()
        score_tab_views = scores_tabs.data

        # Update all containers in scores tab views
        for tab_content in score_tab_views.controls:
            if hasattr(tab_content, 'content') and hasattr(tab_content.content, 'controls'):
                if isinstance(tab_content.content, ft.Column):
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
        # Flutter animates indeterminate progress without a Python polling loop.
        score_visualiser.value = None
        score_under.value = None
        page.update()

    async def wordlistcheck():
        # During game initialization or at appropriate points:
        updated, message = await asyncio.to_thread(check_wordlist_update, game)
        if updated:
            # Never replace the dictionary while the current grid is being solved.
            show_snack(page, "Word list updated — ready for your next game")

    async def new_game(e):
        """
        Initialize and start a new game.

        Args:
            e: Button click event object
        """
        feedback.cancel()
        if new_game_btn.disabled:
            return
        if celebration.cancel():
            downdate_reward()
        new_game_btn.disabled = True
        show_all_btn.disabled = True
        word_input.disabled = True
        submit_btn.disabled = True
        page.update()
        wordlist_file = os.path.join(get_persistent_storage_path(), "wordlist.txt")
        if os.path.isfile(wordlist_file):
            words = await asyncio.to_thread(game.load_wordlist, wordlist_file)
            if words and words != game.full_dict:
                trie = await asyncio.to_thread(game._build_trie, words)
                game.full_dict, game._trie = words, trie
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

        # Keep both actions disabled throughout preparation.
        new_game_btn.disabled = True
        show_all_btn.disabled = True

        # Reset progress bar
        progress_container.height = 0

        # Update container dimensions
        on_resize(None)

        # Reset game state
        game.state = False
        # Start the progress indicator task
        prog_task = asyncio.create_task(prog())

        # Do not accept words until initialization and filtering are complete.
        word_input.disabled = True
        submit_btn.disabled = True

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
        await init_task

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
        score_hud_state.update(thermometer=0)
        refresh_score_hud(update_bars=False)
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
                create_dictionary(game.words.all_words, game.dic))

        # Perform final UI updates
        big_word_progress_updater(do_proc=True)  # Update progress indicators
        update_settings_icon()  # Update settings button state
        handle_newgame_buttons()  # Update game control buttons
        game.state = True  # Set game as active
        word_input.disabled = False
        submit_btn.disabled = False
        await prog_task  # Wait for progress animation to complete
        game_mode_changed(None)  # Update game mode display
        game.scores.temphighscore = game.scores.highscoreval  # Store current high score
        toggle_expand(None)  # Reset expanded/collapsed state of controls
        page.update()  # Refresh all UI elements

    # Update the game mode display if necessary
    new_game_btn.on_click = new_game

    async def show_all_words(e):
        feedback.cancel()
        if celebration.cancel():
            downdate_reward()
        show_all_btn.disabled = True
        on_resize(None)
        await sync_scores(force=True)
        """
        Display all possible words in the grid when the game ends.

        Args:
            e (ft.ControlEvent): The event object from the end game button.

        This function disables input, calculates the maximum score, and shows all words found in the grid.
        """
        if game.state != False:  # Proceed only if the game is active
            game.state = False  # Set game state to ended
            word_input.disabled = True  # Disable word entry
            submit_btn.disabled = True  # Disable the submit button
            update_settings_icon()
            found_words_container.height = (
                10  # Reduce container height to hide found words
            )
            if (
                game.settings.playstyle == 0
                and game.settings.test_grid == False
                and game.dictionary_task is not None
            ):
                if game.dictionary_task is None:
                    return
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
        feedback.cancel()
        sidebar.visible = not sidebar.visible  # Toggle visibility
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
                    height=48, width=48,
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
                                        helpcontainer,
                                    ),
                                    height=48, width=48,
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
        if game.settings.playstyle == 0:
            target_control = control if control is not None else e.control
            if game.settings.hinting:
                game.settings.hintinglevel = game.settings.hintinglevel + \
                    1 if game.settings.hintinglevel < 4 else 0
                # Rotate in 30-degree steps from 0 to 360
                # Go slightly past 360 for smoother finish
                for angle in range(0, 390, 30):
                    target_control.rotate = ft.Rotate(angle=angle)
                    target_control.update()
                    await asyncio.sleep(0.05)  # Brief pause between rotations

                # Reset rotation to 0
                target_control.rotate = ft.Rotate(angle=0)
                target_control.update()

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
                                height=48,
                                bgcolor=ft.Colors.SECONDARY_CONTAINER,
                                on_click=lambda _: page.pop_dialog()
                            ),
                            ft.Button(
                                "More Detail",
                                height=48,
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
                        "• Blue progress shows words found; pink progress shows points scored, each against its own maximum\n"
                        "• Tap the BIG WORDS thermometer for threshold, longest length, longest-word count, then title\n"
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
            ft.TextButton("Close", on_click=lambda e: close_detailed_help() , height=48,),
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

    page.on_resize = on_resize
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
                    create_dictionary(game.words.all_words, game.dic))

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
        page.run_task(nudge_window_layout, page)

if __name__ == "__main__":
    ft.run(main, assets_dir=str(Path(__file__).with_name("assets")))
