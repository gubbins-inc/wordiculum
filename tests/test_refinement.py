"""Focused source-level UI/motion checks; not Android rendering/frame-rate acceptance."""
import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import flet as ft
from test_flet_compatibility import production_functions, source_tree
import ui_helpers


class RefinementTests(unittest.TestCase):
    def bar_probe(self, animated, mode, start, end):
        game = SimpleNamespace(settings=SimpleNamespace(do_animations=animated, playstyle=mode))
        values = []
        bar = SimpleNamespace(value=start)
        bar.update = lambda: values.append(bar.value)
        sleep = AsyncMock()
        namespace = production_functions({"smooth_progress"}, {"game": game, "asyncio": asyncio})
        with patch("asyncio.sleep", sleep):
            asyncio.run(namespace["smooth_progress"](bar, start, end))
        return values, sleep

    def test_animation_off_and_timed_modes_have_one_update_without_waiting(self):
        for animated, mode in ((False, 0), (True, 1), (True, 2)):
            with self.subTest(animated=animated, mode=mode):
                values, sleep = self.bar_probe(animated, mode, 0.2, 0.21)
                self.assertEqual(values, [0.21])
                sleep.assert_not_awaited()

    def test_classic_feedback_is_bounded_and_hits_exact_target(self):
        for start, end in ((0, 1), (0.2, 0.21), (1, 0), (0.4, 0.4)):
            with self.subTest(start=start, end=end):
                values, sleep = self.bar_probe(True, 0, start, end)
                self.assertEqual(values[-1], end)
                self.assertLessEqual(len(values), 4)
                self.assertLessEqual(sum(call.args[0] for call in sleep.await_args_list), 0.12)
                self.assertTrue(all(min(start, end) <= value <= max(start, end) for value in values))
                self.assertEqual(values, sorted(values, reverse=start > end))

    def test_clear_and_undo_use_shared48_pixel_targets(self):
        button = ui_helpers.create_icon_button(ft.Icons.UNDO, "Undo", lambda e: None)
        self.assertEqual((button.width, button.height), (48, 48))
        self.assertEqual(button.tooltip, "Undo")
        self.assertEqual(button.icon_color, ft.Colors.ON_SURFACE_VARIANT)

    def test_changed_controls_have_explicit_supported_touch_sizes(self):
        main = next(n for n in source_tree().body if isinstance(n, ast.AsyncFunctionDef) and n.name == "main")
        names = {"submit_btn", "toggle_button", "toggle_button2", "expand_icon", "leaderboard_icon"}
        nodes = [n for n in main.body if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)]
        namespace = {"ft": ft, "sidebar": SimpleNamespace(visible=False), "toggle_expand": lambda e: None}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "production-ui-controls", "exec"), namespace)
        for name in names:
            with self.subTest(control=name):
                button = namespace[name]
                self.assertEqual(button.height, 48)
                if name != "submit_btn":
                    self.assertEqual(button.width, 48)
                    self.assertIsNone(button.scale)
                    self.assertTrue(button.tooltip)
        self.assertEqual(namespace["submit_btn"].bgcolor, ft.Colors.PRIMARY)
        self.assertEqual(namespace["submit_btn"].color, ft.Colors.ON_PRIMARY)


if __name__ == "__main__":
    unittest.main()
