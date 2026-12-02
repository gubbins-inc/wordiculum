"""Preserve Android player data across the Flet documents -> support/data change.

Runs before any loader/default writer. Whole snapshots are selected, never merged.
The winning old directory is copied and verified before it is marked .moved;
displaced new data is archived rather than destroyed.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import threading
import uuid

from config import DEFAULT_SETTINGS, BOOLEAN_SETTINGS_KEYS, PINK_MEDAL


class StorageMigrationError(RuntimeError):
    """Existing data could not safely be selected or published."""


_lock = threading.RLock()
_prepared_paths: set[str] = set()


def _number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0 else 0


@dataclass
class Snapshot:
    root: Path
    records: dict
    repairs: dict
    present: bool
    settings_present: bool

    @property
    def valid(self):
        # A readable game file must not hide unreadable existing identity/scores.
        return bool(self.records) and (not self.settings_present or "settings.json" in self.records)

    @property
    def progress(self):
        settings = self.records.get("settings.json", {})
        medals = settings.get("medals", [])
        stars = sum(1 for score in medals if _number(score) >= PINK_MEDAL[0]) if isinstance(medals, list) else 0
        scores = settings.get("high_score", [])
        scores = [_number(score) for score in scores] if isinstance(scores, list) else []
        game = self.records.get("game_state.json", {})
        found = game.get("found_words", [])
        nondefaults = 0
        for name, value in settings.items():
            if name in BOOLEAN_SETTINGS_KEYS and isinstance(value, str):
                value = value.lower() == "true"
            if name in DEFAULT_SETTINGS and value != DEFAULT_SETTINGS[name]:
                nondefaults += 1
        return (stars, sum(scores), max(scores, default=0),
                _number(game.get("total_score")),
                len(found) if isinstance(found, list) else 0,
                bool(settings.get("uuid")), nondefaults, len(self.records))


def inspect_snapshot(root: Path) -> Snapshot:
    records, repairs = {}, {}
    present = False
    settings_present = False
    for name in ("settings.json", "game_state.json", "share_state.json"):
        for suffix in ("", ".bak", ".tmp"):
            candidate = root / (name + suffix)
            if not candidate.exists():
                continue
            present = True
            if name == "settings.json":
                settings_present = True
            try:
                raw = candidate.read_bytes()
                value = json.loads(raw)
            except (OSError, ValueError, UnicodeError):
                continue
            if not isinstance(value, dict):
                continue
            if name == "settings.json":
                if not any(key in value for key in ("high_score", "medals", "uuid")):
                    continue
                if any(key in value and not isinstance(value[key], list) for key in ("high_score", "medals")):
                    continue
            elif "grid" not in value:
                continue
            records[name] = value
            if suffix:
                repairs[name] = raw
            break  # A valid primary is authoritative, not an older backup.
    return Snapshot(root, records, repairs, present, settings_present)


def _manifest(root: Path):
    result = {}
    for item in sorted(root.rglob("*")):
        if item.is_symlink():
            raise StorageMigrationError("A symbolic link prevents safe player-data migration.")
        if item.is_file():
            result[str(item.relative_to(root))] = hashlib.sha256(item.read_bytes()).hexdigest()
    return result


def _unused_archive(root: Path, suffix: str):
    candidate = root.with_name(root.name + suffix)
    return candidate if not candidate.exists() else root.with_name(root.name + suffix + "." + uuid.uuid4().hex)


def _repair_records(root: Path, snapshot: Snapshot):
    """Recover missing/corrupt primary records from valid backups without deleting bytes."""
    for name, raw in snapshot.repairs.items():
        destination = root / name
        if destination.exists():
            archived = _unused_archive(destination, ".before-migration")
            shutil.copy2(destination, archived)
        temporary = root / (name + ".migration-" + uuid.uuid4().hex)
        try:
            with temporary.open("xb") as output:
                output.write(raw)
                output.flush()
                os.fsync(output.fileno())
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()


def _publish(source: Snapshot, current: Path):
    """Copy/verify first, then exchange directories; roll back a failed exchange."""
    current.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".wordiculum-migration-", dir=current.parent))
    displaced = None
    cwd_was_current = Path.cwd().resolve() == current.resolve()
    try:
        expected = _manifest(source.root)
        shutil.copytree(source.root, stage, dirs_exist_ok=True)
        if _manifest(stage) != expected or _manifest(source.root) != expected:
            raise StorageMigrationError("Player-data copy did not verify; original data was retained.")
        _repair_records(stage, source)
        if not inspect_snapshot(stage).valid:
            raise StorageMigrationError("Copied player data is not readable; original data was retained.")
        # Flet sets cwd to current. Leave it before rename (also required on Windows).
        if cwd_was_current:
            os.chdir(current.parent)
        if current.exists():
            displaced = _unused_archive(current, ".before-migration")
            os.replace(current, displaced)
        try:
            os.replace(stage, current)
        except OSError:
            if displaced is not None:
                os.replace(displaced, current)
            raise
    finally:
        if cwd_was_current and current.exists():
            os.chdir(current)
        if stage.exists():
            shutil.rmtree(stage)
    # The displaced directory is intentionally retained, outside canonical data.


def prepare_storage(persistent_dir: str) -> str:
    """Resolve the verified Android layout before defaults, settings or game writes."""
    if os.environ.get("FLET_PLATFORM", "").lower() != "android":
        return persistent_dir
    current = Path(persistent_dir).absolute()
    if current.name != "data" or current.parent.name != "files":
        return persistent_dir  # No guessed paths on other/custom runtime layouts.
    key = str(current)
    with _lock:
        if key in _prepared_paths:
            return persistent_dir
        old = current.parent.parent / "app_flutter"
        moved = old.with_name(old.name + ".moved")
        try:
            new_snapshot = inspect_snapshot(current)
            if moved.exists() and new_snapshot.valid:
                _repair_records(current, new_snapshot)
            else:
                legacy = inspect_snapshot(old)
                marked = inspect_snapshot(moved)
                candidates = [item for item in (legacy, marked) if item.valid]
                previous = max(candidates, key=lambda item: item.progress, default=None)
                if previous is not None and (not new_snapshot.valid or previous.progress > new_snapshot.progress):
                    _publish(previous, current)
                    if previous.root == old:
                        os.replace(old, _unused_archive(old, ".moved"))
                elif new_snapshot.valid:
                    _repair_records(current, new_snapshot)
                    if legacy.present:
                        os.replace(old, _unused_archive(old, ".moved"))
                elif any(item.present for item in (legacy, marked, new_snapshot)):
                    raise StorageMigrationError("Existing player files are unreadable; defaults were not written.")
            current.mkdir(parents=True, exist_ok=True)
        except (OSError, ValueError) as error:
            raise StorageMigrationError("Android data migration failed; existing data was retained. Do not clear app storage.") from error
        _prepared_paths.add(key)
    return persistent_dir
