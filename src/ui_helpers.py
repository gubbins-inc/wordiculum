"""
Pure UI helper functions extracted from main.py.
None of these reference closure variables — all dependencies are passed as parameters.
"""
import flet as ft

from config import VOWELS


def create_container(content, height=None, width=None, border=None, border_radius=None,
                     expand=False, padding=None, margin=None):
    """Create a container with consistent styling"""
    return ft.Container(
        content=content,
        height=height,
        width=width,
        border=border,
        border_radius=border_radius,
        expand=expand,
        padding=padding,
        margin=margin,
    )


def create_switch_with_label(label_text, height=20, width=30, size=11):
    """Create a switch with a label below it"""
    switch = ft.Switch(height=height, width=width)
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


def create_icon_button(icon, tooltip, on_click, icon_color=ft.Colors.BLUE_GREY_400, rotate=None):
    """Create an icon button with consistent styling"""
    return ft.IconButton(
        icon=icon,
        icon_color=icon_color,
        tooltip=tooltip,
        rotate=rotate,
        on_click=on_click,
        style=ft.ButtonStyle(overlay_color=ft.Colors.TRANSPARENT),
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


def get_adjacent_positions(x, y, grid_size=4, grid_height=None):
    """
    Returns list of valid adjacent positions with their compass directions

    Args:
        x (int): x coordinate (row)
        y (int): y coordinate (column)
        grid_size (int): number of columns (default 4)
        grid_height (int): number of rows; if None, uses grid_size (square grid)

    Returns:
        list: List of tuples containing (coordinates, direction)
    """
    _rows = grid_height if grid_height is not None else grid_size
    directions = [
        (-1, -1, "SE"), (-1, 0, "S"), (-1, 1, "SW"),
        (0, -1, "E"),               (0, 1, "W"),
        (1, -1, "NE"),  (1, 0, "N"),  (1, 1, "NW")
    ]

    adjacent_positions = []

    for dx, dy, compass in directions:
        new_x = x + dx
        new_y = y + dy
        if 0 <= new_x < _rows and 0 <= new_y < grid_size:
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
