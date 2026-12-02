"""Production opt-in handler with real Flet controls/local persistence; NO live registrations."""
import ast
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace as NS
import tempfile
import unittest
from unittest.mock import Mock, patch
import flet as ft
from config import DEFAULT_SETTINGS
from leaderboard import LeaderboardManager
import persistence
from test_flet_compatibility import production_functions


class LeaderboardOptInTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.manager = LeaderboardManager.__new__(LeaderboardManager)
        self.manager.settings_file_persistent = str(Path(self.temp.name) / 'settings.json')
        self.manager.settings = deepcopy(DEFAULT_SETTINGS)
        self.manager.settings.update(uuid='SYNTHETIC-EXISTING', nickname='Synthetic QA',
                                     medals=[90] * 9, high_score=[350, 210, 120])
        # Explicit simulated response at the server boundary; never call the live API.
        self.manager.get_unique_uuid = Mock(return_value='SYNTHETIC-NEW')
        # Execute the actual main-scope manager binding against this isolated manager.
        source = ast.parse((Path(__file__).resolve().parents[1] / 'src/main.py').read_text(encoding='utf-8'))
        main = next(n for n in source.body if isinstance(n, ast.AsyncFunctionDef) and n.name == 'main')
        start = next(i for i, n in enumerate(main.body) if isinstance(n, ast.Assign)
                     and any(isinstance(t, ast.Name) and t.id == 'manager' for t in n.targets))
        end = next(i for i in range(start + 1, len(main.body)) if isinstance(main.body[i], ast.Assign)
                   and any(isinstance(t, ast.Name) and t.id == 'playtext' for t in main.body[i].targets))
        self.shared_settings = deepcopy(self.manager.settings)
        init = {'LeaderboardManager': lambda: self.manager, 'settings': self.shared_settings}
        exec(compile(ast.Module(body=main.body[start:end], type_ignores=[]), 'production-settings-binding', 'exec'), init)
        self.api_guard = patch('leaderboard.api_request', side_effect=AssertionError('Live API forbidden'))
        self.api_guard.start()
        self.switch = ft.Switch(value=False)
        self.consent = ft.Checkbox(value=True)
        self.status = ft.Text()
        self.page = NS(update=Mock(), run_task=Mock())
        self.ns = production_functions({'handle_opt_in_change'}, {
            'manager': self.manager, 'page': self.page,
            'opt_in_switch': self.switch, 'consent_box': self.consent,
            'status_text': self.status, 'status_text2': ft.Text(),
            'delete_button': ft.Button(), 'nickname_field': ft.TextField(),
            'nickname_submit': ft.Button(), 'nicknamecontainer': ft.Container(),
            'update_settings_display': Mock(),
        })

    def tearDown(self):
        self.api_guard.stop()
        self.temp.cleanup()

    def toggle(self, value, data=None):
        self.switch.value = value
        before = deepcopy((self.manager.settings['medals'], self.manager.settings['high_score']))
        self.ns['handle_opt_in_change'](NS(control=self.switch, data=data))
        saved = persistence.load_settings(self.manager.settings_file_persistent)
        self.assertEqual(saved['leaderboardoptin'], self.switch.value)
        self.assertEqual((saved['medals'], saved['high_score']), before)
        return saved

    def test_other_preference_save_cannot_erase_opt_in_or_identity(self):
        self.assertIs(self.manager.settings, self.shared_settings)
        self.toggle(True, True)
        self.shared_settings['do_animations'] = False
        persistence.save_settings(self.shared_settings, self.manager.settings_file_persistent)
        saved = persistence.load_settings(self.manager.settings_file_persistent)
        self.assertTrue(saved['leaderboardoptin'])
        self.assertEqual(saved['uuid'], 'SYNTHETIC-EXISTING')
        self.assertEqual(saved['medals'], [90] * 9)
        self.assertEqual(saved['high_score'], [350, 210, 120])
        # Refresh must update in place too, rather than break the binding.
        source = ast.parse((Path(__file__).resolve().parents[1] / 'src/main.py').read_text(encoding='utf-8'))
        refresh = next(n for n in ast.walk(source) if isinstance(n, ast.FunctionDef) and n.name == 'refresh_scores')
        self.assertFalse(any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Attribute)
                            and t.attr == 'settings' and isinstance(t.value, ast.Name)
                            and t.value.id == 'manager' for t in n.targets) for n in ast.walk(refresh)))

    def test_real_boolean_event_with_consent_stays_on_and_persists(self):
        saved = self.toggle(True, True)
        self.assertTrue(self.switch.value)
        self.assertTrue(saved['leaderboardoptin'])
        self.assertEqual(saved['uuid'], 'SYNTHETIC-EXISTING')
        self.manager.get_unique_uuid.assert_not_called()

    def test_no_event_payload_uses_current_switch_value(self):
        self.assertTrue(self.toggle(True, None)['leaderboardoptin'])

    def test_event_data_cannot_override_current_boolean_control(self):
        self.assertTrue(self.toggle(True, 'false')['leaderboardoptin'])
        self.assertFalse(self.toggle(False, 'true')['leaderboardoptin'])

    def test_missing_consent_stays_off_with_clear_instruction_and_no_registration(self):
        self.consent.value = False
        self.manager.settings['uuid'] = None
        self.assertFalse(self.toggle(True, True)['leaderboardoptin'])
        self.assertIn('I consent', self.status.value)
        self.manager.get_unique_uuid.assert_not_called()

    def test_failed_registration_is_off_in_ui_and_saved_settings(self):
        self.manager.settings.update(uuid=None, nickname=None)
        self.manager.get_unique_uuid.return_value = None
        saved = self.toggle(True, True)
        self.assertFalse(saved['leaderboardoptin'])
        self.assertIsNone(saved['uuid'])
        self.assertIn('Failed to generate UUID', self.status.value)
        self.manager.get_unique_uuid.assert_called_once()

    def test_simulated_success_preserves_progress_and_exposes_nickname_entry(self):
        self.manager.settings.update(uuid=None, nickname=None)
        saved = self.toggle(True, True)
        self.assertTrue(saved['leaderboardoptin'])
        self.assertEqual(saved['uuid'], 'SYNTHETIC-NEW')
        self.assertTrue(self.ns['nickname_field'].visible)
        self.assertTrue(self.ns['nickname_submit'].visible)
        self.manager.get_unique_uuid.assert_called_once()

    def test_opt_out_and_repeat_toggles_preserve_existing_identity_and_history(self):
        for value in (True, False, True, False):
            saved = self.toggle(value, value)
            self.assertEqual(saved['uuid'], 'SYNTHETIC-EXISTING')
            self.assertEqual(saved['nickname'], 'Synthetic QA')
        self.manager.get_unique_uuid.assert_not_called()


if __name__ == '__main__':
    unittest.main()
