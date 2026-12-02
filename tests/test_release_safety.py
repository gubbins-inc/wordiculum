"""Release-blocker tests use synthetic files/ZIPs; real code33 is inspected separately."""
from __future__ import annotations

import contextlib
import copy
import hashlib
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
build_android = importlib.import_module("build_android")
safety = importlib.import_module("release_safety")
CLEAN_DEFAULTS, PAYLOADS = safety.CLEAN_DEFAULTS, safety.PAYLOADS
ReleaseSafetyError = safety.ReleaseSafetyError
check_package, check_source = safety.check_package, safety.check_source


def zip_bytes(entries):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return stream.getvalue()


class ReleaseSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="wordiculum-release-gate-", dir=os.environ.get("TMPDIR"))
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.src = self.root / "src"
        (self.src / "assets").mkdir(parents=True)
        self.defaults = copy.deepcopy(CLEAN_DEFAULTS)
        self.write_defaults()
        (self.src / "assets/wordlist_metadata.json").write_text(json.dumps({"last_modified": None}))

    def write_defaults(self):
        (self.src / "config.py").write_text("DEFAULT_SETTINGS = " + repr(self.defaults))

    def package(self, kind="apk", app_extra=None, other_extra=None, missing=None, corrupt=None, outer_extra=None):
        prefix = "base/" if kind == "aab" else ""
        app = {"config.pyc": b"synthetic fixture, not compiled production code",
               "assets/wordlist_metadata.json": json.dumps({"last_modified": None})}
        app.update(app_extra or {})
        payloads = {}
        for name in PAYLOADS:
            if name == missing:
                continue
            entries = app if name == "app.zip" else {}
            if name == "sitepackages.zip":
                entries = {"flet/controls/material/icons.json": "{}", "profile.pyc": b"synthetic module"}
            if other_extra and name == other_extra[0]:
                entries.update(other_extra[1])
            payloads[prefix + "assets/" + name] = b"not a ZIP" if name == corrupt else zip_bytes(entries)
        payloads.update(outer_extra or {})
        output = self.root / ("fixture." + kind)
        output.write_bytes(zip_bytes(payloads))
        return output

    def test_clean_source_passes(self):
        self.assertTrue(check_source(self.src)["passed"])

    def test_zeroed_settings_are_blocked_and_not_deleted(self):
        player = self.src / "assets/settings.json"
        player.write_text('{"high_score": [0, 0, 0]}')
        before = player.read_bytes()
        with self.assertRaisesRegex(ReleaseSafetyError, "settings.json"):
            check_source(self.src)
        self.assertEqual(player.read_bytes(), before)

    def test_source_backups_temp_and_database_files_are_blocked(self):
        for name in ("game_state.json.bak", "share_state.json.tmp", "player.sqlite", "settings.json.backup"):
            with self.subTest(name=name):
                path = self.src / "assets" / name
                path.write_text("synthetic player data")
                with self.assertRaises(ReleaseSafetyError) as error:
                    check_source(self.src)
                self.assertIn(name, str(error.exception))
                self.assertTrue(path.exists())

    def test_unexpected_app_json_is_blocked(self):
        (self.src / "assets/local_history.json").write_text("{}")
        with self.assertRaisesRegex(ReleaseSafetyError, "local_history.json"):
            check_source(self.src)

    def test_nonclean_code_defaults_are_blocked_without_exposing_values(self):
        for key, value in (("uuid", "PRIVATE_SYNTHETIC_VALUE"), ("nickname", "PRIVATE_SYNTHETIC_VALUE"),
                           ("high_score", [1, 0, 0]), ("medals", [0, 80]),
                           ("current_grid", [["a"]]), ("leaderboardoptin", True)):
            with self.subTest(key=key):
                self.defaults = copy.deepcopy(CLEAN_DEFAULTS)
                self.defaults[key] = value
                self.write_defaults()
                with self.assertRaises(ReleaseSafetyError) as error:
                    check_source(self.src)
                self.assertIn(key, str(error.exception))
                self.assertNotIn("PRIVATE_SYNTHETIC_VALUE", str(error.exception))

    def test_source_metadata_cannot_hide_player_fields(self):
        (self.src / "assets/wordlist_metadata.json").write_text('{"last_modified": null, "uuid": "synthetic"}')
        with self.assertRaisesRegex(ReleaseSafetyError, "last_modified"):
            check_source(self.src)

    def test_missing_config_fails_closed(self):
        (self.src / "config.py").unlink()
        with self.assertRaisesRegex(ReleaseSafetyError, "DEFAULT_SETTINGS"):
            check_source(self.src)

    def test_clean_apk_and_aab_with_dependency_icon_json_pass(self):
        for kind in ("apk", "aab"):
            with self.subTest(kind=kind):
                file = self.package(kind)
                report = check_package(file)
                self.assertTrue(report["passed"])
                self.assertEqual(report["sha256"], hashlib.sha256(file.read_bytes()).hexdigest())

    def test_blank_and_populated_player_files_are_blocked_in_both_formats(self):
        for kind in ("apk", "aab"):
            for body in ("{}", '{"high_score": [100]}'):
                with self.subTest(kind=kind, body=body):
                    file = self.package(kind, app_extra={"assets/Settings.JSON": body})
                    with self.assertRaisesRegex(ReleaseSafetyError, "Settings.JSON"):
                        check_package(file)

    def test_player_files_in_other_payloads_are_blocked(self):
        for payload in PAYLOADS[1:]:
            with self.subTest(payload=payload):
                file = self.package(other_extra=(payload, {"assets/share_state.json": "{}"}))
                with self.assertRaisesRegex(ReleaseSafetyError, "share_state.json"):
                    check_package(file)

    def test_player_backup_in_outer_package_is_blocked(self):
        file = self.package(outer_extra={"assets/settings.json.bak": "{}"})
        with self.assertRaisesRegex(ReleaseSafetyError, "settings.json.bak"):
            check_package(file)

    def test_each_missing_payload_fails_closed(self):
        for payload in PAYLOADS:
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(ReleaseSafetyError, "missing"):
                    check_package(self.package(missing=payload))

    def test_corrupt_payload_fails_closed(self):
        with self.assertRaisesRegex(ReleaseSafetyError, "cannot inspect"):
            check_package(self.package(corrupt="app.zip"))

    def test_unexpected_json_or_nested_archive_in_app_is_blocked(self):
        for name in ("assets/old_player.json", "assets/player_backup.zip"):
            with self.subTest(name=name):
                with self.assertRaises(ReleaseSafetyError):
                    check_package(self.package(app_extra={name: "synthetic"}))

    def test_packaged_metadata_schema_is_enforced(self):
        with self.assertRaisesRegex(ReleaseSafetyError, "last_modified"):
            check_package(self.package(app_extra={"assets/wordlist_metadata.json": '{"uuid": "synthetic"}'}))

    def test_rejected_package_bytes_are_unchanged(self):
        file = self.package(app_extra={"assets/game_state.json": "{}"})
        before = file.read_bytes()
        with self.assertRaises(ReleaseSafetyError):
            check_package(file)
        self.assertEqual(file.read_bytes(), before)

    def call_wrapper(self, builder, migration_present=True):
        (self.root / "wordiculum-release-key.jks").write_bytes(b"synthetic placeholder, not a key")
        if migration_present:
            tests = self.root / "tests"
            tests.mkdir(exist_ok=True)
            (tests / "test_android_storage_migration.py").write_text(
                '"""Synthetic wrapper fixture; subprocess is stubbed, real migration suite runs separately."""')
        with patch.object(build_android, "ROOT", self.root), \
             patch.object(sys, "argv", ["build_android.py"]), \
             patch.object(build_android, "signing_environment", return_value={}) as signing, \
             patch.object(build_android.subprocess, "run", side_effect=builder) as run, \
             contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = build_android.main()
        return result, signing, run

    def test_wrapper_bad_source_stops_before_credentials_and_flet(self):
        (self.src / "assets/settings.json").write_text("{}")
        result, signing, run = self.call_wrapper(lambda *a, **k: self.fail("Flet must not run"))
        self.assertEqual(result, 2)
        signing.assert_not_called()
        run.assert_not_called()
        # Exercise the real entrypoint too, without launching a native build.
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("build_android.py", "release_safety.py"):
            shutil.copyfile(ROOT / "tools" / name, tools / name)
        player = self.src / "assets/settings.json"
        before = player.read_bytes()
        actual = subprocess.run([sys.executable, str(tools / "build_android.py")],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(actual.returncode, 2)
        self.assertIn("RELEASE BLOCKED", actual.stderr)
        self.assertEqual(player.read_bytes(), before)
        self.assertFalse((self.root / "build").exists())

    def fake_builder(self, bad=False):
        def build(command, **kwargs):
            if command[1:4] == ["-m", "unittest", "discover"]:
                return SimpleNamespace(returncode=0)  # Dispatch test, not migration acceptance.
            kind = command[2]
            fixture = self.package(kind, app_extra={"assets/game_state.json": "{}"} if bad else None)
            output = self.root / "build" / kind / ("Wordiculum." + kind)
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(fixture, output)
            return SimpleNamespace(returncode=0)
        return build

    def test_wrapper_bad_apk_stops_before_aab(self):
        result, signing, run = self.call_wrapper(self.fake_builder(bad=True))
        self.assertEqual(result, 2)
        self.assertEqual(run.call_count, 2)  # Migration preflight, rejected APK.
        self.assertTrue((self.root / "build/apk/Wordiculum.apk").exists())

    def test_wrapper_clean_outputs_continue_through_both_checks(self):
        result, signing, run = self.call_wrapper(self.fake_builder())
        self.assertEqual(result, 0)
        self.assertEqual(run.call_count, 3)  # Migration preflight, APK, AAB.
        self.assertEqual(run.call_args_list[0].args[0][1:4], ["-m", "unittest", "discover"])

    def test_wrapper_failed_migration_blocks_before_signing_or_flet(self):
        result, signing, run = self.call_wrapper(lambda *a, **k: SimpleNamespace(returncode=1))
        self.assertEqual(result, 2)
        signing.assert_not_called()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][1:4], ["-m", "unittest", "discover"])

    def test_wrapper_missing_migration_tests_blocks_before_signing_or_flet(self):
        result, signing, run = self.call_wrapper(self.fake_builder(), migration_present=False)
        self.assertEqual(result, 2)
        signing.assert_not_called()
        run.assert_not_called()

    def test_real_checker_cli_returns_failure_for_dirty_package(self):
        file = self.package(app_extra={"assets/settings.json": "{}"})
        result = subprocess.run([sys.executable, str(ROOT / "tools/release_safety.py"), str(file)],
                                capture_output=True, text=True, timeout=15)
        self.assertEqual(result.returncode, 2)
        self.assertIn("RELEASE BLOCKED", result.stderr)
        self.assertIn("settings.json", result.stderr)


if __name__ == "__main__":
    unittest.main()
