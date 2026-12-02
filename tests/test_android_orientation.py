"""Exercise the actual Android startup guard; no emulator or player data."""
import ast
import copy
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from test_flet_compatibility import source_tree
import flet as ft


def startup_guard():
    main = next(n for n in source_tree().body
                if isinstance(n, ast.AsyncFunctionDef) and n.name == "main")
    guard = next(n for n in main.body if isinstance(n, ast.If)
                 and any(isinstance(x, ast.Attribute) and x.attr == "set_allowed_device_orientations"
                         for x in ast.walk(n)))
    probe = copy.deepcopy(main)
    probe.name = "orientation_startup"
    probe.body = [copy.deepcopy(guard)]
    namespace = {"ft": ft}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[probe], type_ignores=[])),
                 "production-android-orientation", "exec"), namespace)
    return main, guard, namespace["orientation_startup"]


class AndroidPortraitTests(unittest.IsolatedAsyncioTestCase):
    async def test_actual_android_startup_requests_upright_portrait_only(self):
        _, _, run = startup_guard()
        page = SimpleNamespace(platform=ft.PagePlatform.ANDROID, web=False,
                               set_allowed_device_orientations=AsyncMock())
        await run(page)
        page.set_allowed_device_orientations.assert_awaited_once_with(
            [ft.DeviceOrientation.PORTRAIT_UP])

    async def test_web_desktop_and_other_platforms_are_unchanged(self):
        _, _, run = startup_guard()
        for platform, web in ((ft.PagePlatform.ANDROID, True),
                              (ft.PagePlatform.WINDOWS, False),
                              (ft.PagePlatform.LINUX, False),
                              (ft.PagePlatform.MACOS, False),
                              (ft.PagePlatform.IOS, False), (None, False)):
            with self.subTest(platform=platform, web=web):
                page = SimpleNamespace(platform=platform, web=web,
                                       set_allowed_device_orientations=AsyncMock())
                await run(page)
                page.set_allowed_device_orientations.assert_not_awaited()

    async def test_actual_installed_page_method_sends_native_orientation_request(self):
        _, _, run = startup_guard()
        page = SimpleNamespace(platform=ft.PagePlatform.ANDROID, web=False,
                               _invoke_method=AsyncMock())
        page.set_allowed_device_orientations = ft.Page.set_allowed_device_orientations.__get__(page)
        await run(page)
        page._invoke_method.assert_awaited_once_with(
            "set_allowed_device_orientations",
            arguments={"orientations": [ft.DeviceOrientation.PORTRAIT_UP]})

    async def test_orientation_request_precedes_settings_and_game_initialization(self):
        main, guard, _ = startup_guard()
        settings = next(n for n in main.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "settings" for t in n.targets))
        self.assertLess(main.body.index(guard), main.body.index(settings))
        calls = [n for n in ast.walk(guard) if isinstance(n, ast.Call)]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].func.attr, "set_allowed_device_orientations")


if __name__ == "__main__":
    unittest.main()
