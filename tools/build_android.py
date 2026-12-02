"""Build with the pinned project CLI, preserving existing protected signing input."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from release_safety import ReleaseSafetyError, check_package, check_source

ROOT = Path(__file__).resolve().parents[1]


def signing_environment() -> dict[str, str]:
    env = os.environ.copy()
    required = ("FLET_ANDROID_SIGNING_KEY_STORE_PASSWORD", "FLET_ANDROID_SIGNING_KEY_PASSWORD")
    if not all(env.get(key) for key in required):
        private = ROOT / "storage" / "android-upload.properties"
        legacy = ROOT / "build/flutter/android/key.properties"
        if not private.exists() and legacy.is_file():
            # Preserve the existing local credential file before Flet replaces generated output.
            private.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(private, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as output:
                output.write(legacy.read_bytes())
        if private.is_file():
            values = {}
            for line in private.read_text(encoding="utf-8").splitlines():
                if line.lstrip().startswith(("#", "!")):
                    continue
                key, separator, value = line.partition("=")
                if separator:
                    values[key.strip()] = value
            for prop, name in (("storePassword", required[0]), ("keyPassword", required[1])):
                if not env.get(name) and values.get(prop):
                    # shortcut: generated signing values only, use env for Java-escaped values.
                    if "\\" in values[prop]:
                        raise SystemExit("Use protected environment variables for escaped signing values.")
                    env[name] = values[prop]
    if not env.get(required[0]) and not env.get(required[1]):
        raise SystemExit("Signing credentials unavailable. Use a protected local input route; never paste passwords into chat.")
    return env


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--format", choices=("apk", "aab", "both"), default="both")
    args = parser.parse_args()
    try:
        print(json.dumps(check_source(ROOT / "src")), flush=True)
    except ReleaseSafetyError as error:
        print(f"RELEASE BLOCKED — player-data safety:\n{error}\nNo files were deleted or reset.", file=sys.stderr)
        return 2
    # Omission is not upgrade preservation: exercise the real old/new transition.
    migration_test = ROOT / "tests" / "test_android_storage_migration.py"
    if not migration_test.is_file():
        print("RELEASE BLOCKED — Android storage-migration regressions are missing.", file=sys.stderr)
        return 2
    tested = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests",
                             "-p", migration_test.name, "-q"], cwd=ROOT)
    if tested.returncode:
        print("RELEASE BLOCKED — Android storage-migration checks failed; signing was not started.", file=sys.stderr)
        return 2
    cli = Path(sys.executable).with_name("flet.exe" if os.name == "nt" else "flet")
    if not cli.is_file():
        raise SystemExit("Run with the isolated project environment: uv run python tools/build_android.py")
    keystore = ROOT / "wordiculum-release-key.jks"
    if not keystore.is_file():
        raise SystemExit("Existing release keystore is unavailable; do not generate a replacement identity.")
    env = signing_environment()
    targets = ("apk", "aab") if args.format == "both" else (args.format,)
    for target in targets:
        command = [str(cli), "build", target, "--yes", "--no-rich-output",
                   "--python-version", "3.12", "--android-signing-key-store", str(keystore)]
        print(f"Building signed {target.upper()} using project-pinned Flet; passwords remain in environment only.", flush=True)
        completed = subprocess.run(command, cwd=ROOT, env=env)
        if completed.returncode:
            return completed.returncode
        try:
            output = ROOT / "build" / target / f"Wordiculum.{target}"
            print(json.dumps(check_package(output)), flush=True)
        except ReleaseSafetyError as error:
            print(f"RELEASE BLOCKED — player-data safety:\n{error}\nDo not distribute the output. No files were deleted or reset.", file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
