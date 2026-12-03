#!/usr/bin/env python3
"""Load the RexStatusRows dylib into Rex so sidebar rows show their status.

Rex marks a working agent with three small dots and a finished agent with a
small blue dot. The dylib paints the whole sidebar row instead: the theme's
yellow while the agent works and the theme's blue once it is done.

The patch adds one weak load command to the Rex executable, copies the dylib
into Contents/Frameworks, and signs the app ad hoc. The load command is weak,
so Rex still starts when the dylib is missing. Run the script again after a
Rex update; it backs up the untouched app first and skips work already done.
"""

import argparse
import os
import plistlib
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path


DEFAULT_APP = Path("/Applications/Rex.app")
DEFAULT_BACKUP_ROOT = (
    Path.home() / "Library/Application Support/com.superlogical.rex/Patches"
)
DYLIB_NAME = "libRexStatusRows.dylib"
DYLIB_LOAD_PATH = f"@executable_path/../Frameworks/{DYLIB_NAME}"
DYLIB_SOURCE = Path(__file__).resolve().with_name("RexStatusRows.m")

MH_MAGIC_64 = 0xFEEDFACF
LC_SEGMENT_64 = 0x19
LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x80000018
MACH_HEADER_64_SIZE = 32
DISABLE_LIBRARY_VALIDATION = "com.apple.security.cs.disable-library-validation"


def _load_command_paths(data: bytes, ncmds: int) -> tuple[list[str], int, int]:
    """Return dylib paths, the end of the load commands, and the first data offset."""
    offset = MACH_HEADER_64_SIZE
    paths = []
    first_data = len(data)
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, offset)
        if cmd in (LC_LOAD_DYLIB, LC_LOAD_WEAK_DYLIB):
            name_offset = struct.unpack_from("<I", data, offset + 8)[0]
            raw = data[offset + name_offset : offset + cmdsize]
            paths.append(raw.split(b"\0", 1)[0].decode())
        elif cmd == LC_SEGMENT_64:
            fileoff, filesize = struct.unpack_from("<2Q", data, offset + 40)
            nsects = struct.unpack_from("<I", data, offset + 64)[0]
            if filesize and fileoff:
                first_data = min(first_data, fileoff)
            for index in range(nsects):
                section = offset + 72 + index * 80
                section_offset = struct.unpack_from("<I", data, section + 48)[0]
                section_flags = struct.unpack_from("<I", data, section + 64)[0]
                zero_fill = section_flags & 0xFF in (0x01, 0x0C, 0x12)
                if section_offset and not zero_fill:
                    first_data = min(first_data, section_offset)
        offset += cmdsize
    return paths, offset, first_data


def add_weak_dylib(data: bytes, dylib_path: str) -> bytes:
    """Append an LC_LOAD_WEAK_DYLIB command for dylib_path to a thin Mach-O."""
    if len(data) < MACH_HEADER_64_SIZE or struct.unpack_from("<I", data, 0)[0] != MH_MAGIC_64:
        raise RuntimeError("Expected a thin 64-bit Mach-O executable.")

    magic, cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = (
        struct.unpack_from("<8I", data, 0)
    )
    paths, commands_end, first_data = _load_command_paths(data, ncmds)
    if dylib_path in paths:
        return data
    if commands_end != MACH_HEADER_64_SIZE + sizeofcmds:
        raise RuntimeError("The Mach-O load command sizes do not add up.")

    name = dylib_path.encode() + b"\0"
    cmdsize = (24 + len(name) + 7) & ~7
    if commands_end + cmdsize > first_data:
        raise RuntimeError(
            f"The Mach-O header has no room for a {cmdsize}-byte load command "
            f"({first_data - commands_end} bytes free)."
        )
    if any(data[commands_end : commands_end + cmdsize]):
        raise RuntimeError("The Mach-O header padding is not empty.")

    # dylib_command: cmd, cmdsize, name offset, timestamp, current, compatibility.
    command = struct.pack("<6I", LC_LOAD_WEAK_DYLIB, cmdsize, 24, 2, 0x10000, 0x10000)
    command += name.ljust(cmdsize - 24, b"\0")

    patched = bytearray(data)
    struct.pack_into(
        "<8I",
        patched,
        0,
        magic,
        cputype,
        cpusubtype,
        filetype,
        ncmds + 1,
        sizeofcmds + cmdsize,
        flags,
        reserved,
    )
    patched[commands_end : commands_end + cmdsize] = command
    return bytes(patched)


def merged_entitlements(existing: bytes) -> bytes:
    """Keep the app's entitlements and allow it to load the ad hoc dylib."""
    entitlements = plistlib.loads(existing) if existing.strip() else {}
    entitlements[DISABLE_LIBRARY_VALIDATION] = True
    return plistlib.dumps(entitlements)


def build_dylib(source: Path, output: Path) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "/usr/bin/clang",
            "-dynamiclib",
            "-fobjc-arc",
            "-fmodules",
            "-arch",
            "arm64",
            "-mmacosx-version-min=14.0",
            "-O2",
            "-Wall",
            "-Werror",
            "-install_name",
            DYLIB_LOAD_PATH,
            "-framework",
            "AppKit",
            "-framework",
            "QuartzCore",
            "-o",
            str(output),
            str(source),
        ],
        check=True,
    )


def app_metadata(app: Path) -> tuple[Path, str]:
    with (app / "Contents/Info.plist").open("rb") as stream:
        info = plistlib.load(stream)
    return app / "Contents/MacOS" / info["CFBundleExecutable"], str(info["CFBundleVersion"])


def backup_app(app: Path, backup_root: Path, build: str) -> Path:
    backup = backup_root / f"Rex-{build}-original.app"
    if not backup.exists():
        backup_root.mkdir(parents=True, exist_ok=True)
        shutil.copytree(app, backup, symlinks=True, copy_function=shutil.copy2)
    return backup


def current_entitlements(app: Path) -> bytes:
    result = subprocess.run(
        ["/usr/bin/codesign", "-d", "--entitlements", "-", "--xml", str(app)],
        check=True,
        capture_output=True,
    )
    return result.stdout


def patch_app(app: Path, backup_root: Path) -> Path:
    executable, build = app_metadata(app)
    backup = backup_app(app, backup_root, build)
    entitlements = merged_entitlements(current_entitlements(app))

    dylib = app / "Contents/Frameworks" / DYLIB_NAME
    build_dylib(DYLIB_SOURCE, dylib)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(dylib)], check=True)

    contents = executable.read_bytes()
    patched = add_weak_dylib(contents, DYLIB_LOAD_PATH)
    if patched != contents:
        mode = executable.stat().st_mode
        temporary = executable.with_name(executable.name + ".status-rows")
        temporary.write_bytes(patched)
        os.chmod(temporary, mode)
        os.replace(temporary, executable)

    with tempfile.NamedTemporaryFile(suffix=".plist") as stream:
        stream.write(entitlements)
        stream.flush()
        subprocess.run(
            [
                "/usr/bin/codesign",
                "--force",
                "--sign",
                "-",
                "--options",
                "runtime",
                "--entitlements",
                stream.name,
                "--preserve-metadata=identifier",
                str(app),
            ],
            check=True,
        )
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True)
    return backup


def restart_rex(app: Path) -> None:
    subprocess.run(["/usr/bin/osascript", "-e", 'tell application "Rex" to quit'], check=True)
    time.sleep(1)
    subprocess.run(["/usr/bin/open", str(app)], check=True)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--app", type=Path, default=DEFAULT_APP)
    parser.add_argument("--backup-root", type=Path, default=DEFAULT_BACKUP_ROOT)
    parser.add_argument("--restart", action="store_true")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    backup = patch_app(args.app, args.backup_root)
    print(f"Patched: {args.app}")
    print(f"Original backup: {backup}")
    if args.restart:
        restart_rex(args.app)
    else:
        print("Restart Rex to load the status row backgrounds.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
