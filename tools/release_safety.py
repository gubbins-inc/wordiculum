"""Reject bundled player data without deleting, resetting or rewriting any files."""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import sys
import zipfile


class ReleaseSafetyError(ValueError):
    """The candidate must not proceed through the release pipeline."""


PLAYER_STORES = {
    "settings", "game_state", "share_state", "scores", "high_score", "high_scores",
    "highscore", "highscores", "stars", "medals", "uuid", "user_id", "userid",
    "nickname", "player", "player_id", "profile", "player_profile",
}
PRIVATE_SUFFIXES = {".bak", ".tmp", ".backup", ".db", ".sqlite", ".sqlite3", ".pkl", ".pickle", ".sav", ".save"}
DATA_SUFFIXES = PRIVATE_SUFFIXES | {"", ".json", ".txt", ".csv", ".dat", ".bin", ".ini", ".cfg", ".yaml", ".yml"}
PAYLOADS = ("app.zip", "extract.zip", "sitepackages.zip", "stdlib.zip")
CLEAN_DEFAULTS = {
    "high_score": [0, 0, 0], "medals": [0], "uuid": None, "nickname": None,
    "current_grid": None, "leaderboardoptin": False,
}
METADATA = "assets/wordlist_metadata.json"


def _problem(name: str, *, app_owned: bool) -> str | None:
    normal = name.replace("\\", "/").lstrip("/").casefold()
    file = PurePosixPath(normal)
    if file.suffix in PRIVATE_SUFFIXES:
        return "runtime backup/temp/database/save files must be omitted"
    if file.name.split(".", 1)[0] in PLAYER_STORES and file.suffix in DATA_SUFFIXES:
        return "player-state files must be omitted, even when empty or zeroed"
    if app_owned and file.suffix == ".json" and normal != METADATA:
        return "app JSON is not allowlisted public wordlist metadata"
    if app_owned and file.suffix in {".zip", ".7z", ".rar", ".tar", ".gz"}:
        return "opaque app-owned archives require explicit release review"
    return None


def _check_metadata(data: bytes) -> None:
    try:
        value = json.loads(data)
    except (ValueError, UnicodeError):
        raise ReleaseSafetyError("invalid public wordlist metadata") from None
    if (not isinstance(value, dict) or set(value) != {"last_modified"}
            or not (value["last_modified"] is None or isinstance(value["last_modified"], str))):
        raise ReleaseSafetyError("public wordlist metadata must contain only last_modified")


def check_source(source: Path) -> dict:
    source = Path(source)
    if not source.is_dir():
        raise ReleaseSafetyError(f"Application source directory missing: {source}")
    issues = []
    files = sorted(path for path in source.rglob("*") if path.is_file())
    for path in files:
        relative = path.relative_to(source).as_posix()
        reason = _problem(relative, app_owned=True)
        if reason:
            issues.append(f"{relative}: {reason}")
        elif relative.casefold() == METADATA:
            try:
                _check_metadata(path.read_bytes())
            except ReleaseSafetyError as error:
                issues.append(f"{relative}: {error}")
    try:
        tree = ast.parse((source / "config.py").read_bytes())
        assignments = [node for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "DEFAULT_SETTINGS"
                               for target in node.targets)]
        if len(assignments) != 1:
            raise ValueError
        defaults = ast.literal_eval(assignments[0].value)
        if not isinstance(defaults, dict):
            raise ValueError
        for name, expected in CLEAN_DEFAULTS.items():
            if name not in defaults or defaults[name] != expected:
                issues.append(f"config.py: non-clean or missing player default {name}")
    except (OSError, SyntaxError, ValueError, TypeError):
        issues.append("config.py: cannot verify literal DEFAULT_SETTINGS safely")
    if issues:
        raise ReleaseSafetyError("\n".join(issues))
    return {"check": "source-player-data", "source": str(source), "files_checked": len(files), "passed": True}


def _check_archive(archive: zipfile.ZipFile, label: str, *, app_owned: bool) -> int:
    names = archive.namelist()
    if len(names) != len(set(names)):
        raise ReleaseSafetyError(f"{label}: duplicate archive entries are not accepted")
    issues = []
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        reason = _problem(entry.filename, app_owned=app_owned)
        if reason:
            issues.append(f"{label}!{entry.filename}: {reason}")
        elif app_owned and entry.filename.replace("\\", "/").casefold() == METADATA:
            try:
                _check_metadata(archive.read(entry))
            except ReleaseSafetyError as error:
                issues.append(f"{label}!{entry.filename}: {error}")
    if issues:
        raise ReleaseSafetyError("\n".join(issues))
    return len(names)


def check_package(path: Path) -> dict:
    path = Path(path)
    if path.suffix.casefold() not in {".apk", ".aab"}:
        raise ReleaseSafetyError(f"Expected an APK or AAB: {path}")
    prefix = "base/" if path.suffix.casefold() == ".aab" else ""
    try:
        with zipfile.ZipFile(path) as package:
            checked = _check_archive(package, str(path), app_owned=False)
            for payload in PAYLOADS:
                name = prefix + "assets/" + payload
                try:
                    data = package.read(name)
                except KeyError:
                    raise ReleaseSafetyError(f"{path}: required Flet payload missing: {name}") from None
                with zipfile.ZipFile(io.BytesIO(data)) as nested:
                    checked += _check_archive(nested, name, app_owned=(payload == "app.zip"))
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
    except (OSError, zipfile.BadZipFile, RuntimeError) as error:
        raise ReleaseSafetyError(f"{path}: cannot inspect package ({type(error).__name__})") from None
    return {"check": "package-player-data", "package": str(path), "sha256": digest,
            "archive_entries_checked": checked, "passed": True}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Check app source and clean code defaults before build")
    parser.add_argument("packages", nargs="*", type=Path, help="Read-only inspection of existing APK/AAB files")
    args = parser.parse_args()
    if args.source is None and not args.packages:
        parser.error("provide --source and/or APK/AAB paths")
    try:
        if args.source is not None:
            print(json.dumps(check_source(args.source)))
        for package in args.packages:
            print(json.dumps(check_package(package)))
    except ReleaseSafetyError as error:
        print(f"RELEASE BLOCKED — player-data safety:\n{error}\nNo files were deleted or reset.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
