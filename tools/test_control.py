"""Exercise the timing gate on temporary files without touching a real compiler."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import control
import linked
from linked import batch


class WorkerSettingsTest(unittest.TestCase):
    def test_inherited_settings(self):
        flags = dict(GPU_CLEANUP="reset", GPU_BATCH_ORIGINAL_SELECTOR="1",
                     GPU_BATCH_SOCKET="old.sock", FLAT_THREADS="16",
                     RUSTC_GPU_RLIB="unrelated", RUSTC_GPU_BACKEND="wrong")
        # Stop just before the real preflight and inspect what the client inherits.
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, flags), \
                patch.object(batch, "RUNS", Path(temp)), patch("sys.argv", ["linked.py"]), \
                patch.object(batch, "manifest", side_effect=SystemExit("preflight")):
            with self.assertRaisesRegex(SystemExit, "preflight"):
                linked.main()
            self.assertFalse(flags.keys() & os.environ.keys())


class CandidateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        root = path / "rust"
        subprocess.run(["git", "clone", "-q", "--local", control.ROOT, root], check=True)
        (root / ".git/info/exclude").write_text("/build/\n")
        self.source = root / "README.md"
        self.fork = control.source(root)
        sysroot = root / "build/host/stage1"
        compiler = sysroot / "bin/rustc"
        compiler.parent.mkdir(parents=True)
        compiler.write_text(f"#!/usr/bin/env sh\ncase $1 in\n"
                            f"-Vv) echo 'commit-hash: {self.fork['revision']}'\n"
                            "echo 'host: aarch64-unknown-linux-gnu' ;;\n"
                            f"--print) echo '{sysroot}' ;;\nesac\n")
        compiler.chmod(0o755)
        self.lib = sysroot / "lib/rustlib/aarch64-unknown-linux-gnu/lib/libproc_macro-test.rlib"
        self.lib.parent.mkdir(parents=True)
        self.lib.write_bytes(b"library")
        self.driver = sysroot / "lib/librustc_driver-test.so"
        self.driver.write_bytes(b"driver")
        self.record = path / "build.json"
        self.enterContext(patch.object(control, "PIN", self.fork["revision"]))
        self.enterContext(patch.object(batch, "RUSTC", compiler))
        self.enterContext(patch.object(control, "preflight", side_effect=lambda: {"fork": self.fork}))
        self.enterContext(patch.object(control, "verified_worker"))
        self.enterContext(patch.object(batch, "digest"))
        self.record.write_text(json.dumps(control.candidate_identity(compiler, self.fork)))

    def test_driver_at_same_revision(self):
        batch.manifest()
        self.driver.write_bytes(b"other driver")
        with self.assertRaisesRegex(SystemExit, "andidate"):
            batch.manifest()

    def test_library(self):
        self.lib.write_bytes(b"changed")
        with self.assertRaisesRegex(SystemExit, "andidate"):
            batch.manifest()

    def test_sources(self):
        self.source.write_text("changed")
        with self.assertRaisesRegex(SystemExit, "andidate"):
            batch.manifest()

    def test_settings(self):
        with patch.object(control, "BUILD", [*control.BUILD, "--set", "rust.optimize=false"]):
            with self.assertRaisesRegex(SystemExit, "andidate"):
                batch.manifest()

    def test_missing(self):
        self.record.unlink(missing_ok=True)
        with self.assertRaisesRegex(SystemExit, "andidate"):
            batch.manifest()

    def test_override(self):
        for key in ("RUST_BOOTSTRAP_CONFIG", "RUSTFLAGS", "CARGO_PROFILE_RELEASE_OPT_LEVEL",
                    "CARGOFLAGS_NOT_BOOTSTRAP", "CARGO_TARGET_AARCH64_UNKNOWN_LINUX_GNU_RUSTFLAGS",
                    "MAGIC_EXTRA_RUSTFLAGS", "RUSTC_WRAPPER_REAL", "RUSTC_HOST_FLAGS",
                    "RUSTC_LINT_FLAGS", "RUSTC_ADDITIONAL_SYSROOT_PATHS", "RUSTC_BOLT_LINK_FLAGS"):
            with self.subTest(key=key), patch.dict(os.environ, {key: "override"}):
                with self.assertRaisesRegex(SystemExit, key):
                    control.check_build_env()


if __name__ == "__main__":
    unittest.main()
