"""Actual renderer/setting-handler lifetime regressions; mounted word journey retained separately."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
import flet as ft
from config import DEFAULT_SETTINGS
from game_logic import WordiculumGame
import persistence
from test_android_upgrade import source_functions
from test_flet_compatibility import production_functions


class AnimationSettingsLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.settings_file = Path(self.temp.name) / 'settings.json'
        self.game = WordiculumGame()
        self.game.settings.test_grid = True
        self.game.settings.test_grid_version = 1
        self.game.gridstates.grid, self.game.gridstates.dice_grid = self.game.generate_new_grid()
        self.game.gridstates.grid2 = self.game.create_q_grid(self.game.gridstates.grid)
        self.game.gridstates.letter_tile_dims = [1000, 1.3]
        self.game.initialize_game()
        self.ns = source_functions(self.game)
        self.view = ft.Column()
        self.settings = deepcopy(DEFAULT_SETTINGS)
        self.ns.update(settings=self.settings, do_anim_label=ft.Text(), grid_view=self.view,
                       debounced_save_settings=lambda values: persistence.save_settings(values, str(self.settings_file)))
        self.ns = production_functions({'animations_change_handler'}, self.ns)
        self.switch = ft.Switch(value=True)
        self.draw()

    def tearDown(self):
        self.temp.cleanup()

    def draw(self, **kw):
        self.ns['update_grid'](self.view, self.game.gridstates.grid, self.game.gridstates.dice_grid, **kw)

    def state(self):
        return deepcopy((self.game.scores.total_score, self.game.words.found_words,
                         self.game.words.remaining_words, self.game.words.letter_usage))

    def toggle(self, value):
        before = self.state()
        self.switch.value = value
        self.ns['animations_change_handler'](NS(control=self.switch))
        self.assertEqual(self.state(), before)
        self.assertEqual(self.game.settings.do_animations, value)
        self.assertEqual(self.settings['do_animations'], value)
        self.assertEqual(persistence.load_settings(str(self.settings_file))['do_animations'], value)

    def test_before_submission_and_settings_reentry_toggle_and_persist(self):
        for value in (False, True, False, True):
            self.toggle(value)
        self.assertEqual(self.game.scores.total_score, 0)

    def test_path_free_redraw_releases_previous_marker_references(self):
        path = [(0, 0), (0, 1), (1, 1)]
        self.draw(path=path, highlighted_start=(0, 0), highlighted_positions=path)
        registry = self.ns['tile_animations']
        self.assertIsNotNone(registry.first_letter_container)
        self.assertIsNotNone(registry.end_marker_container)
        old_start = registry.first_letter_container
        self.draw()
        self.assertEqual(registry.arrow_containers, {})
        self.assertIsNone(registry.first_letter_container)
        self.assertIsNone(registry.end_marker_container)
        with self.assertRaises(RuntimeError):
            _ = old_start.page  # Real SDK behaviour, not a fabricated .page stub.
        self.toggle(False)
        self.toggle(True)

    def test_further_legal_word_paths_then_repeated_settings_toggles_preserve_progress(self):
        # Full mounted actual check_word callbacks are additionally exercised by animation_host.py.
        for word, path in sorted(self.game.words.all_words)[:2]:
            self.assertEqual(''.join(self.game.gridstates.grid[r][c] for r, c in path), word)
            self.draw(path=path, highlighted_start=path[0], highlighted_positions=path)
            self.game.words.found_words.add((word, path))
            self.game.update_remaining_words((word, path))
            self.game.scores.total_score += len(word)
            self.draw()
            for value in (False, True, False):
                self.toggle(value)
        self.assertEqual(len(self.game.words.found_words), 2)


if __name__ == '__main__':
    unittest.main()
