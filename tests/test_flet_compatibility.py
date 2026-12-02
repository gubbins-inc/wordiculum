"""Flet 1.x handler regressions; synthetic local storage, no real clipboard/account writes."""
import ast
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import flet as ft
import persistence

spec = importlib.util.spec_from_file_location(
    "wordiculum_api_check", ROOT.parent / "test_stuff/check_flet_wordiculum_api.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


def source_tree():
    return ast.parse((ROOT / "src/main.py").read_text(encoding="utf-8"))


def production_functions(names, namespace):
    nodes = [n for n in ast.walk(source_tree())
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    if {n.name for n in nodes} != set(names):
        raise AssertionError("production function missing")
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "production-handlers", "exec"), namespace)
    return namespace


class FletCompatibilityTests(unittest.TestCase):
    def test_checker_detects_removed_page_apis_inside_handlers(self):
        source = "import flet as ft\nasync def main(page: ft.Page):\n async def click(e):\n  await page.clipboard.get()\n  page.launch_url('https://example.invalid')\n"
        issues = checker.check_member_and_keyword_apis(source)
        self.assertEqual({text for _, text in issues}, {
            "missing Page member page.clipboard", "missing Page member page.launch_url"})

    def test_checker_accepts_instance_fields_and_supported_control_keywords(self):
        self.assertEqual(checker.check_member_and_keyword_apis(
            "import flet as ft\npage.window.width = 400\npage.padding = 13\nft.TextButton('Link', url='https://example.invalid')\n"), [])
        self.assertTrue(checker.resolve_chain(["another_alias", "TextButton"])[0])

    def test_checker_detects_unknown_constructor_keyword(self):
        issues = checker.check_member_and_keyword_apis("import flet as ui\nui.Text('x', old_keyword=True)")
        self.assertEqual(issues, [(2, "unsupported ui.Text keyword old_keyword")])

    def test_current_source_uses_supported_page_members_and_keywords(self):
        for path in checker.PY_FILES:
            with self.subTest(file=path.name):
                self.assertEqual(checker.check_member_and_keyword_apis(path.read_text(encoding="utf-8")), [])

    def test_leaderboard_link_is_a_supported_client_url(self):
        node = next(n for n in ast.walk(source_tree()) if isinstance(n, ast.Call)
                    and isinstance(n.func, ast.Attribute) and n.func.attr == "TextButton"
                    and n.args and isinstance(n.args[0], ast.Constant)
                    and n.args[0].value == "Link to Leaderboard")
        button = eval(compile(ast.Expression(node), "production-leaderboard-link", "eval"), {"ft": ft})
        self.assertEqual(button.url, "https://www.wordiculum.com")
        self.assertIsNone(button.on_click)

    def test_clipboard_service_is_created_in_main(self):
        main = next(n for n in source_tree().body if isinstance(n, ast.AsyncFunctionDef) and n.name == "main")
        creation = next(n for n in main.body if isinstance(n, ast.Assign)
                        and any(isinstance(t, ast.Name) and t.id == "clipboard" for t in n.targets))
        namespace = {"ft": ft}
        exec(compile(ast.Module(body=[creation], type_ignores=[]), "production-service", "exec"), namespace)
        self.assertIsInstance(namespace["clipboard"], ft.Clipboard)

    def test_actual_backup_restore_handlers_preserve_complete_fixture(self):
        clipboard = ft.Clipboard()
        clipboard._invoke_method = AsyncMock()
        page = SimpleNamespace(overlay=[], update=Mock())
        with tempfile.TemporaryDirectory() as directory:
            directory = Path(directory)
            settings = {"highscores": [13, 27, 51], "uuid": "SYNTHETIC-QA-IDENTITY",
                        "nickname": "Synthetic QA", "leaderboardoptin": False,
                        "medals": {"gold": 3}, "theme": "light", "do_animations": False}
            game = {"total_score": 41, "found_words": [["fee", [[0, 1], [1, 1], [2, 1]]]],
                    "letter_usage": {"0,1": 7}, "current_word": "to"}
            paths = {name: directory / name for name in ("settings.json", "game_state.json")}
            for name, data in (("settings.json", settings), ("game_state.json", game)):
                paths[name].write_text(json.dumps(data))
            before = {name: path.read_bytes() for name, path in paths.items()}
            namespace = production_functions({"backup_game_state", "restore_game_state"}, {
                "ft": ft, "page": page, "clipboard": clipboard, "json": json, "os": os,
                "settings_f_path": lambda name, **kw: str(paths[name]),
                "encrypt_data": persistence.encrypt_data, "decrypt_data": persistence.decrypt_data,
            })
            asyncio.run(namespace["backup_game_state"]())
            clipboard._invoke_method.assert_awaited_once()
            method, payload = clipboard._invoke_method.await_args.args
            self.assertEqual(method, "set")
            encrypted = payload["data"]
            self.assertEqual(json.loads(persistence.decrypt_data(encrypted)), {"settings": settings, "game_state": game})
            self.assertEqual({name: path.read_bytes() for name, path in paths.items()}, before)
            self.assertEqual(page.overlay[-1].title.value, "Instructions")
            clipboard._invoke_method.reset_mock()
            clipboard._invoke_method.return_value = encrypted
            for path in paths.values():
                path.write_text("{}")
            asyncio.run(namespace["restore_game_state"]())
            clipboard._invoke_method.assert_awaited_once_with("get")
            self.assertEqual(json.loads(paths["settings.json"].read_text()), settings)
            self.assertEqual(json.loads(paths["game_state.json"].read_text()), game)
            self.assertEqual(page.overlay[-1].title.value, "Success")

    def test_account_copy_uses_service_without_changing_identity(self):
        clipboard = ft.Clipboard()
        clipboard._invoke_method = AsyncMock()
        settings = {"uuid": "SYNTHETIC-QA", "nickname": "Synthetic QA"}
        namespace = production_functions({"copy_account_info_to_clipboard"}, {
            "clipboard": clipboard, "show_snack": Mock()})
        asyncio.run(namespace["copy_account_info_to_clipboard"](object(), SimpleNamespace(settings=settings)))
        clipboard._invoke_method.assert_awaited_once_with("set", {
            "data": "WORDICULUM_ACCOUNT_INFO\nUUID: SYNTHETIC-QA\nNickname: Synthetic QA"})
        self.assertEqual(settings, {"uuid": "SYNTHETIC-QA", "nickname": "Synthetic QA"})

    def test_empty_clipboard_restore_leaves_fixture_bytes_unchanged(self):
        clipboard = ft.Clipboard()
        clipboard._invoke_method = AsyncMock(return_value=None)
        page = SimpleNamespace(overlay=[], update=Mock())
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"synthetic_preserved": true}')
            before = path.read_bytes()
            namespace = production_functions({"restore_game_state"}, {
                "ft": ft, "page": page, "clipboard": clipboard,
                "settings_f_path": lambda *a, **kw: str(path)})
            asyncio.run(namespace["restore_game_state"]())
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(page.overlay[-1].title.value, "Error")
            self.assertIn("Clipboard is empty", page.overlay[-1].content.value)


    def test_real_clipboard_survives_startup_and_ui_cleanup(self):
        """Actual Flet registration/cleanup/invocation; recording client, not OS clipboard."""
        from concurrent.futures import ThreadPoolExecutor
        from dataclasses import fields
        from flet.controls.context import _context_page
        from flet.messaging.connection import Connection
        from flet.messaging.protocol import MessageAction
        from flet.messaging.session import Session
        from flet.pubsub.pubsub_hub import PubSubHub

        async def run():
            with ThreadPoolExecutor(1) as executor:
                conn = Connection()
                conn.loop = asyncio.get_running_loop()
                conn.executor = executor
                conn.pubsubhub = PubSubHub(conn.loop, executor)
                calls = []
                client_value = None

                def send(message):
                    nonlocal client_value
                    if message.action != MessageAction.INVOKE_METHOD:
                        return
                    body = message.body
                    calls.append(body.name)
                    self.assertIn(body.control_id, session.index)
                    if body.name == "set":
                        client_value = body.args["data"]
                    session.handle_invoke_method_results(
                        body.control_id, body.call_id,
                        client_value if body.name == "get" else None, None)

                conn.send_message = send
                session = Session(conn)
                page = session.page
                context_token = _context_page.set(page)
                try:
                    def create_handlers():
                        main = next(n for n in source_tree().body
                                    if isinstance(n, ast.AsyncFunctionDef) and n.name == "main")
                        index = next(i for i, n in enumerate(main.body)
                                     if isinstance(n, ast.Assign) and any(
                                         isinstance(t, ast.Name) and t.id == "clipboard" for t in n.targets))
                        namespace = {"ft": ft, "page": page}
                        exec(compile(ast.Module(body=main.body[index:index + 2], type_ignores=[]),
                                     "production-clipboard-lifetime", "exec"), namespace)
                        clipboard = namespace["clipboard"]

                        async def copy(value):
                            await clipboard.set(value)

                        async def read():
                            return await clipboard.get()

                        return copy, read

                    copy, read = create_handlers()
                    session.get_page_patch()
                    await session.after_event(page)
                    self.assertEqual(len(page._services._services), 1,
                                     "Flet removed the handler's live Clipboard after startup")
                    self.assertTrue(next(f for f in fields(ft.Page) if f.name == "data").metadata["skip"])
                    for _ in range(3):
                        page.controls.clear()
                        page.overlay.clear()
                        page.overlay.append(ft.SnackBar(ft.Text("Synthetic clipboard notice")))
                        page.update()
                        await session.after_event(page)
                        self.assertEqual(len(page._services._services), 1)
                    await asyncio.wait_for(copy("SYNTHETIC-CLIPBOARD-PROBE"), timeout=2)
                    self.assertEqual(await asyncio.wait_for(read(), timeout=2), "SYNTHETIC-CLIPBOARD-PROBE")
                    self.assertEqual(calls, ["set", "get"])
                finally:
                    session.close()
                    await asyncio.sleep(0)
                    _context_page.reset(context_token)

        asyncio.run(run())

    def test_actual_active_and_completed_share_export_fresh_playable_grid(self):
        """Actual handlers/storage/solver; clipboard transport alone is mocked."""
        from game_logic import WordiculumGame
        for completed in (False, True):
            with self.subTest(completed=completed), tempfile.TemporaryDirectory() as temp:
                old_cwd = Path.cwd()
                try:
                    os.chdir(temp)
                    Path("assets").mkdir()
                    with patch.dict(os.environ, {"FLET_APP_STORAGE_DATA": temp}):
                        game = WordiculumGame()
                        game.gridstates.grid = [list(row) for row in ("ebvc", "gtdt", "vpmt", "gfzx")]
                        game.gridstates.grid2 = game.create_q_grid(game.gridstates.grid)
                        game.gridstates.dice_grid = [[12, 4, 5, 6], [1, 2, 7, 8], [9, 10, 11, 3], [13, 14, 15, 16]]
                        game.settings.word_length_min = 3
                        game.initialize_game()
                        game.words.found_words = (game.words.all_words.copy() if completed else
                                                  {pair for pair in game.words.all_words if pair[0] == "beg"})
                        game.words.remaining_words -= game.words.found_words
                        game.scores.total_score = sum(len(word) for word, _ in game.words.found_words)
                        game.state = not completed
                        self.assertTrue(persistence.save_game_state(game, reset=completed))
                        before = {str(p.relative_to(temp)): p.read_bytes()
                                  for p in Path(temp).rglob("*") if p.is_file()}
                        clipboard = ft.Clipboard()
                        clipboard._invoke_method = AsyncMock()
                        notices = Mock()
                        namespace = production_functions({"share_grid", "update_game_state"}, {
                            "ft": ft, "game": game, "clipboard": clipboard, "page": None,
                            "ASSETS_DIR": ROOT / "src/assets", "load_game_state": persistence.load_game_state,
                            "encrypt_data": persistence.encrypt_data, "show_snack": notices,
                            "deserialize_word_paths": persistence.deserialize_word_paths})
                        asyncio.run(namespace["share_grid"]())
                        clipboard._invoke_method.assert_awaited_once()
                        method, args = clipboard._invoke_method.await_args.args
                        self.assertEqual(method, "set")
                        decoded = ast.literal_eval(persistence.decrypt_data(args["data"], gridshare=True))
                        self.assertEqual(decoded["total_score"], 0)
                        self.assertFalse(decoded["wordcomplete"])
                        self.assertEqual(decoded["letter_usage"], {})
                        self.assertEqual(decoded["found_words"], {("", ())})
                        fresh = WordiculumGame()
                        namespace["update_game_state"](fresh, decoded)
                        fresh.initialize_game(is_restore=False)
                        fresh.words.found_words.clear()  # Existing import_grid cleanup.
                        self.assertEqual({word for word, _ in fresh.words.all_words}, {"beg", "bet", "get"})
                        self.assertEqual(fresh.words.remaining_words, fresh.words.all_words)
                        self.assertEqual(fresh.scores.total_score, 0)
                        self.assertEqual({str(p.relative_to(temp)): p.read_bytes()
                                          for p in Path(temp).rglob("*") if p.is_file()}, before)
                finally:
                    os.chdir(old_cwd)


if __name__ == "__main__":
    unittest.main()
