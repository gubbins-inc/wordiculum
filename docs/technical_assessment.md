# Wordiculum - Technical Assessment & Improvement Roadmap

## 1. Project Overview

**Wordiculum** is a Boggle-style word game built with Python/Flet targeting Android phones and tablets. Players find words by connecting adjacent letters in a 4x4 grid, scoring points based on word length.

| Property | Value |
|---|---|
| **Version** | 0.3.6 |
| **Framework** | Flet 0.27.6 (Python to Flutter) |
| **Target** | Android (min SDK 22, target SDK 33) |
| **Package** | `com.gubbins_inc.wordiculum` |
| **Codebase** | Single file: `src/main.py` (8,769 lines) |
| **Dependencies** | `flet==0.27.6` (sole dependency) |

### Game Modes

| Mode | Description | Timer |
|---|---|---|
| **Classic** | Untimed, relaxed play. Hints unlock at 77% completion. Medal awards. | None |
| **Blitz** | Race the clock | 180 seconds |
| **Rush** | Earn time by finding words | 25s start, +3s per letter found |

### Key Features

- Trie-based exhaustive word search across 4x4 grid with 8-directional adjacency
- 16 Boggle-style dice with standard face distributions
- WordNet corpus for definitions (bundled, offline)
- Dead letter detection (tiles not in any remaining word)
- Hint system with vowel/consonant patterns and progressive first-letter reveal
- Medal/achievement system with rank, prestige, peerage, and role titles
- Online leaderboard (opt-in, GDPR compliant, UUID-based)
- Encrypted grid sharing via clipboard (XOR cipher)
- Atomic JSON persistence with `.bak` backups
- Auto-updating wordlist from server
- Responsive layout for portrait, landscape, phone, and tablet

---

## 2. Architecture Analysis

### 2.1 Current Structure

```
src/main.py (8,769 lines)
  |
  |-- Module-level constants & config (lines 1-385)
  |     LEADERBOARD_TERMS, API_KEY, CHANGE_LOG, CREDITTEXT,
  |     GRADIANT_MAP, NAMELIST, MEDAL/RANK/PRESTIGE/PEERAGE/ROLE dicts,
  |     DIRECTION_ARROWS, DEFAULT_SETTINGS, game constants
  |
  |-- Free functions (lines 387-560)
  |     get_leaderboard(), lookup_wordnet(), fetch_definition(),
  |     create_dictionary(), get_persistent_storage_path(),
  |     settings_f_path(), encrypt_data(), decrypt_data()
  |
  |-- Persistence functions (lines 626-913)
  |     load_settings(), save_settings(), save_game_state(), load_game_state()
  |
  |-- LeaderboardManager class (lines 915-1017)
  |
  |-- check_wordlist_update() (lines 1019-1117)
  |
  |-- TileAnimations class (lines 1120-1132)
  |-- Countdown class (lines 1135-1163)
  |-- TrieNode class (lines 1166-1182)
  |-- Trie class (lines 1185-1215)
  |
  |-- WordiculumGame class (lines 1218-1857)
  |     Nested: Words, Settings, Scores, Grid
  |     Methods: word finding, grid generation, dead letter detection,
  |              position counting, game state management
  |
  |-- wait_for_dimensions() (lines 1860-1913)
  |-- preload_ui() (lines 1916-1925)
  |
  |-- async def main(page) (lines 1928-8769)
  |     ~6,840 lines of:
  |     - UI component creation
  |     - Event handlers (nested functions)
  |     - Game logic interleaved with UI updates
  |     - Leaderboard UI/logic
  |     - Settings dialogs
  |     - Help/hint system
  |     - Animation logic
```

### 2.2 Identified Issues

#### A. Monolithic Architecture
The `main()` function is ~6,840 lines containing nested function definitions, UI construction, event handling, and business logic. This makes the code:
- Difficult to navigate and reason about
- Impossible to unit test individual components
- Prone to accidental coupling through closure variables
- Memory-inefficient (all closures capture the full scope)

#### B. DRY Violations
Several patterns are repeated throughout:

1. **Duplicate UI for landscape mode** - `found_words_display` / `found_words_display2`, `word_list` / `duplicate_word_list`, `found_words_container` / `duplicate_found_words_container` are created and updated in parallel everywhere. Every update to one is copy-pasted to the other.

2. **Settings switch handlers** - `dicenum_change_handler`, `altpath_change_handler`, `scorebub_change_handler` are near-identical (lines 3868-3925). Each does: update settings dict, save, sync switch, update label, set game setting, refresh grid, page update.

3. **Leaderboard API calls** - The pattern of building headers, JSON-encoding, making `Request`, `urlopen`, parsing response is repeated in ~8 places (`validate_uuid`, `scrub_player_data`, `check_nickname`, `submit_medals_to_leaderboard`, `submit_score_to_leaderboard`, `get_leaderboard`, `verify_player`, `get_player_stats_and_medals`).

4. **Game state serialization** - `load_game_state()` has identical code blocks for persistent and assets paths (lines 838-912). The word/path tuple conversion is repeated in `load_game_state`, `update_game_state`, and `save_game_state`.

5. **Container dimension calculations** - `set_container_widths()` and `on_resize()` share significant overlapping logic for tile sizing, container widths, and font sizing. The `ph_const`, `full_grid_height`, and tile size calculations appear 3+ times.

6. **Snackbar creation** - The pattern `snack = ft.SnackBar(...); page.overlay.clear(); page.overlay.append(snack); snack.open = True; page.update()` appears ~20 times.

7. **Medal display logic** - Medal counting/grouping (gold/purple/pink) and star image creation is repeated in `deliver_medals()`, `ranking()`, and `get_player_stats_and_medals()`.

8. **Progress percentage calculation** - `round(((100/num2find)*numfound)/100, 2)` appears in multiple places with bare `except` handlers.

9. **Timer mode UI** - Blitz and Rush mode timer setup in `gm_changed()` duplicates the same `ft.Column` + `ft.Row` + `ft.Text` + `Countdown` structure for both `word_list` and `duplicate_word_list`.

10. **Dialog creation** - Alert dialogs with close buttons follow the same pattern everywhere, including the nested `close_dialog` function.

#### C. Performance Issues

1. **Trie rebuilt on every `find_all_words` call** (line 1719-1721) - The full dictionary is inserted into a new Trie each time the game initializes. The Trie should be built once and reused.

2. **`count_remaining_uses()` called per tile render** (line 6721) - Called inside `create_letter_tile()` which is called 16 times per `update_grid()`. Each call iterates all remaining words. This is O(16 * R * P) per grid update where R = remaining words, P = avg path length.

3. **Synchronous `time.sleep()` in UI thread** (lines 6857, 6984, 7024, 7155-7237, 7307, 7401, 8517) - Blocks the entire Flet event loop, freezing the UI on Android. Should use `await asyncio.sleep()`.

4. **Full grid re-render on every interaction** - `update_grid()` rebuilds all 16 tiles from scratch. There's no diffing or selective update.

5. **`save_settings()` called excessively** - Every switch toggle, slider change, and some event handlers trigger a full settings save with `os.fsync()`. On Android, this is expensive I/O.

6. **`load_settings()` called in `on_resize`** (line 2007) - Reads from disk on every window resize event, which fires frequently.

7. **Sequential definition loading** - `create_dictionary()` fetches definitions one-by-one in a loop. Could batch or parallelize.

8. **`lookup_wordnet()` scans index files linearly** - For each word, it reads through index files line by line. A binary search or pre-built index would be faster.

9. **Redundant dead letter recalculation** - `find_dead_letters()` and `update_remaining_words()` are sometimes called twice in sequence (lines 7131-7134 then 7194-7197 in `check_word`).

10. **`page.update()` called excessively** - Many functions call `page.update()` multiple times. Batching updates would reduce Flutter rebuild overhead.

#### D. Code Quality Issues

1. **Bare `except` clauses** - At least 15 instances of `except:` with no exception type, silently swallowing errors (e.g., lines 872, 1783, 2276, 4163, 6870).

2. **String booleans** - Settings use `"true"`/`"false"` strings instead of actual booleans. This leads to verbose comparisons like `True if settings["find_plurals"] == "true" else False` repeated everywhere.

3. **Inconsistent naming** - Mix of `camelCase` (`wordcomplete`, `bigwordthresh`), `snake_case` (`word_length_min`), abbreviations (`gm_changed`, `scorebub`), and typos (`GRADIANT_MAP` should be `GRADIENT_MAP`, `Seachlight`).

4. **Global mutable state** - `tile_animations` is a module-level instance accessed from within closures. The `game` object is created inside `main()` but accessed by dozens of nested functions through closure.

5. **Magic numbers** - Scattered throughout: `0.85`, `0.98`, `0.4`, `3.3`, `1.85`, `815`, `1150`, `16`, `30`, etc. for layout calculations.

6. **Settings loaded redundantly** - `load_settings()` is called from `main()`, `on_resize()`, `deliver_medals()`, `ranking()`, `add_medal()`, and `set_container_widths()` despite the settings dict being available in scope.

7. **`ast.literal_eval`** used for grid import (line 4100) - Evaluates arbitrary clipboard content. While safer than `eval()`, JSON would be more appropriate and consistent.

8. **API key in source code** (line 46) - `API_KEY = "wrd_pk_7f9a8b3c4d2e1f0"` is hardcoded.

---

## 3. Proposed Improvements

Each improvement is rated on:
- **Impact**: How much it improves the codebase (1-5)
- **Effort**: Work required (1=easy, 5=major refactor)
- **Risk**: Likelihood of introducing bugs (1=low, 5=high)
- **Pareto Score**: Impact / (Effort * Risk) - higher is better

### Improvement Matrix

| # | Improvement | Impact | Effort | Risk | Pareto | Category |
|---|---|---|---|---|---|---|
| 1 | Extract API client helper | 4 | 1 | 1 | 4.00 | DRY |
| 2 | Extract snackbar helper | 3 | 1 | 1 | 3.00 | DRY |
| 3 | Unify settings switch handlers | 4 | 1.5 | 1 | 2.67 | DRY |
| 4 | Cache position counts (remove per-tile calc) | 5 | 1 | 2 | 2.50 | Performance |
| 5 | Replace `time.sleep` with `asyncio.sleep` | 5 | 2 | 2 | 1.25 | Performance |
| 6 | Cache Trie across games | 4 | 1.5 | 1.5 | 1.78 | Performance |
| 7 | Eliminate duplicate landscape UI | 4 | 2.5 | 2 | 0.80 | DRY |
| 8 | Convert string booleans to real booleans | 3 | 2 | 2.5 | 0.60 | Quality |
| 9 | Extract constants/config to module | 3 | 1.5 | 1 | 2.00 | Structure |
| 10 | Extract game logic to separate module | 5 | 3 | 2 | 0.83 | Structure |
| 11 | Extract persistence layer to module | 4 | 2 | 1.5 | 1.33 | Structure |
| 12 | Extract leaderboard to module | 4 | 2.5 | 1.5 | 1.07 | Structure |
| 13 | Batch `page.update()` calls | 3 | 2 | 2 | 0.75 | Performance |
| 14 | Extract UI builders to module | 4 | 4 | 3 | 0.33 | Structure |
| 15 | Add proper error handling (remove bare excepts) | 3 | 2 | 2 | 0.75 | Quality |
| 16 | Reduce `save_settings` frequency (debounce) | 3 | 1.5 | 1.5 | 1.33 | Performance |
| 17 | Pre-build WordNet index for binary search | 3 | 3 | 2 | 0.50 | Performance |
| 18 | Extract serialization helpers | 3 | 1.5 | 1.5 | 1.33 | DRY |
| 19 | Normalise naming conventions | 2 | 3 | 2 | 0.33 | Quality |
| 20 | Extract medal/title logic to module | 3 | 2 | 1.5 | 1.00 | Structure |

### Pareto-Ranked Priority List

**Tier 1 - High impact, low effort (attack first):**

| Priority | # | Improvement | Pareto Score |
|---|---|---|---|
| 1st | 1 | Extract API client helper | 4.00 |
| 2nd | 2 | Extract snackbar helper | 3.00 |
| 3rd | 3 | Unify settings switch handlers | 2.67 |
| 4th | 4 | Cache position counts | 2.50 |
| 5th | 9 | Extract constants/config to module | 2.00 |
| 6th | 6 | Cache Trie across games | 1.78 |

**Tier 2 - Good returns, moderate effort:**

| Priority | # | Improvement | Pareto Score |
|---|---|---|---|
| 7th | 11 | Extract persistence layer | 1.33 |
| 8th | 16 | Debounce settings saves | 1.33 |
| 9th | 18 | Extract serialization helpers | 1.33 |
| 10th | 5 | Replace time.sleep with asyncio.sleep | 1.25 |
| 11th | 12 | Extract leaderboard to module | 1.07 |
| 12th | 20 | Extract medal/title logic | 1.00 |

**Tier 3 - Important but higher effort/risk:**

| Priority | # | Improvement | Pareto Score |
|---|---|---|---|
| 13th | 10 | Extract game logic to module | 0.83 |
| 14th | 7 | Eliminate duplicate landscape UI | 0.80 |
| 15th | 13 | Batch page.update() calls | 0.75 |
| 16th | 15 | Remove bare except clauses | 0.75 |
| 17th | 8 | Convert string booleans | 0.60 |
| 18th | 17 | Pre-build WordNet index | 0.50 |
| 19th | 14 | Extract UI builders to module | 0.33 |
| 20th | 19 | Normalise naming conventions | 0.33 |

---

## 4. Detailed Improvement Plans

### 4.1 Extract API Client Helper (Priority 1)

**Current state**: 8 functions make HTTP requests with copy-pasted `Request`/`urlopen`/JSON patterns.

**Proposed**: Create a single `api_request()` function:

```python
def api_request(endpoint_params=None, post_data=None, method='GET'):
    """Unified API request handler for leaderboard API."""
    headers = {
        'X-API-Key': API_KEY,
        'Content-Type': 'application/json'
    }
    url = URL_BASE
    if endpoint_params:
        url += '?' + urlencode(endpoint_params)

    data = json.dumps(post_data).encode('utf-8') if post_data else None
    request = Request(url, data=data, headers=headers, method=method)

    with urlopen(request) as response:
        return json.loads(response.read())
```

**Lines affected**: ~150 lines removed, ~20 added.

---

### 4.2 Extract Snackbar Helper (Priority 2)

**Current state**: 20+ instances of the create-clear-append-open-update pattern.

**Proposed**:

```python
def show_snack(page, text, bgcolor=None, duration=None, **kwargs):
    """Display a snackbar notification."""
    snack = ft.SnackBar(
        content=ft.Text(text, weight=ft.FontWeight.BOLD, size=14),
        bgcolor=bgcolor or ft.Colors.SURFACE_TINT,
        duration=duration,
        **kwargs
    )
    page.overlay.clear()
    page.overlay.append(snack)
    snack.open = True
    page.update()
    return snack
```

**Lines affected**: ~100 lines removed, ~15 added.

---

### 4.3 Unify Settings Switch Handlers (Priority 3)

**Current state**: `dicenum_change_handler`, `altpath_change_handler`, `scorebub_change_handler` are near-identical 15-line functions.

**Proposed**: Generic handler factory:

```python
def make_visual_setting_handler(setting_key, label_widget, label_format, game_attr):
    def handler(e):
        settings[setting_key] = "true" if e.control.value else "false"
        save_settings(settings)
        e.control.value = settings[setting_key] == "true"
        label_widget.value = label_format.format("On" if e.control.value else "Off")
        setattr(game.settings, game_attr, e.control.value)
        update_grid(grid_view, game.gridstates.grid, game.gridstates.dice_grid,
                    selected_positions=game.gridstates.selected_positions)
        page.update()
    return handler
```

**Lines affected**: ~60 lines removed, ~15 added.

---

### 4.4 Cache Position Counts (Priority 4)

**Current state**: `count_remaining_uses()` iterates all remaining words every time it's called, and it's called from inside `create_letter_tile()` (16 calls per grid render).

**Proposed**: Maintain a `position_counts` dict incrementally. When a word is found, decrement counts for positions in that word's path. Store on `game.words`.

```python
# In update_remaining_words():
def update_remaining_words(self, found_word_tuple):
    word, path = found_word_tuple
    for remaining_word, remaining_path in self.words.remaining_words:
        if word == remaining_word:
            self.words.remaining_words.remove((remaining_word, remaining_path))
            # Decrement cached counts
            for pos in remaining_path:
                self.words.position_counts[pos] -= 1
            break
```

Then in `create_letter_tile`, replace `game.count_remaining_uses()` with direct dict lookup: `game.words.position_counts.get((i, j), 0)`.

**Performance gain**: Eliminates O(R * P) per tile render. Grid updates go from O(16 * R * P) to O(16).

---

### 4.5 Extract Constants/Config to Module (Priority 5)

**Current state**: First 385 lines of `main.py` are constants, dictionaries, and configuration.

**Proposed**: Create `src/config.py` containing:
- `LEADERBOARD_TERMS`, `CREDITTEXT`, `CHANGE_LOG`
- `DEFAULT_SETTINGS`
- `MEDAL_POINTS`, `RANK_TITLES`, `PRESTIGE_TITLES`, `PEERAGE_TITLES`, `ROLE_TITLES`
- `NAMELIST`
- `DIRECTION_ARROWS`, `GRADIANT_MAP`, `VOWELS`
- Game constants (`BLITZTIMER`, `RUSHTIME`, etc.)
- Dice definitions

**Lines moved**: ~385 lines out of `main.py`.

---

### 4.6 Cache Trie Across Games (Priority 6)

**Current state**: A new `Trie` is built from the full dictionary (~100k words) every time `find_all_words()` is called.

**Proposed**: Build the Trie once at game object construction and store it:

```python
class WordiculumGame:
    def __init__(self):
        self.full_dict = self.load_wordlist("assets/wordlist.txt")
        self._trie = self._build_trie(self.full_dict)

    def _build_trie(self, wordlist):
        trie = Trie()
        for word in wordlist:
            trie.insert(word)
        return trie

    def find_all_words(self, grid, wordlist_dict, word_to_find=None):
        # Use self._trie instead of rebuilding
```

Rebuild only when the wordlist changes (after server update).

**Performance gain**: Saves ~100k Trie insertions per game start.

---

### 4.7 Replace `time.sleep` with `asyncio.sleep` (Priority 10)

**Current state**: Multiple `time.sleep()` calls block the UI thread:
- `time.sleep(0.35)` in `trigger_animations()` (line 6857)
- `time.sleep(1.5)` in `hint_now_check()` (line 6984)
- `time.sleep(delay_ms/1000)` in `smooth_progress()` (line 7024)
- Multiple `time.sleep(0.15)` and `time.sleep(0.05)` in `check_word()` (lines 7155-7237)
- `time.sleep(2.5)` in check_word congratulations (line 7307)
- `time.sleep(0.05)` in `get_player_stats_and_medals()` (line 2793)
- `time.sleep(0.1)` in `open_detailed_help_from_bs()` (line 8517)

**Impact on Android**: These freeze the entire UI. The user cannot scroll, tap, or interact while sleeping.

**Proposed**: Convert all blocking functions to `async` and use `await asyncio.sleep()`. This requires:
1. Making `check_word`, `trigger_animations`, `smooth_progress` async
2. Updating callers to `await` or use `asyncio.create_task()`
3. Changing `submit_btn.on_click` and `word_input.on_submit` to async handlers

---

### 4.8 Eliminate Duplicate Landscape UI (Priority 14)

**Current state**: Every UI update must be applied to both portrait and landscape copies:
- `found_words_display` + `found_words_display2`
- `found_words_container` + `duplicate_found_words_container`
- `word_list` + `duplicate_word_list`

This doubles the code for every display update and is a consistent source of bugs when one copy is updated but the other forgotten.

**Proposed**: Use a single data model and render function. Instead of duplicating widgets, dynamically move them based on orientation:

```python
def get_active_containers(is_landscape):
    """Return the appropriate containers for current orientation."""
    if is_landscape:
        return right_found_container, right_word_list
    return found_words_container, word_list
```

Or use Flet's `ResponsiveRow` with breakpoints to handle orientation changes natively.

---

## 5. Proposed Module Structure

After all structural improvements:

```
src/
  main.py              # Entry point, page setup, layout composition (~800 lines)
  config.py            # Constants, settings defaults, dictionaries (~400 lines)
  game/
    __init__.py
    engine.py           # WordiculumGame class, word finding, Trie (~700 lines)
    grid.py             # Grid generation, Q handling, adjacency (~200 lines)
    scoring.py          # Score calculation, medals, titles (~250 lines)
  persistence/
    __init__.py
    storage.py          # Save/load settings, game state, atomic writes (~300 lines)
    crypto.py           # Encrypt/decrypt, grid sharing (~80 lines)
    serialization.py    # Word/path tuple conversion helpers (~100 lines)
  network/
    __init__.py
    api_client.py       # Unified API request helper (~50 lines)
    leaderboard.py      # LeaderboardManager, score submission (~300 lines)
    wordlist_updater.py # check_wordlist_update (~100 lines)
  ui/
    __init__.py
    helpers.py          # show_snack, create_dialog, responsive utils (~100 lines)
    tiles.py            # create_letter_tile, update_grid (~350 lines)
    sidebar.py          # Sidebar construction, settings switches (~400 lines)
    scores_view.py      # Leaderboard/scores pagelet (~500 lines)
    dialogs.py          # Settings, playstyle, help, credits dialogs (~500 lines)
    animations.py       # TileAnimations, Countdown, reward stack (~200 lines)
    game_controls.py    # Input row, buttons, progress bars (~400 lines)
  dictionary/
    __init__.py
    wordnet.py          # lookup_wordnet, fetch_definition (~100 lines)
```

**Total**: ~5,030 lines (42% reduction from 8,769 through DRY improvements and comment/docstring trimming).

---

## 6. Implementation Strategy

### Phase 1: Quick Wins (1-2 days)
Items 1-3, 5, 9: Extract helpers, unify handlers, extract config.
- Low risk, immediate code clarity improvement
- Can be done incrementally without breaking anything
- Each change is independently testable

### Phase 2: Performance Fixes (1-2 days)
Items 4, 6, 10, 16: Cache position counts, cache Trie, replace time.sleep, debounce saves.
- Directly improves Android responsiveness
- Position count caching is the single biggest performance win
- `time.sleep` replacement is critical for user experience

### Phase 3: Module Extraction (3-5 days)
Items 11, 12, 18, 20: Extract persistence, leaderboard, serialization, medals.
- Move code out of `main()` into importable modules
- Keep `main()` as orchestrator only
- Test after each extraction

### Phase 4: UI Refactoring (3-5 days)
Items 7, 13, 14, 15: Eliminate duplicate UI, batch updates, extract UI builders, fix error handling.
- Highest risk changes - directly affect rendering
- Should be done after modules are extracted so each piece is testable
- Landscape deduplication is the biggest structural change

### Phase 5: Polish (1-2 days)
Items 8, 17, 19: String booleans, WordNet indexing, naming conventions.
- Lower priority quality-of-life improvements
- String boolean conversion touches many files and is tedious but low-complexity
- Naming normalisation should be done last to avoid merge conflicts with other phases

---

## 7. Risk Mitigation

1. **No existing tests** - The project has no test suite. Before any refactoring, consider adding integration tests that verify:
   - Game initialisation with a test grid produces expected word count
   - Word submission updates score correctly
   - Save/restore cycle preserves game state
   - API request formatting is correct

2. **Single-file to multi-file** - Flet's `flet build` may need configuration changes when moving to a package structure. Verify the `[tool.flet.app]` path still works.

3. **Closure dependencies** - Many nested functions in `main()` rely on variables from the enclosing scope (`game`, `page`, `grid_view`, `settings`, etc.). When extracting to modules, these need to become explicit parameters or class attributes.

4. **Android-specific testing** - Performance improvements should be validated on actual Android hardware, not just desktop. The `time.sleep` to `asyncio.sleep` migration especially needs testing for animation timing.

---

## 8. Summary

The codebase is functional and feature-rich but suffers from its monolithic single-file structure. The most impactful improvements are:

1. **Extract reusable helpers** (API client, snackbar, switch handlers) - immediately reduces line count and copy-paste errors
2. **Cache position counts** - eliminates the biggest per-frame performance bottleneck
3. **Replace `time.sleep`** - stops the UI from freezing on Android
4. **Cache the Trie** - speeds up game initialisation
5. **Extract constants to config module** - first step toward multi-file structure

Following the Pareto-ranked priority list, the first 6 items deliver roughly 80% of the improvement for 20% of the total effort.
