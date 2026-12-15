#!/usr/bin/env python3

import argparse
import os
import plistlib
import shutil
import subprocess
import time
from pathlib import Path


# Rex clamps Workspace.sidebarTextPointSize to 13...15 points. Raising the
# upper bound to 30 keeps the 29-point preference valid. These four ARM64
# instructions are the unique clamp sequence in the supported Rex builds:
#
#   fmov d1, #13.0
#   fcmp d0, d1
#   fcsel d0, d1, d0, ls
#   fmov d1, #15.0  ->  fmov d1, #30.0
UNPATCHED_CLAMP = bytes.fromhex(
    "01 50 65 1e 00 20 61 1e 20 9c 60 1e 01 d0 65 1e"
)
PATCHED_CLAMP = bytes.fromhex(
    "01 50 65 1e 00 20 61 1e 20 9c 60 1e 01 d0 67 1e"
)
DEFAULT_APP = Path("/Applications/Rex.app")
DEFAULT_BACKUP_ROOT = (
    Path.home() / "Library/Application Support/com.superlogical.rex/Patches"
)


def app_metadata(app: Path) -> tuple[Path, str]:
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)

    executable = app / "Contents/MacOS" / info["CFBundleExecutable"]
    return executable, str(info["CFBundleVersion"])


def patch_executable(executable: Path) -> bool:
    contents = executable.read_bytes()
    unpatched_count = contents.count(UNPATCHED_CLAMP)
    patched_count = contents.count(PATCHED_CLAMP)

    if unpatched_count == 0 and patched_count == 1:
        return False
    if unpatched_count != 1 or patched_count != 0:
        raise RuntimeError(
            "Could not find one supported Rex sidebar clamp signature "
            f"(unpatched={unpatched_count}, patched={patched_count})."
        )

    mode = executable.stat().st_mode
    temporary = executable.with_name(executable.name + ".sidebar-patch")
    temporary.write_bytes(contents.replace(UNPATCHED_CLAMP, PATCHED_CLAMP, 1))
    os.chmod(temporary, mode)
    os.replace(temporary, executable)
    return True


def backup_app(app: Path, backup_root: Path, build: str) -> Path:
    backup = backup_root / f"Rex-{build}-original.app"
    if backup.exists():
        return backup

    backup_root.mkdir(parents=True, exist_ok=True)
    shutil.copytree(app, backup, symlinks=True, copy_function=shutil.copy2)
    return backup


def patch_app(app: Path, backup_root: Path) -> tuple[bool, Path]:
    executable, build = app_metadata(app)
    backup = backup_app(app, backup_root, build)
    changed = patch_executable(executable)

    if changed:
        subprocess.run(
            [
                "/usr/bin/codesign",
                "--force",
                "--sign",
                "-",
                "--preserve-metadata=identifier,entitlements,flags,runtime,launch-constraints,library-constraints",
                str(app),
            ],
            check=True,
        )

    subprocess.run(
        [
            "/usr/bin/codesign",
            "--verify",
            "--deep",
            "--strict",
            str(app),
        ],
        check=True,
    )
    subprocess.run(
        [
            "/usr/bin/defaults",
            "write",
            "com.superlogical.rex",
            "Workspace.sidebarTextPointSize",
            "-float",
            "29",
        ],
        check=True,
    )
    subprocess.run(
        [
            "/usr/bin/defaults",
            "write",
            "com.superlogical.rex",
            "Workspace.sidebarWidth",
            "-float",
            "600",
        ],
        check=True,
    )
    return changed, backup


def restart_rex(app: Path) -> None:
    subprocess.run(
        ["/usr/bin/osascript", "-e", 'tell application "Rex" to quit'],
        check=True,
    )
    time.sleep(1)
    subprocess.run(["/usr/bin/open", str(app)], check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Patch Rex so its sidebar can render the configured 29-point text."
    )
    parser.add_argument("--app", type=Path, default=DEFAULT_APP)
    parser.add_argument("--backup-root", type=Path, default=DEFAULT_BACKUP_ROOT)
    parser.add_argument("--restart", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    changed, backup = patch_app(args.app, args.backup_root)
    status = "Patched" if changed else "Already patched"
    print(f"{status}: {args.app}")
    print(f"Original backup: {backup}")
    print("Sidebar text: 29pt; sidebar width: 600")
    if args.restart:
        restart_rex(args.app)
    else:
        print("Restart Rex to load the patched executable.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
