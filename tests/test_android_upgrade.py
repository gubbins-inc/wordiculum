"""Offline regressions using the real bundled dictionary and production render functions."""
from __future__ import annotations

import ast
import asyncio
import hashlib
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
import sys
sys.path.insert(0, str(ROOT / "src"))
import flet as ft
import config
import game_logic as logic
import persistence
import ui_helpers


def source_functions(game):
    tree = ast.parse((ROOT / "src/main.py").read_text(encoding="utf-8"))
    main = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "main")
    nodes = [n for n in main.body if isinstance(n, ast.FunctionDef)
             and n.name in {"create_letter_tile", "update_grid"}]
    nodes.append(next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "TileAnimations"))
    nodes.append(next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "wait_for_dimensions"))
    namespace = dict(vars(config), ft=ft, game=game, asyncio=asyncio,
                     get_adjacent_positions=ui_helpers.get_adjacent_positions,
                     page=SimpleNamespace(theme_mode=ft.ThemeMode.DARK, update=lambda: None))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "production-render-functions", "exec"), namespace)
    namespace["tile_animations"] = namespace["TileAnimations"]()
    return namespace


class AndroidUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.game = logic.WordiculumGame()
        self.game.settings.test_grid = True
        self.game.settings.test_grid_version = 1
        self.game.gridstates.grid, self.game.gridstates.dice_grid = self.game.generate_new_grid()
        self.game.gridstates.grid2 = self.game.create_q_grid(self.game.gridstates.grid)
        self.game.gridstates.letter_tile_dims = [1000, 1.3]
        self.game.initialize_game()
        self.namespace = source_functions(self.game)
        self.view = ft.Column()

    def draw(self, **kwargs):
        self.namespace["update_grid"](self.view, self.game.gridstates.grid,
                                      self.game.gridstates.dice_grid, **kwargs)

    def test_wordlist_and_grid_match_actual_previous_android_apk(self):
        words = sorted({word for word, _ in self.game.words.all_words})
        self.assertEqual(len(self.game.full_dict), 61360)
        self.assertEqual(len(words), 358)
        self.assertEqual(hashlib.sha256(json.dumps(words).encode()).hexdigest(),
                         "647715387cc2141270f05d6a36efbcc0529473639cda32e645889cf10ff2e264")
        self.assertEqual(hashlib.sha256((config.ASSETS_DIR / "wordlist.txt").read_bytes()).hexdigest(),
                         "76347f013abaab390a1ec33b06dfd40873ca17c5c207957d438578d887ca6d51")

    def screenshot_game(self):
        data = json.loads((ROOT / "tests/fixtures/code32-user-board.json").read_text())
        game = logic.WordiculumGame()
        game.gridstates.grid = data["grid"]
        game.gridstates.grid2 = game.create_q_grid(data["grid"])
        game.gridstates.dice_grid = data["dice_grid"]
        game.settings.word_length_min = data["word_length_min"]
        game.settings.remove_undefined = config.DEFAULT_SETTINGS["undefined_filter"]
        game.initialize_game()
        raw, _ = game.find_all_words(game.gridstates.grid, game.full_dict)
        paths = {word: next(path for w, path in sorted(raw) if w == word)
                 for word in data["found"] + data["remaining"]}
        game.words.found_words = {(word, paths[word]) for word in data["found"]}
        game.words.remaining_words = {(word, paths[word]) for word in data["remaining"]}
        game.scores.total_score = data["score"]
        game.words.letter_usage = {(r, c): data["visible_usage"].get(f"{r},{c}", 0)
                                   for r in range(4) for c in range(4)}
        return game, data

    def test_reported_board_and_all_reported_paths_match_original_android(self):
        game, data = self.screenshot_game()
        words = {word for word, _ in game.words.all_words}
        self.assertEqual(len(words), data["legacy_total_words"])
        self.assertEqual(sum(map(len, words)), data["legacy_total_score"])
        self.assertTrue({"feet", "to", "wove"} <= words)
        raw, _ = game.find_all_words(game.gridstates.grid, game.full_dict)
        die_paths = lambda word: {tuple(game.gridstates.dice_grid[r][c] for r, c in path)
                                 for found, path in raw if found == word}
        self.assertEqual(die_paths("feet"), {(14, 1, 9, 8), (14, 9, 1, 3)})
        self.assertIn((3, 4), die_paths("to"))
        self.assertIn((13, 6, 5, 1), die_paths("wove"))

    def test_code32_restore_recovers_missing_words_without_resetting_progress(self):
        game, data = self.screenshot_game()
        saved_remaining = game.words.remaining_words
        saved_found = game.words.found_words.copy()
        saved_usage = game.words.letter_usage.copy()
        game.initialize_game(is_restore=True)
        asyncio.run(game.post_initialize())
        self.assertIs(game.words.remaining_words, saved_remaining)
        self.assertEqual(game.scores.total_score, 41)
        self.assertEqual(game.words.found_words, saved_found)
        self.assertEqual(game.words.letter_usage, saved_usage)
        remaining = {word for word, _ in game.words.remaining_words}
        self.assertTrue({"feet", "to", "wove"} <= remaining)
        self.assertEqual(remaining, {word for word, _ in game.words.all_words} - set(data["found"]))
        self.assertEqual(game.words.position_counts,
                         {pos: sum(pos in path for _, path in game.words.remaining_words)
                          for pos in saved_usage})

    def test_unchanged_grid_constructs_no_new_tiles(self):
        self.draw()
        rows = tuple(self.view.controls)
        tiles = tuple(tile for row in rows for tile in row.controls)
        with patch.dict(self.namespace, create_letter_tile=lambda *a, **k: self.fail("unchanged tile reconstructed")):
            self.draw()
        self.assertTrue(all(a is b for a, b in zip(rows, self.view.controls)))
        self.assertTrue(all(a is b for a, b in zip(tiles, [t for r in self.view.controls for t in r.controls])))

    def test_selection_updates_one_tile_and_retains_native_identity(self):
        self.draw()
        tile = self.view.controls[0].controls[0]
        original = self.namespace["create_letter_tile"]
        calls = []
        def counted(*args, **kwargs):
            calls.append((kwargs["i"], kwargs["j"]))
            return original(*args, **kwargs)
        with patch.dict(self.namespace, create_letter_tile=counted):
            self.draw(selected_positions=[(0, 0)])
        self.assertEqual(calls, [(0, 0)])
        self.assertIs(tile, self.view.controls[0].controls[0])
        self.assertEqual(tile.bgcolor, ft.Colors.ORANGE)

    def test_usage_and_dead_shape_invalidate_cached_tile(self):
        self.game.settings.dead_reveal = True
        self.draw()
        tile = self.view.controls[0].controls[0]
        self.game.words.position_counts[(0, 0)] = 1
        self.game.words.letter_usage[(0, 0)] = 7
        self.draw(selected_positions=[(0, 0)])
        self.assertEqual(tile.border_radius.top_left, tile.width / 2)
        self.assertEqual(tile.border_radius.bottom_right, tile.width / 2)
        self.assertEqual(tile.border_radius.bottom_left, tile.width / 6)
        bubble = tile.content.controls[1]
        self.assertEqual(bubble.content.content.value, "7")
        self.game.words.dead_positions.add((0, 0))
        self.game.words.position_counts[(0, 0)] = 0
        self.draw()
        self.assertEqual(tile.border_radius.bottom_left, tile.width / 2)
        self.assertEqual(tile.bgcolor, ft.Colors.INVERSE_SURFACE)

    def test_theme_settings_dimensions_and_dice_change_are_not_cached_stale(self):
        self.draw()
        tile = self.view.controls[0].controls[0]
        self.namespace["page"].theme_mode = ft.ThemeMode.LIGHT
        self.game.gridstates.letter_tile_dims = [900, 1.3]
        self.game.gridstates.dice_grid[0][0] = 16
        self.game.settings.show_dice_nums = False
        self.game.settings.do_animations = False
        self.draw()
        tile = self.view.controls[0].controls[0]  # Actual rendered replacement aborts a running tween.
        self.assertEqual(tile.bgcolor, ft.Colors.BLUE_100)
        self.assertEqual(tile.width, int(round(900 / 16) * 1.3))
        self.assertEqual(tile.animate.duration, 0)  # Explicitly stops retained native tweens.
        self.assertIsNone(tile.content.controls[0].controls[1].content)

    def test_path_markers_remain_available_on_repeated_animation_frames(self):
        path = [(0, 0), (0, 1)]
        for _ in range(2):
            self.namespace["tile_animations"].arrow_containers.clear()
            self.draw(path=path, highlighted_positions=set(path))
            self.assertIn("arrow_0_0", self.namespace["tile_animations"].arrow_containers)
            self.assertIsNotNone(self.namespace["tile_animations"].first_letter_container)
            self.assertIsNotNone(self.namespace["tile_animations"].end_marker_container)

    def test_empty_grid_filtering_returns_instead_of_waiting_forever(self):
        self.game.words.all_words.clear()
        result = asyncio.run(asyncio.wait_for(self.game.post_initialize(), timeout=0.25))
        self.assertEqual(result, (None, None))

    def test_dictionary_batch_is_off_event_loop_and_reuses_loaded_definitions(self):
        caller = threading.get_ident()
        threads = []
        def slow(word):
            threads.append(threading.get_ident())
            time.sleep(0.03)
            return [word] * 5
        async def exercise():
            with patch.object(logic, "_fetch_definition", slow):
                task = asyncio.create_task(logic.create_dictionary([("cat", ()), ("dog", ())], {"cat": ["cached"] * 5}))
                await asyncio.sleep(0.005)
                self.assertFalse(task.done())
                return await task
        result = asyncio.run(exercise())
        self.assertEqual(result["cat"], ["cached"] * 5)
        self.assertEqual(result["dog"], ["dog"] * 5)
        self.assertEqual(len(threads), 1)
        self.assertNotEqual(threads[0], caller)

    def test_current_screen_dimensions_override_larger_saved_dimensions(self):
        namespace = self.namespace
        namespace["load_settings"] = lambda: {"page_dims": [900, 1600]}
        saved = []
        namespace["debounced_save_settings"] = saved.append
        result = asyncio.run(namespace["wait_for_dimensions"](SimpleNamespace(width=390, height=844)))
        self.assertEqual(result, (390, 844))
        self.assertEqual(saved[-1]["page_dims"], [390, 844])

    def test_existing_save_format_and_backup_markers_round_trip(self):
        word = next(iter(self.game.words.all_words))
        self.game.words.found_words.add(word)
        self.game.words.remaining_words.remove(word)
        self.game.words.letter_usage[(0, 0)] = 5
        self.game.scores.total_score = len(word[0])
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            with patch.dict(os.environ, FLET_APP_STORAGE_DATA=tmp):
                path = str(Path(tmp) / "game_state.json")
                self.assertTrue(persistence.save_game_state(self.game, filename=path))
                raw = Path(path).read_text()
                backup = persistence.encrypt_data(raw)
                self.assertTrue(backup.startswith("<<WORDICULUM_BACKUP>>"))
                self.assertEqual(persistence.decrypt_data(backup), raw)
                loaded = persistence.load_game_state(filename=path)
                self.assertEqual(loaded["found_words"], self.game.words.found_words)
                self.assertEqual(loaded["remaining_words"], self.game.words.remaining_words)
                self.assertEqual(loaded["letter_usage"][(0, 0)], 5)
                self.assertEqual(loaded["dice_grid"], self.game.gridstates.dice_grid)
                self.assertEqual(loaded["total_score"], self.game.scores.total_score)

    def test_initialization_finishes_before_filtering_and_input_readiness(self):
        tree = ast.parse((ROOT / "src/main.py").read_text(encoding="utf-8"))
        new_game = next(n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == "new_game")
        waits = [n.lineno for n in ast.walk(new_game) if isinstance(n, ast.Await)
                 and isinstance(n.value, ast.Name) and n.value.id == "init_task"]
        filters = [n.lineno for n in ast.walk(new_game) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute) and n.func.attr == "post_initialize"]
        self.assertTrue(waits and filters)
        self.assertLess(min(waits), min(filters))

    def test_wordlist_network_preserves_https_verification_and_packaged_assets(self):
        response = SimpleNamespace(headers={"Last-Modified": "test-version"}, read=lambda: b"cat\ndog\n")
        from contextlib import nullcontext
        calls = []
        def opened(request, **kwargs):
            calls.append(kwargs)
            return nullcontext(response)
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            with patch.dict(os.environ, FLET_APP_STORAGE_DATA=tmp), patch.object(persistence, "urlopen", opened):
                updated, _ = persistence.check_wordlist_update(self.game)
                self.assertTrue(updated)
                self.assertEqual((Path(tmp) / "wordlist.txt").read_text(), "cat\ndog\n")
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertTrue(call["context"].check_hostname)
            self.assertEqual(call["context"].verify_mode, __import__("ssl").CERT_REQUIRED)
            self.assertGreater(call["timeout"], 0)


if __name__ == "__main__":
    unittest.main()
