# Wordiculum Improvement Tracker

> **Purpose**: Track progress on the 20 improvements identified in `docs/technical_assessment.md`.
> Designed so a fresh agent can pick up where the last one left off.

## Quick Reference

- **Project**: `C:\Users\brave\Documents\python\flet_app\Wordiculum`
- **Main source file**: `src/main.py` (~6,538 lines in master; ~7,291 lines with maze mode in `feature/maze-mode`)
- **Maze logic file**: `src/maze_logic.py` (~290 lines — MazeGame class; exists only in `feature/maze-mode` branch)
- **Config file**: `src/config.py` (~386 lines — constants, lookup tables, default settings)
- **Game logic file**: `src/game_logic.py` (~846 lines — Trie, WordiculumGame, word lookup)
- **Persistence file**: `src/persistence.py` (~522 lines — settings, game state, encryption, wordlist update, serialization helpers)
- **Leaderboard file**: `src/leaderboard.py` (~265 lines — API calls, LeaderboardManager, submissions)
- **Scoring file**: `src/scoring.py` (~147 lines — medal grouping, title calculation, point logic)
- **UI Helpers file**: `src/ui_helpers.py` (~174 lines — pure UI utilities, grid adjacency, text transforms)
- **Assessment document**: `docs/technical_assessment.md`
- **Framework**: Flet 0.27.6 (Python to Flutter), targeting Android
- **No test suite exists** — all verification is manual (run the app, exercise features)

---

## Progress Summary

| # | Improvement | Pareto | Status | Notes |
|---|---|---|---|---|
| 1 | Extract API client helper | 4.00 | DONE | `api_request()` added, 9 call sites refactored |
| 2 | Extract snackbar helper | 3.00 | DONE | `show_snack()` added, 18 call sites refactored |
| 3 | Unify settings switch handlers | 2.67 | DONE | `make_visual_setting_handler()` factory, 3 handlers replaced |
| 4 | Cache position counts | 2.50 | DONE | `rebuild_position_counts()` + incremental decrements |
| 5 | Replace `time.sleep` with `asyncio.sleep` | 1.25 | DONE | 12 sleeps converted, 7 functions made async |
| 6 | Cache Trie across games | 1.78 | DONE | Trie built once in `__init__`, incrementally updated |
| 7 | Eliminate duplicate landscape UI | 0.80 | DONE | Sync helpers + word list factory pattern |
| 8 | Convert string booleans to real booleans | 0.60 | DONE | Migration function + all call sites converted |
| 9 | Extract constants/config to module | 2.00 | DONE | 370 lines → `src/config.py`, 28 constants exported |
| 10 | Extract game logic to separate module | 0.83 | DONE | 865 lines → `src/game_logic.py` |
| 11 | Extract persistence layer to module | 1.33 | DONE | 506 lines → `src/persistence.py` |
| 12 | Extract leaderboard to module | 1.07 | DONE | 265 lines → `src/leaderboard.py` |
| 13 | Batch `page.update()` calls | 0.75 | DONE | ~10 redundant calls removed |
| 14 | Extract UI builders to module | 0.33 | DONE | 9 pure functions → `src/ui_helpers.py` |
| 15 | Add proper error handling | 0.75 | DONE | All 13 bare excepts replaced with specific types |
| 16 | Reduce `save_settings` frequency | 1.33 | DONE | `debounced_save_settings()` with 0.5s timer |
| 17 | Pre-build WordNet index | 0.50 | DONE | O(1) dict lookup replaces linear scan |
| 18 | Extract serialization helpers | 1.33 | DONE | 4 helpers in `persistence.py`, 6 call sites refactored |
| 19 | Normalise naming conventions | 0.33 | DONE | 12 renames (typos, abbreviations, camelCase → snake_case) |
| 20 | Extract medal/title logic to module | 1.00 | DONE | 147 lines → `src/scoring.py` |

---

## Completed Items

### Item 1: Extract API Client Helper — DONE

**What was done**: Added a module-level `api_request()` function near line 387 in `src/main.py`. It provides a unified interface for all leaderboard API calls.

**Function signature**:
```python
def api_request(params=None, post_data=None, url=None):
    """
    Returns: tuple (result_dict, error_string) — one is always None.
    Uses module-level API_KEY and URL_BASE. Pass params for GET, post_data for POST.
    """
```

**Call sites refactored** (9 total):

| Function | Location | Type | Return style | Notes |
|---|---|---|---|---|
| `get_leaderboard()` | Module-level, ~line 420 | GET | `(result, error)` | Now a one-liner wrapper |
| `validate_uuid()` | `LeaderboardManager` method | POST | `bool` | Caller checks `result.get('status')` |
| `scrub_player_data()` | `LeaderboardManager` method | POST | `(bool, str)` | Keeps settings-clearing logic |
| `verify_player()` | Nested in `main()` | 2x GET | `(bool, str)` | Two sequential calls |
| `get_player_stats_and_medals()` | Nested in `main()` | 2x GET loop | dict | Kept `time.sleep(0.05)` between calls |
| `check_nickname()` | Nested in `main()` | POST | UI side-effects | Uses if/elif/else on result |
| `submit_medals_to_leaderboard()` | Nested in `main()` | POST | dict | Early-return guards preserved |
| `submit_score_to_leaderboard()` | Nested in `main()` | POST in loop | dict | Per-mode loop preserved |
| `submit_word_to_api()` | Nested in `main()` | POST | `(result, error)` | **Bug fixed** (see below) |

**Bug fixed**: `submit_word_to_api()` was using `f"{URL_BASE}/api/leaderboard_api.php"` but `URL_BASE` already equals `"https://www.wordiculum.com/api/leaderboard_api.php"`, creating a double-path URL. Now correctly uses `URL_BASE` via the helper.

**Not touched**: `check_wordlist_update()` (line ~1019) — uses a completely different endpoint (`https://www.wordiculum.com/game_data/wordlist.txt`), custom SSL context, HEAD+GET, timeouts. Not a leaderboard API call.

**Lines saved**: ~145 lines of duplicated boilerplate removed.

---

### Item 2: Extract Snackbar Helper — DONE

**What was done**: Added a module-level `show_snack()` function near line 420 in `src/main.py`.

**Function signature**:
```python
def show_snack(page, text=None, bgcolor=None, content=None, bold=True, size=14, **kwargs):
    """Display a snackbar notification. Pass text for simple messages, or content for custom controls."""
    # Returns the snack object (needed when callers reference it, e.g. close_snack)
```

**Behaviour**: Creates `ft.Text` from `text` param (with bold/size), or uses `content` directly for complex layouts. Clears overlay, appends snack, opens it, calls `page.update()`. Returns the `ft.SnackBar` instance.

**18 call sites refactored**:
- Simple bold text with `SURFACE_TINT` bgcolor: grid export, grid import, words removed, high score display, hinting available, word too short, check word feedback
- Simple bold text with no bgcolor: wordlist updated, enjoy playing
- Simple text without bold (`bold=False`): no UUID, account info copied (with `action="OK"`), theme toggle, new high score, word definition
- Custom bgcolor: time's up x2 (`CYAN_ACCENT_100`), check word feedback (dynamic `message_display.color`)
- Complex content (`content=` param): medal display (`ft.Column`, `LIGHT_BLUE`, `duration=12000`), hint display (`ft.Row` with `IconButton`s, `duration=30000`)

**Special handling for hint snackbar**: The close button's `on_click` references the snack itself. Solved by creating the close button first without `on_click`, calling `show_snack()` to get the snack reference, then assigning `on_click` after.

**Not touched**: `close_snack()` cleanup snackbar (line ~7935) — special-purpose empty snackbar for Flet cleanup, not a notification.

**Lines saved**: ~150 lines of duplicated boilerplate removed.

---

### Item 3: Unify Settings Switch Handlers — DONE

**What was done**: Created `make_visual_setting_handler(setting_key, label_widget, label_format, game_attr)` factory function (~line 3700) that returns a handler. Replaced three near-identical 18-line handlers (`dicenum_change_handler`, `altpath_change_handler`, `scorebub_change_handler`) with factory calls.

**How it works**: Each switch is created via `create_settings_switch()` without a `custom_change_handler`, then `.on_change` is assigned from the factory after creation (so the label widget reference is available).

**Not touched**: `animations_change_handler` — has additional logic for animation container scale/bounce that doesn't fit the common pattern.

**Lines saved**: ~45 lines removed, ~15 added.

---

### Item 4: Cache Position Counts — DONE

**What was done**: Position counts are now cached in `game.words.position_counts` and maintained incrementally.

**Changes**:
1. Added `rebuild_position_counts()` method on `WordiculumGame` — builds the full cache from `remaining_words` in O(R*P)
2. Updated `update_remaining_words()` — decrements counts for each position in the removed word's path (O(P) per word found, instead of full rebuild)
3. Replaced the per-tile `game.count_remaining_uses()` call in `create_letter_tile()` with direct dict lookup: `game.words.position_counts.get((i, j), 0)`
4. Fixed `initialize_game()` — the `position_counts` initialization was incorrectly nested inside `if not is_restore:`, causing it to be skipped on game restores. Now uses `rebuild_position_counts()` which always runs.
5. Added `rebuild_position_counts()` calls at all 5 places where `remaining_words` is reassigned outside the class (grid import, game restore x2, post_initialize filtering x2)
6. Added `position_counts = {}` to the `Words` dataclass init
7. Kept `count_remaining_uses()` as a fallback method (rebuilds cache if missing)

**Performance impact**: Grid render goes from O(16 * R * P) to O(16) per `update_grid()` call, where R = remaining words and P = avg path length. The cache is rebuilt from scratch only on game init/restore, and maintained incrementally during gameplay.

### Item 5: Replace `time.sleep` with `asyncio.sleep` — DONE

**What was done**: Converted all 12 `time.sleep()` calls to `await asyncio.sleep()`, making 7 functions async.

**Functions converted to async**:

| Function | Sleeps | Callers updated |
|---|---|---|
| `check_word` | 6 (0.15, 0.15, 0.05, 0.15, 0.15, 2.5) | `word_input.on_submit`, `submit_btn.on_click` (Flet supports async handlers), recursive self-call |
| `trigger_animations` | 1 (0.35) | `check_word` (await), `word_clicked` (await), `show_all_words` already async |
| `smooth_progress` | 1 (delay_ms/1000) | `check_word` (await x2) |
| `hint_now_check` | 1 (1.5) | `check_word` (await), `restore_game_data` (await), `main()` body (await), `import_grid` context (await) |
| `get_player_stats_and_medals` | 1 (0.05) | `on_click` lambda wrapped with `asyncio.ensure_future()` |
| `handle_long_press_help` | 1 (0.05) | `helpcontainer.on_long_press` (direct), hint snackbar button (`asyncio.ensure_future`) |
| `open_detailed_help_from_bs` | 1 (0.1) | Bottom sheet button (`asyncio.ensure_future`) |
| `word_clicked` | 0 (but calls async `trigger_animations`) | `on_click` handler in `format_word_columns` |

**Additional bugs fixed**:
- `asyncio.run(show_all_words(None))` inside `check_word` → `await show_all_words(None)` (`asyncio.run` fails inside an already-running event loop)
- `asyncio.run(help_or_hint(e))` → direct assignment `help_or_hint` (same issue)
- All 4 `asyncio.ensure_future()` calls → `page.run_task()` (ensure_future fails in Flet's thread pool threads which have no event loop; `page.run_task()` uses `run_coroutine_threadsafe` and works from any thread):
  - `import_grid()` on load_icon click
  - `get_player_stats_and_medals()` on leaderboard player click
  - `handle_long_press_help()` on hint snackbar restart button
  - `open_detailed_help_from_bs()` on bottom sheet "More Detail" button

**Lambda-to-async handling**: Where async functions are called from sync lambdas, `page.run_task(async_fn, *args)` schedules the coroutine on the page's event loop.

**Impact**: The UI no longer freezes during animations, hints, progress bar updates, or end-game celebrations on Android. All sleeps now yield control back to the Flet event loop.

---

### Item 6: Cache Trie Across Games — DONE

**What was done**: The Trie is now built once at `WordiculumGame` construction and reused across games. It is only rebuilt when the wordlist changes.

**Changes**:
1. Added `_build_trie(self, wordlist)` method (~line 1691) — builds a `Trie` from any word collection
2. Built Trie in `__init__` (~line 1288): `self._trie = self._build_trie(self.full_dict)`
3. Modified `find_all_words()` (~line 1715) — uses `self._trie` instead of rebuilding from scratch each call
4. Added Trie rebuild at wordlist update site (~line 7411): `game._trie = game._build_trie(game.full_dict)` after `game.full_dict = game.load_wordlist(...)`
5. Added incremental Trie insert at word addition site (~line 3603): `game._trie.insert(added_word)` inside the loop where `game.full_dict.add(added_word)` occurs

**Design choice**: Full rebuild only on wordlist update (rare). Individual word additions use `trie.insert()` for efficiency. `find_all_words()` no longer rebuilds the Trie at all — it just references `self._trie`.

**Performance impact**: Eliminates O(W) Trie construction on every new game, where W = ~100k dictionary words. The Trie is built once at app startup and maintained incrementally thereafter.

---

### Item 9: Extract Constants/Config to Module — DONE

**What was done**: Created `src/config.py` containing all constants, lookup tables, string literals, and default settings that were previously at the top of `src/main.py`.

**New file**: `src/config.py` (~370 lines) contains 28 exported names:
- String literals: `LEADERBOARD_TERMS`, `CREDITTEXT`, `CHANGE_LOG`
- API config: `API_KEY`, `URL_BASE`, `MODE_NAMES`, `VERS`
- Game constants: `VOWELS`, `FIRST_LETTER_REVEAL`, `WORDNET_PATH`, `BLITZTIMER`, `RUSHTIME`, `RUSH_MULTIPLIER`, `HINT_THRESHOLD`, `TIMEOUTLIMIT`, `MIN_DIM`, `TILE_DIMS`, `TILE_DIM_FACTOR`
- Medal/title tables: `MEDAL_POINTS`, `RANK_TITLES`, `PRESTIGE_TITLES`, `PEERAGE_TITLES`, `ROLE_TITLES`, `PINK_MEDAL`, `PURPLE_MEDAL`, `GOLD_MEDAL`
- UI tables: `GRADIANT_MAP`, `DIRECTION_ARROWS`, `NAMELIST`
- Settings: `DEFAULT_SETTINGS`

**Import in `main.py`**: Single `from config import (...)` statement with all 28 names. The module docstring was relocated to the top of `main.py`.

**Dependencies**: `config.py` imports only `flet as ft` (needed for `GRADIANT_MAP` alignment constants). `CREDITTEXT` uses an f-string referencing `CHANGE_LOG`, so both live in the same file.

**Build compatibility**: `pyproject.toml` sets `[tool.flet.app] path = "src"`, so `config.py` in `src/` is automatically included. The import `from config import ...` works because Flet's build system treats `src/` as the package root.

**Lines saved from `main.py`**: ~370 lines removed (8,450 → 8,029).

---

### Item 10: Extract Game Logic to Module — DONE

**What was done**: Created `src/game_logic.py` (~865 lines) containing all game logic with zero flet dependencies.

**Classes moved**:
- `TrieNode` — Trie node data structure
- `Trie` — Trie for efficient word storage/retrieval
- `WordiculumGame` — Main game class with nested dataclasses (`Words`, `Settings`, `Scores`, `Grid`)

**Functions moved**:
- `lookup_wordnet(word, wordnet_path)` — WordNet dictionary lookup
- `fetch_definition(word)` — async definition fetcher
- `create_dictionary(words)` — async batch dictionary creation
- `has_definition(word, wordnet_path)` — extracted from nested function in `main()` to module-level

**Imports**: `asyncio`, `os`, `random`, `from config import WORDNET_PATH`

---

### Item 11: Extract Persistence Layer to Module — DONE

**What was done**: Created `src/persistence.py` (~510 lines) containing all file I/O and settings management.

**Functions moved** (all 9 were already self-contained module-level functions):
- `get_persistent_storage_path()`
- `settings_f_path(settingsfilename, forced=False)`
- `encrypt_data(data, key=42, gridshare=False)`
- `decrypt_data(encrypted, key=42, gridshare=False)`
- `load_settings(filename=None)`
- `save_settings(settings, filename=None)`
- `debounced_save_settings(settings, filename=None, delay=0.5)` — added in Item 16
- `serialize_word_paths(word_path_set)` — added in Item 18
- `deserialize_word_paths(word_data_list)` — added in Item 18
- `serialize_letter_usage(letter_usage)` — added in Item 18
- `deserialize_letter_usage(letter_usage_data)` — added in Item 18
- `save_game_state(game, reset=False, ...)`
- `load_game_state(filename=...)`
- `check_wordlist_update(game)`

**Bug fix**: Added `from urllib.error import HTTPError, URLError` — these were referenced in `check_wordlist_update()` exception handlers but never imported in original `main.py`.

**Imports**: `os`, `json`, `ssl`, `threading`, `urllib.request`, `urllib.error`, `from config import DEFAULT_SETTINGS`

---

### Item 12: Extract Leaderboard to Module — DONE

**What was done**: Created `src/leaderboard.py` (~265 lines) containing API communication and leaderboard logic.

**Moved from module-level**:
- `api_request(params, post_data, url)` — unified API helper
- `get_leaderboard(mode_id, api_key, ranking_type)` — one-liner wrapper
- `LeaderboardManager` class — full class with UUID management, score submission, data scrubbing

**Extracted from nested functions in `main()` (pure logic, no UI deps)**:
- `verify_player(uuid_to_check, expected_nickname)` — already had explicit params
- `submit_word_to_api(word, api_key)` — already had explicit params
- `submit_medals_to_leaderboard(manager)` — added `manager` parameter to replace closure variable
- `submit_score_to_leaderboard(game, manager, force=False)` — added `game`, `manager` parameters

**Call sites updated** (6 total):
- `submit_medals_to_leaderboard()` → `submit_medals_to_leaderboard(manager)` (2 sites)
- `submit_score_to_leaderboard(force=True)` → `submit_score_to_leaderboard(game, manager, force=True)` (3 sites)
- `submit_score_to_leaderboard()` → `submit_score_to_leaderboard(game, manager)` (1 site)

**Imports**: `json`, `os`, `time`, `urllib.request`, `urllib.parse`, `from config import API_KEY, URL_BASE`, `from persistence import get_persistent_storage_path, load_settings, save_settings`

**Dependency chain** (no circular imports): `config` → `game_logic` / `persistence` → `leaderboard` → `main`

---

### Item 13: Batch `page.update()` Calls — DONE

**What was done**: Removed ~10 redundant `page.update()` calls where updates were being triggered multiple times in quick succession without meaningful work between them.

**Changes**:
1. **`on_resize()`**: Removed first `page.update()` before `update_grid()` call (which itself calls `page.update()`), and removed trailing `page.update()` after `big_word_progress_updater(do_proc=True)` (which also calls `page.update()`). Net: 3→1 `page.update()` calls.
2. **`set_container_widths()`**: Removed intermediate `page.update()` before control layout width assignments. Removed redundant `buttonmessagecontainer.update()` and `controls_layout.update()` before `page.update()`. Net: 3→1.
3. **`trigger_animations()`**: Removed per-container `.update()` calls inside animation loop (covered by subsequent `page.update()`). Consolidated opacity update + clear into single `page.update()`.
4. **`close_settings_dialog()` / `close_playstyle_dialog()`**: Reordered to set `dialog.open = False` before `on_resize(None)`, eliminating need for separate `page.update()` after.
5. **`initialize_game()`**: Removed redundant `page.update()` after `on_resize(None)` (which already ends with `page.update()`).
6. **`big_word_progress_updater()`**: Removed `score_visualiser.update()` before `page.update()`.
7. **`hint_now_check()`**: Removed `toggle_button2.update()` before `show_snack()` (which calls `page.update()`).

**Not touched**: Progressive status updates in opt-in handler (intentional UX feedback), dialog close + API call patterns (close needs to be visible before network call), async boundary cases.

---

### Item 15: Add Proper Error Handling — DONE

**What was done**: Replaced all 13 bare `except:` clauses across 3 files with specific exception types.

**Changes by file**:

| File | Line | Was | Now | Context |
|---|---|---|---|---|
| `persistence.py` | 28 | `except:` | `except OSError:` | `os.makedirs()` |
| `persistence.py` | 388 | `except:` | `except (IOError, json.JSONDecodeError, KeyError, TypeError, ValueError):` | `load_game_state` persistent path |
| `persistence.py` | 406 | `except:` | `except (IOError, json.JSONDecodeError, KeyError, TypeError, ValueError):` | `load_game_state` assets path |
| `game_logic.py` | 786 | `except:` | `except (IndexError, TypeError, AttributeError):` | `find_dead_letters()` |
| `main.py` | 518 | `except:` | `except (AttributeError, TypeError, NameError):` | Help overlay resize (`detailed_help` not yet defined on first resize) |
| `main.py` | 1907 | `except:` | `except Exception:` | Grid clipboard export |
| `main.py` | 1925 | `except:` | `except (TypeError, ValueError):` | Report removed words |
| `main.py` | 2011 | `except:` | `except Exception:` | Grid import |
| `main.py` | 2211 | `except:` | `except ZeroDivisionError:` | Percentage calc (100/num2find) |
| `main.py` | 3955 | `except:` | `except (KeyError, TypeError, IndexError):` | Nickname lookup |
| `main.py` | 4670 | `except:` | `except (AttributeError, RuntimeError):` | Animation containers |
| `main.py` | 4752 | `except:` | `except ZeroDivisionError:` | Percentage calc |
| `main.py` | 4917 | `except:` | `except ZeroDivisionError:` | Percentage calc |

---

### Item 16: Reduce `save_settings` Frequency — DONE

**What was done**: Added `debounced_save_settings()` to `persistence.py` using `threading.Timer`. Converted 15 of 17 `save_settings(settings)` calls in `main.py` to use the debounced version.

**Implementation**:
```python
_save_timer = None
_save_lock = threading.Lock()

def debounced_save_settings(settings, filename=None, delay=0.5):
    """Save settings after a delay, canceling any pending save."""
    global _save_timer
    with _save_lock:
        if _save_timer is not None:
            _save_timer.cancel()
        _save_timer = threading.Timer(delay, save_settings, args=(settings,), kwargs={'filename': filename})
        _save_timer.daemon = True
        _save_timer.start()
```

**Debounced (15 calls)**: All UI toggle/slider handlers — page dimensions on resize, default switch handler, animation toggle, visual setting handler factory, min word length slider, restore method dropdown, plural hunting toggle, longest word toggle, undefined filter toggle, searchlight size slider, star size slider, theme toggle, dead letters toggle, show max score toggle.

**Kept immediate (2 calls)**: High score save (line 3914) and medal save (line 4798) — critical game-end data that must persist immediately.

**Performance impact**: Rapid switch toggling or slider dragging triggers at most one `os.fsync()` disk write per 0.5s instead of one per interaction.

---

### Item 18: Extract Serialization Helpers — DONE

**What was done**: Added 4 helper functions to `persistence.py` and replaced duplicated serialization code.

**New functions**:
```python
def serialize_word_paths(word_path_set)      # set of (word, path_tuple) → list of [word, path_list]
def deserialize_word_paths(word_data_list)    # list of [word, path_list] → set of (word, path_tuple)
def serialize_letter_usage(letter_usage)      # {(i,j): count} → {"i,j": count}
def deserialize_letter_usage(letter_usage_data)  # {"i,j": count} → {(i,j): count}
```

**Call sites refactored (6 total)**:
- `save_game_state()`: `serialize_word_paths()` and `serialize_letter_usage()` replace inline loops
- `load_game_state()` persistent path: `deserialize_word_paths()` x2 and `deserialize_letter_usage()` replace inline loops
- `load_game_state()` assets path: Same 3 replacements (was copy-pasted code)
- `main.py` game restore: `deserialize_word_paths()` x2 replaces inline loops for found_words and remaining_words

**Lines saved**: ~55 lines of duplicated inline loops removed.

---

### Item 20: Extract Medal/Title Logic to Module — DONE

**What was done**: Created `src/scoring.py` (~147 lines) containing pure medal/title logic with no UI dependencies.

**Functions extracted**:
- `group_medals(medals)` — Groups scores into gold/purple/pink categories by threshold
- `filter_valid_medals(medals)` — Filters to valid score ranges
- `is_between(value, range_tuple)` — Range check helper
- `calculate_titles(medals, nickname=None)` — Full title calculation (rank, prestige, peerage, role)
- `format_title_info(medals, nickname=None)` — Formatted title display string
- `medal_colour(score)` — Determine medal colour from score

**Replaced in main.py**:
- Removed local `is_between()` nested function
- Removed local `calculate_titles()` nested function (~65 lines)
- Removed local `display_title_info()` nested function (~15 lines)
- `deliver_medals()`: Replaced manual filtering + if/elif chain with `filter_valid_medals()` + `medal_colour()`
- `ranking()`: Replaced inline medal grouping with `group_medals()`
- `add_medal()`: Replaced inline filtering with `filter_valid_medals()`
- Title display: `display_title_info(all_medals)` → `format_title_info(all_medals, get_nickname())`
- Added `get_nickname()` helper to extract nickname from closure-bound `manager.settings`

**Not touched**: Medal counting in `get_player_stats_and_medals()` — counts from API response dicts (different pattern than score-based grouping).

**Imports in scoring.py**: `random`, `from config import (GOLD_MEDAL, PURPLE_MEDAL, PINK_MEDAL, MEDAL_POINTS, RANK_TITLES, PRESTIGE_TITLES, PEERAGE_TITLES, ROLE_TITLES, NAMELIST)`

**Dependency chain** (no circular imports): `config` → `scoring` / `game_logic` / `persistence` → `leaderboard` → `main`

---

## Architecture Notes

- **Seven source files**: `src/main.py` (UI + app orchestration, ~5,800 lines), `src/config.py` (constants, ~370 lines), `src/game_logic.py` (game logic, ~865 lines), `src/persistence.py` (file I/O + serialization, ~510 lines), `src/leaderboard.py` (API/leaderboard, ~265 lines), `src/scoring.py` (medals/titles, ~147 lines), `src/ui_helpers.py` (pure UI utilities, ~160 lines)
- **Dependency chain**: `config` → `scoring` / `game_logic` / `persistence` / `ui_helpers` → `leaderboard` → `main` (no circular imports)
- **Nested functions in `main()`**: Many UI-coupled functions remain nested inside `async def main(page)`. They access `game`, `page`, `manager`, `grid_view`, settings, and many UI widgets via closure. The 9 pure utility functions have been extracted to `ui_helpers.py`.
- **Settings**: Real Python booleans with backward-compatible migration from string booleans in `_migrate_string_bools()`.
- **Landscape UI**: Dual-container approach (portrait + landscape copies) with `sync_found_words()` and `set_word_list_content()` helpers to keep them synchronized.
- **No tests**: Manual testing only. Run the app and exercise features.
- **Flet build**: `pyproject.toml` sets `[tool.flet.app] path = "src"`. All modules in `src/` are automatically included.

## All 20 Items Complete

All improvements from the technical assessment have been implemented.

---

## Post-Assessment Features

### Controller / Gamepad Support — DONE

**What was added** (all changes in `src/main.py`):

**State** (line ~583): `controller_cursor = {"active": False, "row": 1, "col": 1}` dict in `main()`.

**Visual cursor**: `create_letter_tile` gains `is_cursor=False, cursor_valid=False` params. Cursor tile gets a 3 px border — **cyan** when on a valid next tile (adjacent, not already selected), **white** otherwise. Overrides the normal 1 px grey border.

**`update_grid`** gains `cursor_position=None`. Precomputes `cursor_valid_set` (all tiles if path empty; adjacent unselected tiles if path started) and passes `is_cursor`/`cursor_valid` per tile.

**`refresh_cursor()`**: Redraws the grid with the cursor overlaid, computing `valid_next` from the current path tail.

**`select_cursor_tile()`**: Full tile-selection logic (mirrors `tile_clicked`) — handles wordcomplete reset, Qu expansion, alt-path recalculation.

**`on_controller_key(e)`** registered to `page.on_keyboard_event`.

**Button mapping (Windows/Linux — map controller buttons via Joy2Key/reWASD/Steam Input):**

| Key | Suggested controller button | Action |
|-----|---------------------------|--------|
| Arrow keys | D-pad | Move cursor (activates controller mode on first press) |
| Enter | A | Select tile at cursor |
| Escape | B | Close dialog / backtrack / deactivate cursor |
| Delete | X | Clear entire selection |
| Space | Y | Submit word |
| F2 | RB (Right Bumper) | Hint (Classic ≥77%) |
| F3 | LB (Left Bumper) | Open/close Settings (idle only) |
| F4 | Start | New Game (idle) / End Game (active) |
| F5 | Back/Select | Open/close Play Style dialog (idle only) |

**Behaviour notes**:
- Arrow keys suppress grid navigation while a dialog is open
- F4 checks `new_game_btn.disabled` / `show_all_btn.disabled` before firing
- Settings / Play Style shortcuts only work when `game.state == False` (mirrors UI buttons which are disabled during active game)
- Controller mode deactivates when B/Escape is pressed with an empty selection path
- Touch interaction is unaffected; cursor hides on any touch-triggered grid render

---

### Steam Deck Landscape Layout Pass — IN PROGRESS / USABLE

**Context**: Linux build did not render correctly on Deck, so current work targets the Windows build running under Proton with a fixed fullscreen landscape layout.

**Current state**:
- The main game column is left-aligned for the Deck layout.
- The right panel is used for the landscape found-words area and is hidden when `scores_pagelet` is visible.
- `scores_pagelet` uses `FALLBACK_WIDTH` / `FALLBACK_HEIGHT` for fullscreen overlay sizing.
- `BIG WORDS` is now nested inside `progress_stack` again rather than as a sibling lane outside the bar.
- The control strip under the score bar can now actually be shifted horizontally; the key blocker was parent centering plus `expand=True`.

**Important implementation notes in `src/main.py`**:
- The actual left/right geometry is controlled primarily by `set_container_widths()` and `on_resize()`.
- The controls strip is `controls_layout`. Its horizontal placement is affected by:
  - the wrapper container inside `main_content`
  - `controls_layout.margin`
  - whether `controls_layout` / `buttonmessagecontainer` use `expand=True`
- The decisive fix for the strip was:
  - wrapper alignment changed from centered to `ft.alignment.center_left`
  - `expand=True` removed from `controls_layout`
  - `expand=True` removed from `buttonmessagecontainer`
- The tuned value currently chosen by the user is:
  - `controls_layout.margin = ft.margin.only(left=-9)`

**What not to assume**:
- Widening the score bar alone does not reliably move the strip if parent alignment is still centering it.
- Moving `BIG WORDS` by changing outer widths is ineffective when the text is not nested in the actual progress bar stack.

**Next-agent guidance**:
- If the Deck layout needs more tuning, start with `controls_layout.margin`, the wrapper alignment around `controls_layout`, and the sizing done in `set_container_widths()`.
- Treat the current state as visually acceptable and avoid broad rework unless the user explicitly wants another pass.

---

### Item 7: Eliminate Duplicate Landscape UI — DONE

**What was done**: Created sync helpers to eliminate manual copy-paste between portrait and landscape UI copies.

**New helper functions** (defined after `right_stuff` creation in `main()`):
- `sync_found_words(text)` — updates both `found_words_display` and `found_words_display2` value and reassigns to their containers
- `set_word_list_content(make_controls, **column_kwargs)` — creates `ft.Column` content for both `word_list` and `duplicate_word_list` using a factory function (called twice to produce independent control trees, since Flet controls can only have one parent)
- `_portrait_wl_width()` / `_landscape_wl_width()` — width calculation helpers

**Call sites refactored**:
- 5 `sync_found_words()` sites: `on_input_change`, grid import, `big_word_progress_updater`, `check_word`, game init
- 6 `set_word_list_content()` sites: max score info, blitz timer, rush timer, theme changed word list, loading message, show all words

**Bug fixed**: `found_words_display2.size` was never updated in `on_resize()` font size adjustment — only the portrait version was being resized. Added landscape font size sync.

**Approach**: Kept the dual-container architecture (reparenting Flet widgets is fragile) but eliminated all manual synchronization. Factory pattern handles the Flet single-parent constraint by creating fresh controls for each list.

**Lines saved**: ~120 lines of copy-pasted word list columns and found words updates.

---

### Item 8: Convert String Booleans to Real Booleans — DONE

**What was done**: Converted all `"true"`/`"false"` string booleans in settings to real Python `True`/`False`, with backward-compatible migration.

**Changes**:
1. `config.py`: `DEFAULT_SETTINGS` values changed from `"true"`/`"false"` strings to `True`/`False`. Added `BOOLEAN_SETTINGS_KEYS` set identifying all 11 boolean setting keys.
2. `persistence.py`: Added `_migrate_string_bools(settings)` function that converts any remaining string booleans on load. Called in all 3 return paths of `load_settings()`. Auto-saves after migration.
3. `main.py`: ~28 comparison sites converted: `== "true"` → direct bool, `"true" if x else "false"` → `bool(x)`, etc. Kept `e.data == "true"` (Flet event data is always string).
4. `leaderboard.py`: 3 sites converted: `"false"` → `False`, `!= "true"` → `not ...get(...)`.

---

### Item 14: Extract UI Builders to Module — DONE

**What was done**: Created `src/ui_helpers.py` (~160 lines) containing 9 pure utility functions extracted from nested functions in `main()`.

**Functions extracted** (all have zero closure dependencies):
- `create_container()` — consistent container styling wrapper
- `create_switch_with_label()` — switch + label + column builder
- `create_icon_button()` — icon button with consistent styling
- `adjust_theme_shade()` — hex color lightening/darkening
- `get_adjacent_positions()` — grid adjacency calculator (8-directional)
- `word_to_circles()` — vowel/consonant circle notation
- `case_insensitive_replace()` — case-insensitive text replacement with singular/plural
- `close_snack()` — snackbar cleanup utility
- `filter_found_words()` — prefix-based word filtering

**Not extracted** (too tightly coupled to closures): `create_letter_tile()`, `update_grid()`, `format_word_columns()`, `on_resize()`, `set_container_widths()`, `check_word()`, and ~70 other nested functions that reference `game`, `page`, `settings`, and multiple UI widgets through closure.

**Imports**: `flet as ft`, `from config import VOWELS`

---

### Item 17: Pre-build WordNet Index — DONE

**What was done**: Replaced linear file scanning in `lookup_wordnet()` and `has_definition()` with a pre-built in-memory dictionary index.

**Changes in `game_logic.py`**:
- `_build_wordnet_index(wordnet_path)` — reads all WordNet index files once, builds `{word: [(pos, [offsets])]}` dict
- `_get_wordnet_index(wordnet_path)` — lazy singleton that builds on first call
- `has_definition(word, wordnet_path)` — now just `word in _get_wordnet_index(wordnet_path)` (O(1))
- `lookup_wordnet(word, wordnet_path)` — uses index for O(1) word lookup, then seeks directly to data file offsets

**Performance**: Eliminates repeated linear scans of ~155k-line index files. First call builds the index (one-time cost), all subsequent lookups are O(1) dict access.

---

### Item 19: Normalise Naming Conventions — DONE

**What was done**: Fixed typos and converted camelCase/abbreviated names to snake_case across all source files.

**Renames (12 total)**:
| Old | New | Type | Files |
|---|---|---|---|
| `GRADIANT_MAP` | `GRADIENT_MAP` | Typo | config.py, main.py |
| `Seachlight` | `Searchlight` | Typo (UI text) | main.py |
| `scorebub_switch*` | `score_bubble_switch*` | Abbreviation | main.py |
| `gm_changed` | `game_mode_changed` | Abbreviation | main.py |
| `gm_switch` | `game_mode_switch` | Abbreviation | main.py |
| `bigwordthresh` | `big_word_threshold` | camelCase | game_logic.py, main.py |
| `largecount` | `large_word_count` | camelCase | game_logic.py, main.py |
| `bigfound` | `big_found` | camelCase | main.py |
| `bigfindprogress` | `big_find_progress` | camelCase | main.py |
| `numfound` | `num_found` | camelCase | main.py |
| `num2find` | `num_to_find` | Shorthand | main.py |
| `optinstatus` | `opt_in_status` | camelCase | main.py |

**Not renamed** (too risky): `wordcomplete` (serialized in JSON save files — would need migration), `gridstates`/`playtext` (257+ occurrences, high churn for cosmetic change).
---

### Agent Notes: Landscape RHS + Background Logo

**RHS layout fix**:
- The landscape RHS is no longer two separately positioned `Stack` children.
- `duplicate_found_words_container` and `duplicate_word_list` now sit inside a single `right_stuff` column in `src/main.py`.
- The original bug was caused by absolute positioning plus hard-coded height math pushing the lower stats box off-screen.

**Background logo placement**:
- `logodown.png` is mounted as the first/background child in the main `Stack`.
- The visually correct x-position for this screen was found empirically.
- Current horizontal position is controlled by `_logo_left` in `src/main.py` and is intentionally set to `450`.
- Keep the logo on the first stack layer unless the user explicitly asks for a different z-order.

**Practical note for future edits**:
- For this screen, the reliable rule was: put the image on the first stack layer, then tune `_logo_left` by eye.
- Reintroducing nested centering rows/spacers or changing stack order caused unnecessary confusion during debugging.

**Windows config path note**:
- Persistence uses `FLET_APP_STORAGE_DATA` with fallback to `assets` (`src/persistence.py`).
- For the built Windows app, the most likely live config path is `C:\\Users\\brave\\AppData\\Roaming\\gubbins_inc\\Wordiculum\\`.

---

## Maze Mode — COMPLETE (branch: feature/maze-mode)

**Branch**: `feature/maze-mode` | **Worktree**: `.worktrees/feature-maze-mode/` | **Commits**: 15

**What was built**: Full Maze game mode. Player navigates a 12×6 letter grid by spelling valid words, moving from a start edge tile to an exit edge tile in the fewest turns.

### Files changed from master

| File | Change |
|------|--------|
| `src/maze_logic.py` | **New** (~290 lines) — MazeGame class |
| `src/main.py` | +~750 lines — maze_state, create_maze_tile, update_maze_grid, maze_pagelet, new_maze_game, check_maze_move, show_maze_win, handle_maze_keyboard, open/close helpers |
| `src/config.py` | +8 lines — 7 MAZE_* constants, Maze added to MODE_NAMES |
| `src/ui_helpers.py` | +2 lines — `grid_height` param added to `get_adjacent_positions` |

### Key design points

- **MazeGame** receives the existing `Trie` and `full_dict` from `WordiculumGame` — no double word-list loading.
- **Move generation**: lazy-cached DFS from current tile with trie prefix pruning and `MAZE_MAX_WORD_LENGTH=8` depth cap. Results stored in `_move_cache`.
- **Two-phase startup**: Phase 1 BFS checks reachability (regenerates grid if exit unreachable). Phase 2 BFS finds optimal solution in background thread; "Best: —" fills in once complete.
- **Invalid word**: costs 1 turn but player does not move.
- **Win**: detected when player lands on exit tile; medal awarded based on turns over optimal.
- **Retreat move**: player can move backwards along a valid word path.
- **Dead-end detection**: warns player if no valid moves exist from current tile.
- **Solution step-through**: win dialog offers "Show Solution" — steps through the BFS-optimal path one word at a time (start=blue, path=amber, end=green).
- **Restart**: resets to start tile on same grid. Shuffle generates a new map.
- **Entry point**: `radiogroup_changed` → `open_maze_pagelet`. `on_controller_key` guarded by `maze_pagelet.visible`.
- **`game.settings.playstyle`** is NOT modified by maze mode — classic game state is fully preserved.

### Plan document
`docs/superpowers/plans/2026-04-03-maze-mode.md` — all tasks complete.
