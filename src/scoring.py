"""
Wordiculum scoring module.

Medal grouping, title calculation, and point logic.
Pure functions with no UI dependencies.
"""
import random

from config import (
    GOLD_MEDAL, PURPLE_MEDAL, PINK_MEDAL, MEDAL_POINTS,
    RANK_TITLES, PRESTIGE_TITLES, PEERAGE_TITLES, ROLE_TITLES, NAMELIST,
)


def group_medals(medals):
    """Group a list of medal scores into gold, purple, and pink categories.

    Args:
        medals: list of integer scores

    Returns:
        dict with 'gold', 'purple', 'pink' keys mapping to filtered score lists
    """
    return {
        'gold': [s for s in medals if s >= GOLD_MEDAL[0]],
        'purple': [s for s in medals if PURPLE_MEDAL[0] <= s <= PURPLE_MEDAL[1]],
        'pink': [s for s in medals if PINK_MEDAL[0] <= s <= PINK_MEDAL[1]],
    }


def filter_valid_medals(medals):
    """Filter medals to only include those within valid score ranges."""
    return [m for m in medals if PINK_MEDAL[0] <= m <= GOLD_MEDAL[1]]


def is_between(value, range_tuple):
    """Check if a value falls within a (min, max) range tuple, inclusive."""
    return range_tuple[0] <= value <= range_tuple[1]


def calculate_titles(medals, nickname=None):
    """Calculate all titles based on medal collection.

    Args:
        medals: list of scores that earned medals
        nickname: player nickname (falls back to random name)

    Returns:
        dict: Complete title information
    """
    grouped = group_medals(medals)

    # Calculate total points
    total_points = (len(grouped['gold']) * MEDAL_POINTS['gold'] +
                    len(grouped['purple']) * MEDAL_POINTS['purple'] +
                    len(grouped['pink']) * MEDAL_POINTS['pink'])

    # Determine rank title
    rank_title = None
    for points, title in sorted(RANK_TITLES.items()):
        if total_points >= points:
            rank_title = title

    # Determine prestige title
    prestige_title = None
    for count, title in sorted(PRESTIGE_TITLES['gold'].items()):
        if len(grouped['gold']) >= count:
            prestige_title = title

    # Determine peerage
    peerage = None
    highest_score = max(medals) if medals else 0
    for score, title in sorted(PEERAGE_TITLES.items()):
        if highest_score >= score:
            peerage = title

    # Determine role title
    role_title = None
    for (req_rank, req_prestige), title in ROLE_TITLES.items():
        if rank_title == req_rank and prestige_title == req_prestige:
            role_title = title

    # Determine name
    random.shuffle(NAMELIST)
    try:
        name = nickname if nickname else NAMELIST[0]
    except (KeyError, TypeError, IndexError):
        name = NAMELIST[0]

    addthe = 'The ' if prestige_title else ''

    return {
        'full_title': f"{addthe}{prestige_title or ''} {peerage or ''} {name}, {rank_title or 'Novice'} {role_title or 'Word Whisperer'}".strip(),
        'rank': rank_title or 'Novice',
        'prestige': prestige_title,
        'peerage': peerage,
        'role': role_title or 'Word Whisperer',
        'total_points': total_points,
        'medal_counts': {
            'gold': len(grouped['gold']),
            'purple': len(grouped['purple']),
            'pink': len(grouped['pink'])
        }
    }


def format_title_info(medals, nickname=None):
    """Format title information as a display string.

    Args:
        medals: list of scores that earned medals
        nickname: player nickname

    Returns:
        str: Formatted title information
    """
    titles = calculate_titles(medals, nickname)

    return f"""
    Full Title: {titles['full_title']}

    Achievements:
    • Total Rank Points: {titles['total_points']}
    • Medals: Gold ({titles['medal_counts']['gold']}), Purple ({titles['medal_counts']['purple']}), Pink ({titles['medal_counts']['pink']})
    • Highest Rank: {titles['rank']}
    • Prestige: {titles['prestige'] or 'None'}
    • Peerage: {titles['peerage'] or 'None'}
    • Role: {titles['role'] or 'None'}
    """


def medal_colour(score):
    """Determine medal colour based on score.

    Args:
        score: integer score value

    Returns:
        str: 'gold', 'purple', or 'pink'
    """
    if is_between(score, GOLD_MEDAL):
        return 'gold'
    elif is_between(score, PURPLE_MEDAL):
        return 'purple'
    elif is_between(score, PINK_MEDAL):
        return 'pink'
    return 'blank'
