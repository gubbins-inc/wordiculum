"""
Wordiculum constants and configuration.

All game constants, lookup tables, string literals, and default settings
extracted from main.py to reduce file size and improve maintainability.
"""
import flet as ft
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"

LEADERBOARD_TERMS = """### Leaderboard Terms and Conditions

Before you can opt in to the leaderboard, you must agree to the following:

1. The game will create and store a **UUID (unique user ID)** in the settings file on your device and on the server.
2. You will provide a **nickname** that is not personally identifiable to you as an individual (e.g., do not use your full name, address, phone number, or any sensitive information).
3. This nickname will be stored in the settings file on your device and on the server.
4. When you opt in, your **high score**, **total score**, and **medal information** will be saved on the server and associated with your UUID and nickname.
5. Your **nickname and score** will be publicly visible on the leaderboard.

### Why Is This Information Collected?

- A **unique ID (UUID)** is necessary to log your scores and distinguish your data from other players.
- A **nickname** is required to personalise the leaderboard experience and display your scores.
- **Scores and medal information** are stored to provide the leaderboard functionality and allow you to track your progress and compare it with other players.

### Additional Information

- None of the data collected is **personally identifiable**.
- All data can be erased at any time with a single click.
- Choosing not to accept these T&Cs does not affect your ability to use any other features of the game
- Your data is not shared with or sold to any Third Parties

### Data Storage and Security

- Leaderboard data is securely stored on our servers, which are protected by industry-standard security measures, including HTTPS encryption. Access to this data is restricted to authorized personnel only.

### Data Retention

- Leaderboard data is retained as long as the leaderboard feature is active or until you request its deletion
"""


API_KEY = "wrd_pk_7f9a8b3c4d2e1f0"
URL_BASE = "https://www.wordiculum.com/api/leaderboard_api.php"
MODE_NAMES = {1: "Classic", 2: "Blitz", 3: "Rush"}

VERS = "0.3.20"

CHANGE_LOG = [
    "0.3.20: Deliver animated points before updating the score bar; keep every word at the three-letter animation duration.",
    "0.3.19: Run ordinary scoring feedback at three-times speed; preserve tap cancellation and timed-mode exclusion.",
    "0.3.18: Sequential Classic scoring feedback with interruptible final fade; no scoring animations or periodic leaderboard wait in timed play.",
    "0.3.17: Fix leaderboard opt-in switch handling and registration-failure state.",
    "0.3.16: Preserve existing Android player data across storage upgrades; fix changing animations after submitting words.",
    "0.3.15: Keep clipboard service alive for Share/Load and backups; completed boards share as fresh playable grids.",
    "0.3.14: Native-control fireworks and balloons for a completed board; static celebration with animations off.",
    "0.3.13: Growing letters; consistent controls and panels; separate word/point progress bars, board-fact thermometer and full-height found-words panel.",
    "V.0.3.12\n",
    "1. Android temporarily locked to portrait while landscape layout is repaired.\n",
    "V.0.3.11\n",
    "1. Landscape keeps the complete board and word-entry controls together.\n",
    "2. Rotation preserves tile selection; settings switches have larger touch targets.\n",
    "V.0.3.10\n",
    "1. Fixed Flet 1.x clipboard actions and the leaderboard website link.\n",
    "2. Larger supporting controls and a clearer Submit button.\n",
    "3. Shorter progress feedback; no progress-animation delay when animations are off or in timed modes.\n",
    "V.0.3.9\n",
    "1. Restored the complete Android word list; fixes valid words being rejected.\n",
    "2. Existing games recover missing words without resetting score, found words or tile-use counts.\n",
    "V.0.3.8\n",
    "1. Updated to Flet 1.1.4 and Android 16 (API 36).\n",
    "V.0.3.7\n",
    "1. Updated to Flet 0.83.0 — modernised all API calls to match new framework. \n",
    "2. Async improvements: blocking time.sleep() calls replaced with asyncio.sleep() throughout. \n",
    "3. Help and hint handlers converted to async for smoother UI response. \n",
    "4. Hint display refactored for cleaner layout and more reliable close behaviour. \n",
    "5. App entry point updated to ft.run() with correct asset path resolution. \n",
    "V.0.3.6\n",
    "1. Re-link function for leaderboard (save your credentails). \n",
    "2. Sort leadeboard by high score or total score. \n",
    "3. Submit missing words for inclusion on master list \n",
    "4. Updated wordlists auto-downloaded when newer found \n",
    "5. Made landscape orientation usable. Found words and game info shifts to right to fill dead landscape space \n",
    "V.0.3.53\n",
    "1. Layout in Leaderboard Settings Fixed. \n",
    "V.0.3.52\n",
    "1. Some very minor bug fixes. \n",
    "V.0.3.51\n",
    "1. Layout bug fixes. \n",
    "V.0.3.5\n",
    "1. Leaderboard visuals improved. Medals visualised in leaderboard. Total Score etc. \n",
    "2. Gameplay features highlighted. \n",
    "3. Hint word in description text obfuscation. \n",
    "V.0.3.4\n",
    "1. Leaderboard onboarding and leaderboard mechanics improved \n",
    "2. Shrinking tiles hopefully fixed \n",
    "V.0.3.3\n",
    "1. Game Buttons collase / expand to prevent accidental game end scenario \n",
    "2. Added leaderboard Icon and leaderboard functionality! \n",
    "3. Messed around with the 'found word' display AGAIN. the green now blends with tile background after animations are complete, and score bubbles vanish \n",
    "4. Added method to backup / restore all game settings, highscore, medals, current game progress etc - useful if moving devices or reinstalling app \n",
    "5. Ammended slighlty the way tiles are sized, to make game look better in landscape mode (not for phones, it will still kinda deliberately not work in landscape mode on phones, but it will look better on a laptop etc)\n",
    "6. Fixed the hinting alert system which I broke in 0.3.29 somehow \n",
    "7. Fixed some stuff related to test grids \n",
    "V.0.3.29\n",
    "1. All visual decorations can be be set on or off \n",
    "2. Fixed bug with backtrack on QU \n",
    "3. Searchlight beam can grow, shrink or be turned off \n",
    "4. score progress bar now indicates how close to hints you are \n",
    "V.0.3.28\n",
    "1. RE-jigged the animation / score updater to improve appearance\n",
    "2. Fixed bug with backtrack button \n",
    "V.0.3.27\n",
    "1. Fixed the Stars sizes breaking over width of logo and being clipped\n",
    "2. Added a slider for star size\n",
    "3. Fixed slight bug in scoring visualisation bar when game is restored\n",
    "4. Indication of next valid letter (adjacent tiles not already selected)\n",
    "5. Real time alternative path(s) shown (border colour)\n",
    "V.0.3.26\n",
    "1. prevented user clicking same letter (ie grid position) again if that grid position has already been selected (02.02.25)\n",
    "2. clicking on the last selected letter will now deselect it (02.02.25)\n",
    "3. points from each word letter in foudn word visualised moving from score bubbles to score progress bar\n",
    "V.0.3.25\n",
    "1. score for individual letters visible in small bubbble when letter selected (31.01.25)\n",
    "2. fixed issue with incorrect dead and dying letters application after game restoration (31.01.25)\n",
    "3. removed ask to restore on startup (31.01.25)\n",
    "V.03.14\n",
    "Added feature that shows already found words that follow pattern of current letters typed / tapped.\n",
    "V.0.2.99\n",
    "1. Various minor bug fixes. Improved hinting system to ensure definitions are always accurate.\n",
    "2. show dead letters option (not used in any word).\n",
    "3. Remove words with no definitions option (helpful if you want hints with definitions).\n",
    "4. Progress tracker above grid\n",
    "No change log maintained for versions below 0.2.99\n",
]


CREDITTEXT = f"""
Coding:
Flet and Flutter

Flet: A Python framework for building Flutter apps
Flutter: An open-source mobile app development framework created by Google

Word Stuff

NLTK Wordnet: A lexical database for the English language, used for dictionary definitions
SCOWL: A wordlist used for validating words in the game

Fonts:
Famirids by Axel Lymphos: Used for the timer font
Fortzilla by GGBotNet: Used for the big word font
Oxanium by Severin Meyer: Used for the main font
Kanit by Cadson Demak: Used for the arrows font

Game Development:

Developed by Gordon Smith.
Special thanks to all the play testsers for your feedback and suggestions.
Particular thanks to Kelly - finally one of my 'special interests' that you not only tolerate but appear to enjoy.
Also thanks to Dean, Jo, Sam, Bernard, Hannah, Cheryl, Jen.
I'm not going to thank the AIs that helped because they're not human, but they do deserve to be mentioned in the credits:
Abacus AI (Chat LLM) provides access to 18 different agents including:
Chat GPT, Claude, Deepseek, Llama, Grok, Gemini.
All of them have been used at various stages to help generate the imagery, the code, the ideas etc.

Change Log:

{"".join(CHANGE_LOG)}
    """


GRADIENT_MAP = {
    "N": (ft.Alignment.BOTTOM_CENTER, ft.Alignment.TOP_CENTER),
    "S": (ft.Alignment.TOP_CENTER, ft.Alignment.BOTTOM_CENTER),
    "E": (ft.Alignment.CENTER_LEFT, ft.Alignment.CENTER_RIGHT),
    "W": (ft.Alignment.CENTER_RIGHT, ft.Alignment.CENTER_LEFT),
    "NW": (ft.Alignment.BOTTOM_RIGHT, ft.Alignment.TOP_LEFT),
    "NE": (ft.Alignment.BOTTOM_LEFT, ft.Alignment.TOP_RIGHT),
    "SW": (ft.Alignment.TOP_RIGHT, ft.Alignment.BOTTOM_LEFT),
    "SE": (ft.Alignment.TOP_LEFT, ft.Alignment.BOTTOM_RIGHT)
}


VOWELS = 'aeiou'
FIRST_LETTER_REVEAL = 5

NAMELIST = [
    'Willy Wordsworth',
    'Lexi Con',             # Lexicon
    'Synn Tachs',           # Syntax
    'Ada Verb',             # Adverb
    'Dev Inijun',           # Definition
    'Miss P. Elling',       # Misspelling
    'Ann T. Nym',           # Antonym
    'Sy Nonnym',            # Synonym
    'Vera Bose',            # Verbose
    'Sim E. Lee',          # Simile
    'Thea Saurus',         # Thesaurus
    'Cal Igraphy',         # Calligraphy
    'Dee Scription',       # Description
    'Emma Phasis',         # Emphasis
    'Connie Tation',       # Connotation
    'Cliff Notes',         # CliffNotes
    "Phil O'Logy",          # Philology
    'Par Agraff',          # Paragraph
    'Sy Mantic',           # Semantic
    'Etta Mology',         # Etymology
    'Sue Ficks',           # Suffix
    'Perry Odd',           # Period
    'Cole On',             # Colon
    'Otto Correct',        # Autocorrect
]


# Point values for medals
MEDAL_POINTS = {
    'pink': 1,
    'purple': 2,
    'gold': 3
}

# Rank titles based on total points
RANK_TITLES = {
    5: "Neophyte",
    10: "Initiate",
    15: "Journeyman",
    20: "Champion",
    30: "Master",
    40: "Grandmaster",
    50: "Supreme Master"
}

# Prestige titles based on specific medal counts
PRESTIGE_TITLES = {
    'gold': {
        3: "Celebrated",
        5: "Illustrious",
        7: "Venerated",
        10: "Legendary"
    },
    'purple': {
        5: "Notable",
        10: "Distinguished",
        15: "Renowned"
    },
    'pink': {
        10: "Dedicated",
        20: "Persistent",
        30: "Tireless"
    }
}

# Gender-neutral peerage titles based on highest achieved score
PEERAGE_TITLES = {
    800: "Elder",  # instead of Prince
    700: "Oracle",
    600: "Chancellor",
    500: "Regent",
    400: "Warden",
    300: "Sage"
}

# Role titles based on combinations
ROLE_TITLES = {
    # Supreme Master combinations
    ('Supreme Master', 'Legendary'): "Word-Summoner Extraordinaire",
    ('Supreme Master', 'Illustrious'): "Word-Summoner",
    ('Supreme Master', 'Venerated'): "Word-Spinner",
    ('Supreme Master', 'Celebrated'): "Word-Sage",
    ('Supreme Master', 'Renowned'): "Word-Diviner",
    ('Supreme Master', 'Distinguished'): "Word-Explorer",
    ('Supreme Master', 'Notable'): "Word-Curator",
    ('Supreme Master', 'Tireless'): "Word-Tender",
    ('Supreme Master', 'Persistent'): "Word-Grinder",
    ('Supreme Master', 'Dedicated'): "Word-Ambassador",

    # Grandmaster combinations
    ('Grandmaster', 'Legendary'): "Word-Hunter Extraordinaire",
    ('Grandmaster', 'Illustrious'): "Word-Hunter",
    ('Grandmaster', 'Venerated'): "Word-Technician",
    ('Grandmaster', 'Celebrated'): "Word-Engineer",
    ('Grandmaster', 'Renowned'): "Word-Worrier",
    ('Grandmaster', 'Distinguished'): "Word-Tracker",
    ('Grandmaster', 'Notable'): "Word-Ranger",
    ('Grandmaster', 'Tireless'): "Word-Assassin",
    ('Grandmaster', 'Persistent'): "Word-Overseer",
    ('Grandmaster', 'Dedicated'): "Word-Pioneer",

    # Master combinations
    ('Master', 'Legendary'): "Word-Finder Extraordinaire",
    ('Master', 'Illustrious'): "Word-Finder",
    ('Master', 'Venerated'): "Word-Rescuer",
    ('Master', 'Celebrated'): "Word-Stalker",
    ('Master', 'Renowned'): "Word-Chaser",
    ('Master', 'Distinguished'): "Word-Wrestler",
    ('Master', 'Notable'): "Word-Hurdler",
    ('Master', 'Tireless'): "Word-Tamer",
    ('Master', 'Persistent'): "Word-Keeper",
    ('Master', 'Dedicated'): "Word-Bandit",

    # Champion combinations
    ('Champion', 'Legendary'): "Word-Seeker Extraordinaire",
    ('Champion', 'Illustrious'): "Word-Seeker",
    ('Champion', 'Venerated'): "Word-Weaver",
    ('Champion', 'Celebrated'): "Word-Sculptor",
    ('Champion', 'Renowned'): "Word-Artisan",
    ('Champion', 'Distinguished'): "Word-Sentinel",
    ('Champion', 'Notable'): "Word-Guardian",
    ('Champion', 'Tireless'): "Word-Wanderer",
    ('Champion', 'Persistent'): "Word-Scout",
    ('Champion', 'Dedicated'): "Word-Nomad",

    # Journeyman combinations
    ('Journeyman', 'Legendary'): "Word-Smith Extraordinaire",
    ('Journeyman', 'Illustrious'): "Word-Smith",
    ('Journeyman', 'Venerated'): "Word-Crafter",
    ('Journeyman', 'Celebrated'): "Word-Forger",
    ('Journeyman', 'Renowned'): "Word-Mason",
    ('Journeyman', 'Distinguished'): "Word-Builder",
    ('Journeyman', 'Notable'): "Word-Shaper",
    ('Journeyman', 'Tireless'): "Word-Apprentice",
    ('Journeyman', 'Persistent'): "Word-Student",
    ('Journeyman', 'Dedicated'): "Word-Novice",

    # Initiate combinations
    ('Initiate', 'Legendary'): "Word-Walker Extraordinaire",
    ('Initiate', 'Illustrious'): "Word-Walker",
    ('Initiate', 'Venerated'): "Word-Gatherer",
    ('Initiate', 'Celebrated'): "Word-Collector",
    ('Initiate', 'Renowned'): "Word-Seeker",
    ('Initiate', 'Distinguished'): "Word-Follower",
    ('Initiate', 'Notable'): "Word-Pupil",
    ('Initiate', 'Tireless'): "Word-Aspirant",
    ('Initiate', 'Persistent'): "Word-Initiate",
    ('Initiate', 'Dedicated'): "Word-Acolyte",

    # Neophyte combinations
    ('Neophyte', 'Legendary'): "Word-Dreamer Extraordinaire",
    ('Neophyte', 'Illustrious'): "Word-Dreamer",
    ('Neophyte', 'Venerated'): "Word-Watcher",
    ('Neophyte', 'Celebrated'): "Word-Observer",
    ('Neophyte', 'Renowned'): "Word-Listener",
    ('Neophyte', 'Distinguished'): "Word-Reader",
    ('Neophyte', 'Notable'): "Word-Beginner",
    ('Neophyte', 'Tireless'): "Word-Enthusiast",
    ('Neophyte', 'Persistent'): "Word-Admirer",
    ('Neophyte', 'Dedicated'): "Word-Devotee"
}

WORDNET_PATH = str(ASSETS_DIR / "corpora" / "wordnet")
BLITZTIMER = 180  # game length in seconds
RUSHTIME = 25  # game starting time allowance in seconds
RUSH_MULTIPLIER = 3  # number of seconds given per letter
HINT_THRESHOLD = 77  # percentage of points needed before you get hints for remaining words
TIMEOUTLIMIT = 12  # time to display the "rotate your phone" in seconds
MIN_DIM = 15  # Define constant for minimum dimension
TILE_DIMS = 40
TILE_DIM_FACTOR = 1.3
PINK_MEDAL = (75, 125)
PURPLE_MEDAL = (126, 200)
GOLD_MEDAL = (201, 99999)

DIRECTION_ARROWS = {
    (-1, -1): "⇖",  # NW
    (-1, 0): "⇑",   # N
    (-1, 1): "⇗",   # NE
    (0, -1): "⇐",   # W
    (0, 1): "⇒",    # E
    (1, -1): "⇙",   # SW
    (1, 0): "⇓",    # S
    (1, 1): "⇘",    # SE
}

DEFAULT_SETTINGS = {
    "theme": "dark",  # Default theme
    "show_max_score": True,
    "auto_focus": False,
    "word_length_min": 2,  # Default minimum word length
    "current_grid": None,  # No grid saved by default
    "restore_method": 0,  # Auto Restore
    "find_plurals": True,
    "reveal_longest": True,
    "high_score": [0, 0, 0],
    "page_dims": [0, 0],
    "do_animations": True,
    "medals": [0],
    "dead_letters": False,
    "undefined_filter": False,
    "star_size_divisor": 12,
    "searchlight_divisor": 1,
    "show_dice_nums": True,
    "show_alt_paths": True,
    "show_score_bubbles": True,
    "uuid": None,
    "leaderboardoptin": False,
    "nickname": None
}

# Keys in DEFAULT_SETTINGS that are boolean (used for migration from string bools)
BOOLEAN_SETTINGS_KEYS = {
    "show_max_score", "auto_focus", "find_plurals", "reveal_longest",
    "do_animations", "dead_letters", "undefined_filter", "show_dice_nums",
    "show_alt_paths", "show_score_bubbles", "leaderboardoptin",
}
