import importlib.util
import plistlib
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path


REX_DIR = Path(__file__).resolve().parents[1]
SCRIPT = REX_DIR / "patches" / "patch-status-rows.py"
DYLIB_SOURCE = REX_DIR / "patches" / "RexStatusRows.m"
spec = importlib.util.spec_from_file_location("patch_status_rows", SCRIPT)
patch_status_rows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch_status_rows)

LC_LOAD_WEAK_DYLIB = 0x80000018
DYLIB_PATH = "@executable_path/../Frameworks/libRexStatusRows.dylib"


def load_commands(data: bytes) -> list[tuple[int, bytes]]:
    _, _, _, _, ncmds, _, _, _ = struct.unpack_from("<8I", data, 0)
    offset = 32
    commands = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<2I", data, offset)
        commands.append((cmd, data[offset : offset + cmdsize]))
        offset += cmdsize
    return commands


def weak_dylib_paths(data: bytes) -> list[str]:
    paths = []
    for cmd, body in load_commands(data):
        if cmd == LC_LOAD_WEAK_DYLIB:
            name_offset = struct.unpack_from("<I", body, 8)[0]
            paths.append(body[name_offset:].split(b"\0", 1)[0].decode())
    return paths


class AddWeakDylibTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        source = cls.tmp / "hello.c"
        source.write_text('#include <stdio.h>\nint main(void){puts("hello");return 0;}\n')
        cls.binary = cls.tmp / "hello"
        subprocess.run(
            ["clang", "-arch", "arm64", "-Wl,-headerpad,0x200", "-o", cls.binary, source],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_adds_one_weak_load_command_with_the_path(self):
        original = self.binary.read_bytes()
        patched = patch_status_rows.add_weak_dylib(original, DYLIB_PATH)

        self.assertEqual(weak_dylib_paths(patched), [DYLIB_PATH])
        self.assertEqual(len(load_commands(patched)), len(load_commands(original)) + 1)
        self.assertEqual(len(patched), len(original))

    def test_is_idempotent(self):
        once = patch_status_rows.add_weak_dylib(self.binary.read_bytes(), DYLIB_PATH)
        twice = patch_status_rows.add_weak_dylib(once, DYLIB_PATH)

        self.assertEqual(once, twice)

    def test_patched_binary_still_runs_when_the_weak_dylib_is_missing(self):
        target = self.tmp / "hello-patched"
        target.write_bytes(patch_status_rows.add_weak_dylib(self.binary.read_bytes(), DYLIB_PATH))
        target.chmod(0o755)
        subprocess.run(["codesign", "--force", "--sign", "-", target], check=True, capture_output=True)

        result = subprocess.run([target], check=True, capture_output=True, text=True)

        self.assertEqual(result.stdout, "hello\n")

    def test_refuses_when_the_header_has_no_room(self):
        data = bytearray(self.binary.read_bytes())
        long_path = "@executable_path/" + "x" * 4096

        with self.assertRaisesRegex(RuntimeError, "room"):
            patch_status_rows.add_weak_dylib(bytes(data), long_path)

    def test_refuses_non_arm64_thin_binaries(self):
        with self.assertRaisesRegex(RuntimeError, "64-bit"):
            patch_status_rows.add_weak_dylib(b"\xca\xfe\xba\xbe" + b"\0" * 64, DYLIB_PATH)


class EntitlementsTest(unittest.TestCase):
    def test_keeps_existing_entitlements_and_allows_the_ad_hoc_dylib(self):
        existing = plistlib.dumps({"com.apple.security.device.camera": True})

        merged = plistlib.loads(patch_status_rows.merged_entitlements(existing))

        self.assertTrue(merged["com.apple.security.device.camera"])
        self.assertTrue(merged["com.apple.security.cs.disable-library-validation"])

    def test_handles_an_app_without_entitlements(self):
        merged = plistlib.loads(patch_status_rows.merged_entitlements(b""))

        self.assertEqual(merged, {"com.apple.security.cs.disable-library-validation": True})


class DylibSourceTest(unittest.TestCase):
    def test_dylib_compiles(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "libRexStatusRows.dylib"
            patch_status_rows.build_dylib(DYLIB_SOURCE, output)

            self.assertTrue(output.is_file())
            exported = subprocess.run(
                ["otool", "-l", output], check=True, capture_output=True, text=True
            ).stdout
            self.assertIn("LC_ID_DYLIB", exported)


SEEN_HARNESS = r"""
#include <dlfcn.h>
#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv) {
    void *lib = dlopen(argv[1], RTLD_NOW);
    if (!lib) { fprintf(stderr, "%s\n", dlerror()); return 2; }
    int (*next)(int, int, int, int) = dlsym(lib, "RexStatusRowsNextUnseen");
    if (!next) { fprintf(stderr, "missing symbol\n"); return 3; }
    printf("%d\n", next(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5])));
    return 0;
}
"""

UNKNOWN, IDLE, WORKING, DONE = -1, 0, 1, 2


class UnseenStateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp())
        cls.dylib = cls.tmp / "libRexStatusRows.dylib"
        patch_status_rows.build_dylib(DYLIB_SOURCE, cls.dylib)
        source = cls.tmp / "harness.c"
        source.write_text(SEEN_HARNESS)
        cls.harness = cls.tmp / "harness"
        subprocess.run(["clang", "-o", cls.harness, source], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def unseen(self, previous, current, was_unseen, seen_now):
        result = subprocess.run(
            [self.harness, self.dylib, str(previous), str(current), str(int(was_unseen)), str(int(seen_now))],
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip() == "1"

    def test_finishing_in_the_background_is_unseen(self):
        self.assertTrue(self.unseen(WORKING, DONE, False, False))

    def test_finishing_while_watching_is_seen(self):
        self.assertFalse(self.unseen(WORKING, DONE, False, True))

    def test_unseen_stays_until_the_row_is_checked(self):
        self.assertTrue(self.unseen(DONE, DONE, True, False))
        self.assertFalse(self.unseen(DONE, DONE, True, True))

    def test_checked_rows_stay_clear(self):
        self.assertFalse(self.unseen(DONE, DONE, False, False))

    def test_rows_already_done_at_launch_count_as_seen(self):
        self.assertFalse(self.unseen(UNKNOWN, DONE, False, False))

    def test_working_or_idle_rows_are_never_unseen(self):
        self.assertFalse(self.unseen(DONE, WORKING, True, False))
        self.assertFalse(self.unseen(DONE, IDLE, True, False))


if __name__ == "__main__":
    unittest.main()
