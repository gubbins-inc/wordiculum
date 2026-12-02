"""
UI helpers and bounded completion presentation extracted from main.py.
None of these reference closure variables — all dependencies are passed as parameters.
"""
import flet as ft
import asyncio
import math

from config import VOWELS


def create_container(content, height=None, width=None, border=None, border_radius=None,
                     expand=False, padding=None, margin=None, accent=ft.Colors.BLUE_300):
    """Create a container with consistent styling"""
    return ft.Container(
        content=content,
        bgcolor=ft.Colors.with_opacity(0.06, accent),
        height=height,
        width=width,
        border=border,
        border_radius=border_radius,
        expand=expand,
        padding=padding,
        margin=margin,
    )


def landscape_board_layout(width, height, vertical_padding=0):
    """Fit the board/input in the existing landscape split, retaining usable tiles."""
    usable_width = max(1, width - 26)
    left_width = min(height, max(280, (usable_width - 10) * 0.48))
    available_height = max(1, height - vertical_padding - 26)
    tile_base = max(38, min(72, int((left_width - 65) / 5.2),
                            int((available_height - 81) / 5.2)))
    return {"left_width": left_width, "right_width": max(1, usable_width - left_width - 10),
            "available_height": available_height, "tile_base": tile_base}


def create_switch_with_label(label_text, height=48, width=56, size=12):
    """Create a labelled, touch-sized settings switch."""
    switch = ft.Switch(height=height, width=width, tooltip=label_text)
    label = ft.Text(
        label_text,
        size=size,
        text_align=ft.TextAlign.CENTER,
        weight=ft.FontWeight.W_500,
    )
    return switch, label, ft.Column(
        controls=[switch, label],
        horizontal_alignment=ft.CrossAxisAlignment.CENTER,
        spacing=5,
    )


def create_icon_button(icon, tooltip, on_click, icon_color=ft.Colors.ON_SURFACE_VARIANT, rotate=None):
    """Create an icon button with consistent styling"""
    return ft.IconButton(
        icon=icon,
        width=48,
        height=48,
        icon_color=icon_color,
        tooltip=tooltip,
        rotate=rotate,
        on_click=on_click
    )


def adjust_theme_shade(color: str, is_dark_theme: bool) -> str:
    """
    Adjusts color shade based on theme.
    Dark theme: 15% lighter
    Light theme: 15% darker

    Args:
        color: Hex color string (#RRGGBB)
        is_dark_theme: Boolean indicating if dark theme

    Returns:
        Adjusted hex color string
    """
    color = color.lstrip("#")
    r = int(color[:2], 16)
    g = int(color[2:4], 16)
    b = int(color[4:], 16)

    factor = 1.15 if is_dark_theme else 0.85

    r = min(255, int(r * factor))
    g = min(255, int(g * factor))
    b = min(255, int(b * factor))

    return f"#{r:02x}{g:02x}{b:02x}"


def get_adjacent_positions(x, y, grid_size=4):
    """
    Returns list of valid adjacent positions with their compass directions

    Args:
        x (int): x coordinate
        y (int): y coordinate
        grid_size (int): size of the grid (default 4 for 4x4 grid)

    Returns:
        list: List of tuples containing (coordinates, direction)
    """
    directions = [
        (-1, -1, "SE"), (-1, 0, "S"), (-1, 1, "SW"),
        (0, -1, "E"),               (0, 1, "W"),
        (1, -1, "NE"),  (1, 0, "N"),  (1, 1, "NW")
    ]

    adjacent_positions = []

    for dx, dy, compass in directions:
        new_x = x + dx
        new_y = y + dy
        if 0 <= new_x < grid_size and 0 <= new_y < grid_size:
            adjacent_positions.append(((new_x, new_y), compass))

    return adjacent_positions


def word_to_circles(word: str) -> str:
    """Convert a word to circle notation where vowels are ○ and consonants are ●"""
    return ''.join('○' if char.lower() in VOWELS else '●' for char in word)


def case_insensitive_replace(text, old, new):
    """Replace text case-insensitively, handling singular/plural forms."""
    result = ''
    i = 0
    forms_to_check = [old]
    if not old.endswith('s'):
        forms_to_check.append(old + 's')
    if old.endswith('s'):
        forms_to_check.append(old[:-1])

    while i < len(text):
        found_match = False
        for form in forms_to_check:
            if i + len(form) <= len(text) and text[i:i+len(form)].lower() == form.lower():
                result += new
                i += len(form)
                found_match = True
                break
        if not found_match:
            result += text[i]
            i += 1
    return result


def close_snack(snackbar, page):
    """Properly close and clean up snackbar"""
    if snackbar in page.overlay:
        page.overlay.remove(snackbar)
        cleanup_snack = ft.SnackBar(
            content=ft.Text(""),
            duration=1,
            bgcolor=ft.Colors.TRANSPARENT,
            show_close_icon=True
        )
        page.overlay.append(cleanup_snack)
        cleanup_snack.open = True
        page.update()


def filter_found_words(prefix: str, found_words: set) -> list:
    """
    Filter found words that start with the given prefix.

    Args:
        prefix (str): The current input prefix to match against
        found_words (set): Set of tuples containing (word, path)

    Returns:
        list: List of words that match the prefix
    """
    if not prefix:
        return sorted(word.replace('*', 'qu') for word, _ in found_words)

    prefix = prefix.lower()
    filtered = []

    for word, _ in found_words:
        word_display = word.replace('*', 'qu')
        if word_display.startswith(prefix.replace('qu', '*')):
            filtered.append(word_display)

    return sorted(filtered)


def create_app_theme():
    """Apply the same typography and control treatment to every app surface."""
    buttons = ft.ButtonStyle(
        padding=ft.Padding.symmetric(horizontal=16, vertical=12),
        shape=ft.RoundedRectangleBorder(radius=12),
        text_style=ft.TextStyle(size=14),
    )
    return ft.Theme(
        font_family="mainfont",
        material_tap_target_size=ft.MaterialTapTargetSize.PADDED,
        text_theme=ft.TextTheme(
            body_large=ft.TextStyle(size=16, height=1.4),
            body_medium=ft.TextStyle(size=14, height=1.4),
            body_small=ft.TextStyle(size=12, height=1.4),
            title_medium=ft.TextStyle(size=16, font_family="headersfont"),
            title_small=ft.TextStyle(size=14, font_family="headersfont"),
        ),
        button_theme=ft.ButtonTheme(style=buttons),
        text_button_theme=ft.TextButtonTheme(style=buttons),
        filled_button_theme=ft.FilledButtonTheme(style=buttons),
        input_decoration_theme=ft.InputDecorationTheme(
            filled=True, fill_color=ft.Colors.SURFACE_CONTAINER_LOW,
            content_padding=ft.Padding.symmetric(horizontal=12, vertical=12),
            label_style=ft.TextStyle(size=14), hint_style=ft.TextStyle(size=14),
        ),
        dialog_theme=ft.DialogTheme(
            shape=ft.RoundedRectangleBorder(radius=16), inset_padding=16,
            title_text_style=ft.TextStyle(size=20, font_family="headersfont"),
            content_text_style=ft.TextStyle(size=14, height=1.4),
        ),
        snackbar_theme=ft.SnackBarTheme(
            shape=ft.RoundedRectangleBorder(radius=12),
            content_text_style=ft.TextStyle(size=14),
        ),
    )


def create_stat_row(text):
    """Keep existing board facts intact while separating labels and values."""
    label, separator, value = text.partition(":")
    if not separator:
        return ft.Text(text, size=13)
    return ft.Row(
        [ft.Text(label, size=12, color=ft.Colors.ON_SURFACE_VARIANT, expand=True),
         ft.Text(value.strip(), size=14, font_family="headersfont", text_align=ft.TextAlign.RIGHT)],
        spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER,
    )


def board_hud_snapshot(all_words, found_words, total_score, metric="words", show_max=True):
    """Read-only display values using the game's existing encoded-word scoring."""
    maximum_words = len(all_words)
    maximum_points = sum(len(word) for word, _ in all_words)
    found = len(found_words)
    current, maximum = ((total_score, maximum_points) if metric == "points"
                        else (found, maximum_words))
    unit = "points" if metric == "points" else "words"
    label = (f"{current} / {maximum} {unit}" if show_max else
             f"{current} word{'s' if current != 1 else ''} found" if metric == "words" else f"{current} points")
    return {"fraction": min(1.0, max(0.0, current / maximum)) if maximum else 0.0,
            "label": label}


def thermometer_caption(all_words, big_word_threshold, step):
    """Expose existing board facts on request, without modifying their thresholds."""
    longest = max((len(word) for word, _ in all_words), default=0)
    count = sum(1 for word, _ in all_words if len(word) == longest)
    if step == 1:
        threshold = big_word_threshold + 1 if longest else 0
        return (f"BIG: {threshold}+" if longest else "NO WORDS",
                f"Big-word threshold: {threshold} letters" if longest else "No words available on this board")
    if step == 2:
        return f"LONGEST: {longest}", f"Longest-word length: {longest} letters"
    if step == 3:
        return f"COUNT: {count}", f"Number of longest words: {count}"
    return "BIG WORDS", "Big words progress"




class BoardCelebration:
    """Bounded native-control motion; never touches game state or schedules frame loops."""

    def __init__(self, page):
        self.page = page
        self._generation = 0
        self.layer = ft.Container(
            left=0, right=0, top=0, bottom=0, visible=False,
            ignore_interactions=True, bgcolor=ft.Colors.with_opacity(0.14, ft.Colors.BLACK))

    def cancel(self, refresh=True):
        self._generation += 1
        visible = self.layer.visible
        self.layer.visible = False
        self.layer.content = None
        self.layer.opacity = 1
        if refresh and visible:
            self.page.update()
        return visible

    async def play(self, word_count, score, animations=True):
        self.cancel(refresh=False)
        generation = self._generation
        padding = getattr(getattr(self.page, "media", None), "padding", None)
        width = max(1, (self.page.width or 390) - (getattr(padding, "left", 0) or 0)
                    - (getattr(padding, "right", 0) or 0))
        height = max(1, (self.page.height or 844) - (getattr(padding, "top", 0) or 0)
                     - (getattr(padding, "bottom", 0) or 0))
        colours = (ft.Colors.BLUE_300, ft.Colors.PINK_300, ft.Colors.PURPLE_300)
        card_width = min(340, max(1, width - 32))
        card = ft.Container(
            left=(width - card_width) / 2, top=max(16, height * 0.36),
            width=card_width, padding=16, border_radius=18, bgcolor=ft.Colors.INDIGO_900,
            border=ft.Border.all(2, ft.Colors.PINK_300),
            content=ft.Semantics(
                label=f"Board complete. All {word_count} words found. {score} points.",
                live_region=True, exclude_semantics=True,
                content=ft.Column([
                    ft.Icon(ft.Icons.EMOJI_EVENTS_ROUNDED, size=32, color=ft.Colors.AMBER_300),
                    ft.Text("BOARD COMPLETE", size=24, font_family="headersfont", color=ft.Colors.WHITE,
                            text_align=ft.TextAlign.CENTER, max_lines=1),
                    ft.Text(f"{word_count} words · {score} points", size=16,
                            font_family="mainfont", color=ft.Colors.WHITE,
                            text_align=ft.TextAlign.CENTER),
                ], spacing=8, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER)))
        bursts, balloons, decorations = [], [], []
        if animations:
            for index, (cx, cy) in enumerate(((0.22, 0.24), (0.78, 0.29), (0.50, 0.16))):
                burst = []
                for ray in range(12):
                    angle = math.tau * ray / 12
                    radius = min(84, width * 0.18) * (1 + index * 0.08)
                    particle = ft.Container(
                        left=width * cx - 2.5, top=height * cy - 5, width=5, height=10,
                        border_radius=3, bgcolor=ft.Colors.WHITE if ray % 4 == 0 else colours[index],
                        rotate=ft.Rotate(angle=angle + math.pi / 2), opacity=0, scale=0.2,
                        animate_position=ft.Animation(750, ft.AnimationCurve.EASE_OUT_CUBIC),
                        animate_opacity=ft.Animation(380, ft.AnimationCurve.EASE_OUT),
                        animate_scale=ft.Animation(500, ft.AnimationCurve.EASE_OUT))
                    burst.append((particle, width * cx + math.cos(angle) * radius - 2.5,
                                  height * cy + math.sin(angle) * radius - 5))
                    decorations.append(particle)
                bursts.append(burst)
            for index, fraction in enumerate((0.04, 0.20, 0.36, 0.64, 0.80, 0.96)):
                colour = colours[index % len(colours)]
                x = min(max(8, width - 52), max(8, width * fraction - 22))
                balloon = ft.Container(
                    left=x, top=height + 40 + index * 18, width=44, height=96, opacity=0,
                    rotate=ft.Rotate(angle=-0.08 if index % 2 else 0.08),
                    animate_position=ft.Animation(2700 + index * 80, ft.AnimationCurve.EASE_OUT),
                    animate_opacity=ft.Animation(200, ft.AnimationCurve.EASE_OUT),
                    animate_rotation=ft.Animation(2400, ft.AnimationCurve.EASE_OUT),
                    content=ft.Stack([
                        ft.Container(left=4, top=0, width=36, height=48, border_radius=100,
                                     bgcolor=colour, border=ft.Border.all(1, ft.Colors.with_opacity(0.65, ft.Colors.WHITE))),
                        ft.Container(left=11, top=8, width=6, height=14, border_radius=5,
                                     bgcolor=ft.Colors.with_opacity(0.65, ft.Colors.WHITE)),
                        ft.Container(left=19, top=46, width=6, height=5, border_radius=2, bgcolor=colour),
                        ft.Container(left=21, top=51, width=1, height=40,
                                     bgcolor=ft.Colors.with_opacity(0.70, ft.Colors.WHITE)),
                    ]))
                balloons.append((balloon, x, -120 - index * 20))
                decorations.append(balloon)
        children = ([ft.Semantics(exclude_semantics=True, content=ft.Stack(decorations))]
                    if animations else []) + [card]
        self.layer.content = ft.Stack(children, clip_behavior=ft.ClipBehavior.HARD_EDGE)
        self.layer.animate_opacity = ft.Animation(180, ft.AnimationCurve.EASE_OUT) if animations else None
        self.layer.opacity = 1
        self.layer.visible = True
        self.page.update()

        async def pause(seconds):
            await asyncio.sleep(seconds)
            return generation == self._generation

        try:
            if not animations:
                return await pause(1.6)
            if not await pause(0.05):
                return False
            for balloon, x, y in balloons:
                balloon.top = y
                balloon.left = min(max(8, width - 52), max(8, x + (8 if x < width / 2 else -8)))
                balloon.opacity = 0.95
                balloon.rotate = ft.Rotate(angle=0.06 if x < width / 2 else -0.06)
            for burst in bursts:
                for particle, x, y in burst:
                    particle.left, particle.top = x, y
                    particle.opacity, particle.scale = 1, 1
                self.page.update()
                if not await pause(0.3):
                    return False
            if not await pause(0.45):
                return False
            for burst in bursts:
                for particle, _, _ in burst:
                    particle.opacity = 0
            self.page.update()
            if not await pause(1.3):
                return False
            self.layer.opacity = 0
            self.page.update()
            return await pause(0.2)
        finally:
            # A cancelled old run must never clear a newer run's controls.
            if generation == self._generation:
                self.cancel()
