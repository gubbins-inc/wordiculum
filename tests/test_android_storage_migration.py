"""Android directory-transition regressions; no phone, real account or OS clipboard writes."""
from __future__ import annotations

import ast
from copy import deepcopy
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from config import DEFAULT_SETTINGS
import persistence
import storage_migration as migration

OLD_APK = ROOT.parent / "wordiculum-release-evidence/20261127-upgrade/baseline-app-release.apk"
CODE39 = ROOT.parent / "wordiculum-release-evidence/clipboard-lifecycle-code39/Wordiculum-0.3.15-code39-test.apk"


class AndroidStorageMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.root = Path(self.temp.name)
        self.old = self.root / "app_flutter"
        self.new = self.root / "files/data"
        self.moved = self.root / "app_flutter.moved"
        self.cwd = Path.cwd()
        self.work = self.root / "old-runtime-app"
        (self.work / "assets").mkdir(parents=True)
        os.chdir(self.work)
        self.environment = patch.dict(os.environ, {"FLET_PLATFORM": "android", "FLET_APP_STORAGE_DATA": str(self.new)})
        self.environment.start()
        migration._prepared_paths.clear()

    def tearDown(self):
        os.chdir(self.cwd)
        self.environment.stop()
        migration._prepared_paths.clear()
        self.temp.cleanup()

    def settings(self, stars=0, score=0, identity=None):
        result = deepcopy(DEFAULT_SETTINGS)
        result.update(medals=[90] * stars if stars else [0], high_score=[score, 0, 0],
                      uuid=identity, nickname="Synthetic fixture" if identity else None)
        return result

    def write(self, folder, settings, **extra):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
        for name, value in extra.items():
            (folder / name).write_text(json.dumps(value), encoding="utf-8")

    def files(self, folder):
        return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

    def test_old_only_copies_every_file_then_marks_old_moved(self):
        settings = self.settings(9, 350, "SYNTHETIC-OLD")
        self.write(self.old, settings, **{"game_state.json": {"grid": [["a"]], "total_score": 17},
                                        "share_state.json": {"grid": [["b"]]}, "wordlist_metadata.json": {"last_modified": "fixture"}})
        expected = self.files(self.old)
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(self.files(self.new), expected)
        self.assertEqual(self.files(self.moved), expected)
        self.assertFalse(self.old.exists())

    def test_old_with_more_progress_replaces_all_new_and_retains_displaced_copy(self):
        old = self.settings(9, 350, "SYNTHETIC-OLD")
        self.write(self.old, old)
        self.write(self.new, self.settings(0, 9, "SYNTHETIC-NEW"), **{"new-only.json": {"do_not_mix": True}})
        before = self.files(self.new)
        self.assertEqual(persistence.load_settings(), old)
        self.assertNotIn("new-only.json", self.files(self.new))
        archives = list(self.new.parent.glob("data.before-migration*"))
        self.assertEqual(len(archives), 1)
        self.assertEqual(self.files(archives[0]), before)
        self.assertTrue(self.moved.exists())

    def test_new_with_more_progress_is_not_rewritten(self):
        self.write(self.old, self.settings(1, 100, "SYNTHETIC-OLD"))
        settings = self.settings(9, 400, "SYNTHETIC-NEW")
        self.write(self.new, settings)
        before = self.files(self.new)
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(self.files(self.new), before)
        self.assertTrue(self.moved.exists())

    def test_equal_progress_prefers_new_without_mixing_accounts(self):
        self.write(self.old, self.settings(1, 100, "SYNTHETIC-OLD"))
        settings = self.settings(1, 100, "SYNTHETIC-NEW")
        self.write(self.new, settings)
        self.assertEqual(persistence.load_settings(), settings)

    def test_no_old_or_new_initialises_only_new(self):
        self.assertEqual(persistence.load_settings(), DEFAULT_SETTINGS)
        self.assertTrue((self.new / "settings.json").is_file())
        self.assertFalse(self.old.exists())
        self.assertFalse(self.moved.exists())

    def test_new_only_preserves_exact_existing_bytes(self):
        settings = self.settings(3, 220, "SYNTHETIC-NEW")
        self.write(self.new, settings)
        before = self.files(self.new)
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(self.files(self.new), before)

    def test_marked_old_plus_new_uses_new_even_if_marked_old_has_more(self):
        self.write(self.moved, self.settings(9, 350, "SYNTHETIC-OLD"))
        settings = self.settings(1, 100, "SYNTHETIC-NEW")
        self.write(self.new, settings)
        before = self.files(self.new)
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(self.files(self.new), before)

    def test_missing_new_recovers_from_marked_old(self):
        settings = self.settings(9, 350, "SYNTHETIC-OLD")
        self.write(self.moved, settings)
        before = self.files(self.moved)
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(self.files(self.moved), before)

    def test_copy_failure_never_renames_source_or_writes_defaults(self):
        self.write(self.old, self.settings(9, 350, "SYNTHETIC-OLD"))
        self.write(self.new, self.settings())
        old, new = self.files(self.old), self.files(self.new)
        with patch.object(migration.shutil, "copytree", side_effect=OSError("owned copy failure")):
            with self.assertRaises(migration.StorageMigrationError):
                persistence.load_settings()
        self.assertEqual(self.files(self.old), old)
        self.assertEqual(self.files(self.new), new)
        self.assertFalse(self.moved.exists())

    def test_failed_publish_restores_displaced_new_and_rebinds_cwd(self):
        self.write(self.old, self.settings(9, 350, "SYNTHETIC-OLD"))
        self.write(self.new, self.settings())
        old, new = self.files(self.old), self.files(self.new)
        os.chdir(self.new)
        replace = os.replace
        def fail_stage(source, destination):
            if Path(source).name.startswith(".wordiculum-migration-"):
                raise OSError("owned publish failure")
            return replace(source, destination)
        with patch.object(migration.os, "replace", side_effect=fail_stage):
            with self.assertRaises(migration.StorageMigrationError):
                persistence.load_settings()
        self.assertEqual(Path.cwd(), self.new)
        self.assertEqual(self.files(self.old), old)
        self.assertEqual(self.files(self.new), new)

    def test_current_working_directory_points_at_new_after_exchange(self):
        self.write(self.old, self.settings(9, 350, "SYNTHETIC-OLD"))
        self.new.mkdir(parents=True)
        os.chdir(self.new)
        persistence.load_settings()
        self.assertEqual(Path.cwd(), self.new)
        Path("probe-relative-write.txt").write_text("owned")
        self.assertTrue((self.new / "probe-relative-write.txt").exists())
        self.assertFalse((self.moved / "probe-relative-write.txt").exists())

    def test_corrupt_old_primary_uses_valid_backup_and_preserves_raw_old(self):
        self.old.mkdir()
        (self.old / "settings.json").write_text("broken")
        settings = self.settings(9, 350, "SYNTHETIC-OLD")
        (self.old / "settings.json.bak").write_text(json.dumps(settings))
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual((self.moved / "settings.json").read_text(), "broken")

    def test_missing_current_primary_uses_valid_backup_not_defaults(self):
        self.new.mkdir(parents=True)
        settings = self.settings(9, 350, "SYNTHETIC-NEW")
        (self.new / "settings.json.bak").write_text(json.dumps(settings))
        self.assertEqual(persistence.load_settings(), settings)

    def test_corrupt_only_data_fails_closed_instead_of_resetting(self):
        self.old.mkdir()
        (self.old / "settings.json").write_text("broken")
        with self.assertRaises(migration.StorageMigrationError):
            persistence.load_settings()
        self.assertFalse((self.new / "settings.json").exists())
        self.assertEqual((self.old / "settings.json").read_text(), "broken")

    def test_readable_game_does_not_hide_corrupt_settings_in_new(self):
        self.new.mkdir(parents=True)
        (self.new / "settings.json").write_text("broken")
        (self.new / "game_state.json").write_text(json.dumps({"grid": [["a"]], "total_score": 5}))
        before = self.files(self.new)
        with self.assertRaises(migration.StorageMigrationError):
            persistence.load_settings()
        self.assertEqual(self.files(self.new), before)

    def test_marked_old_recovers_corrupt_new_settings_even_with_readable_new_game(self):
        settings = self.settings(9, 350, "SYNTHETIC-OLD")
        self.write(self.moved, settings)
        self.new.mkdir(parents=True)
        (self.new / "settings.json").write_text("broken")
        (self.new / "game_state.json").write_text(json.dumps({"grid": [["a"]], "total_score": 5}))
        self.assertEqual(persistence.load_settings(), settings)

    def test_repeated_calls_and_restart_keep_the_new_data(self):
        settings = self.settings(9, 350, "SYNTHETIC-OLD")
        self.write(self.old, settings)
        self.assertEqual(persistence.load_settings(), settings)
        settings["high_score"][0] = 500
        persistence.save_settings(settings)
        migration._prepared_paths.clear()  # A later process/startup.
        self.assertEqual(persistence.load_settings(), settings)
        self.assertEqual(json.loads((self.moved / "settings.json").read_text())["high_score"][0], 350)

    def test_non_android_or_custom_runtime_path_is_not_redirected(self):
        self.write(self.old, self.settings(9, 350, "SYNTHETIC-OLD"))
        with patch.dict(os.environ, FLET_PLATFORM="windows"):
            self.assertEqual(persistence.get_persistent_storage_path(), str(self.new))
        self.assertTrue(self.old.exists())
        self.assertFalse(self.moved.exists())

    def test_actual_april_apk_writer_then_code39_defaults_then_fixed_startup(self):
        """Real retained serializers/loaders and directory transition, not native device acceptance."""
        self.assertTrue(OLD_APK.is_file(), "Retained April APK is required for migration release checks")
        self.assertEqual(hashlib.sha256(OLD_APK.read_bytes()).hexdigest(),
                         "c3db6b39e9bb84316e415ebeeb04709a4fdf461b1656fc5d7b098309ce5ccc30")
        with zipfile.ZipFile(OLD_APK) as outer:
            with zipfile.ZipFile(io.BytesIO(outer.read("assets/flutter_assets/app/app.zip"))) as app:
                old_source = app.read("persistence.py").decode()
                old_config = ast.parse(app.read("config.py").decode())
        old_defaults = next(ast.literal_eval(node.value) for node in old_config.body
                            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DEFAULT_SETTINGS" for t in node.targets))
        legacy = {"__name__": "retained_april_persistence"}
        exec(compile(old_source, "retained-April-APK/persistence.py", "exec"), legacy)
        legacy["DEFAULT_SETTINGS"] = old_defaults
        settings = deepcopy(old_defaults)
        settings.update(medals=[90] * 9, high_score=[350, 210, 120], uuid="SYNTHETIC-APRIL-PLAYER", nickname="Synthetic migration")
        game = SimpleNamespace(
            gridstates=SimpleNamespace(grid=[["a"] * 4 for _ in range(4)], grid2=[["a"] * 4 for _ in range(4)],
                                       dice_grid=[list(range(i, i + 4)) for i in (1, 5, 9, 13)], selected_positions=[]),
            words=SimpleNamespace(found_words={("aa", ((0, 0), (0, 1)))}, remaining_words={("aaa", ((0, 0), (0, 1), (0, 2)))},
                                  letter_usage={(0, 0): 1}, current_word="", wordcomplete=False),
            scores=SimpleNamespace(total_score=2), settings=SimpleNamespace(word_length_min=2, test_grid=False))
        with patch.dict(os.environ, FLET_APP_STORAGE_DATA=str(self.old)):
            self.assertTrue(legacy["save_settings"](settings))
            self.assertTrue(legacy["save_game_state"](game))
        old_bytes = self.files(self.old)
        import marshal
        with zipfile.ZipFile(CODE39) as outer:
            with zipfile.ZipFile(io.BytesIO(outer.read("assets/app.zip"))) as app:
                old_new_code = marshal.loads(app.read("persistence.pyc")[16:])
        broken = {"__name__": "retained_code39_persistence"}
        exec(old_new_code, broken)
        reset = broken["load_settings"]()
        self.assertEqual(reset["high_score"], [0, 0, 0])  # Exact reported failure reproduced.
        self.assertIsNone(reset["uuid"])
        self.assertEqual(self.files(self.old), old_bytes)
        loaded = persistence.load_settings()
        self.assertEqual(loaded["high_score"], settings["high_score"])
        self.assertEqual(loaded["medals"], settings["medals"])
        self.assertEqual(loaded["uuid"], settings["uuid"])
        from leaderboard import LeaderboardManager
        self.assertEqual(LeaderboardManager().settings["uuid"], settings["uuid"])
        saved = persistence.load_game_state()
        self.assertEqual(saved["total_score"], 2)
        self.assertEqual(saved["found_words"], game.words.found_words)
        self.assertEqual(saved["letter_usage"], game.words.letter_usage)
        self.assertEqual(self.files(self.moved), old_bytes)
        self.assertEqual(self.files(self.new), old_bytes)
        persistence.save_settings(loaded)
        migration._prepared_paths.clear()
        self.assertEqual(persistence.load_settings()["uuid"], settings["uuid"])
        self.assertEqual(self.files(self.moved), old_bytes)


if __name__ == "__main__":
    unittest.main()
