"""Freeze generated inputs before timing and audit generated code outside timing."""

from pathlib import Path
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-executable"))
import experiment as ex
from experiment import require, programs, inspect_elf, sha

REGISTERED = (8, 32, 64)


def graph(size):
    require(type(size) is int and size in REGISTERED, ("unregistered model count", size))
    return {f"model{i}": i for i in range(size)}


BINS = graph(8)
EDIT = "model3"
MODES = ["stock", "disabled", "cpu", "serial", "gpu"]
NATIVE = MODES[2:]
COMMAND = [
    "cargo",
    "build",
    "--release",
    "--frozen",
    "--bins",
    "-j8",
    "--message-format=json-render-diagnostics",
]
DRIVER = ex.DRIVER.with_name("executable-driver")


def source(root, name):
    return root / "project/src/bin" / (name + ".rs")


def prepare(prefix="executable-cargo", *, modes=MODES, edit=EDIT, persistent=3, model_count=8):
    bins = graph(model_count)
    root = ex.setup(prefix, DRIVER)
    project = root / "project"
    (project / "src/bin").mkdir(parents=True)
    (project / "Cargo.toml").write_text("""[package]
name = "models"
version = "0.1.0"
edition = "2021"

[profile.release]
codegen-units = 1
""")
    (project / "Cargo.lock").write_text(
        'version = 4\n\n[[package]]\nname = "models"\nversion = "0.1.0"\n'
    )
    sizes = {}
    for name, i in bins.items():
        text = programs.models(i)
        require(
            len(text) < 256 * 1024
            and text.count("fn ") == 1024
            and text.count("while ") == 512,
            name,
        )
        source(root, name).write_text(text)
        sizes[name] = dict(
            seed=programs.SEED + i, source_bytes=len(text), digest=sha(text.encode())
        )
    ex.write(
        root / "design.json",
        dict(
            command=COMMAND,
            inputs=sizes,
            modes=modes,
            slots=8,
            cold=1,
            persistent=persistent,
            mask=ex.MASK,
            edit=edit,
        ),
    )
    return root


def mutate(root, state):
    path = source(root, EDIT)
    orig = programs.models(BINS[EDIT])
    new = orig.replace("let mut x = n + 511;", "let mut x = n + 512;")
    bad = new.replace("model1022(n)", "unknown_fn(n)")
    require(len({orig, new, bad}) == 3, "bad edit")
    path.write_text({"edited": new, "invalid": bad, "repair": orig}[state])
    (root / (state + ".rs")).write_text(path.read_text())


def count_leaves(root, name, raw):
    """Replace all leaf bodies by unique return bitmaps, eight 64-leaf panels.
    Each result depends on all 64 calls in its panel and the original add tree.
    The original unmodified binary is independently run on five inputs.
    """
    offsets = {}
    inspect_elf.inspect(raw, source(root, name).read_text(), name, offsets=offsets)
    test = root / ("panel-" + name)
    outputs = []
    for panel in range(8):
        changed = bytearray(raw)
        for i in range(512):
            at, size = offsets["model" + str(511 + i)]
            require(size >= 8, size)
            part = i % 64
            value = 1 << (part % 16) if i // 64 == panel else 0
            movz = 0xD2800000 | ((part // 16) << 21) | (value << 5)
            struct.pack_into("<II", changed, at, movz, 0xD65F03C0)
        test.write_bytes(changed)
        test.chmod(0o755)
        p = subprocess.run([test], capture_output=True, check=True, timeout=5)
        require(
            p.stdout == b"18446744073709551615\n" and not p.stderr, (name, panel, p)
        )
        outputs.append(p.stdout.decode())
    test.unlink()
    return outputs
