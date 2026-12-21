"""Generated Rust calibration pipelines. Python computes every expected output independently."""
from pathlib import Path
import random
import subprocess

LIBRARIES = tuple(f"sensor{i}" for i in range(8))
CHANNELS = 48
STAGES = 16
SEED = 520023
INPUTS = (0, 571, 12345678, 0xFFFF_FFFF_FFFF_FFF0)
MASK = (1 << 64) - 1


def library(index):
    rng = random.Random(SEED + index)
    lines, expected = [], {value: [] for value in INPUTS}
    for channel in range(CHANNELS):
        # Each stage adjusts a u64 signal above or below a computed threshold.
        thresholds = []
        values = {value: value for value in INPUTS}
        for stage in range(STAGES):
            i = channel * STAGES + stage
            delta = rng.randrange(1, 2000)
            threshold = delta + (thresholds[-1] if stage else 0)
            thresholds.append(threshold)
            expr = f"T{i-1} + {delta}" if stage else str(delta)
            for x, y in values.items():
                values[x] = ((y - threshold) * 3 if y >= threshold else y + threshold) & MASK
            public = "pub " if stage == STAGES - 1 else ""
            arg = f"    let y = step{i-1}(x);" if stage else "    let y = x;"
            # Both calls and constants point forward in the final file.
            lines.append(f"""const T{i}: u64 = {expr};
{public}fn step{i}(x: u64) -> u64 {{
{arg}
    if y >= T{i} {{ (y - T{i}) * 3 }} else {{ y + T{i} }}
}}
""")
        for x in INPUTS:
            expected[x].append(values[x])
    return "".join(reversed(lines)), expected


def workspace(path: Path, env):
    path.mkdir()
    manifest = """[package]
name="driver"
version="0.1.0"
edition="2021"
[workspace]
[profile.release]
codegen-units=1
lto=false
[[bin]]
name="driver"
path="main.rs"
[dependencies]
"""
    main = """use std::io::Write;
fn main() {
    let x: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let mut out = Vec::new();
"""
    expected = {value: bytearray() for value in INPUTS}
    for index, name in enumerate(LIBRARIES):
        code, result = library(index)
        directory = path / name
        directory.mkdir()
        (directory / "lib.rs").write_text(code)
        (directory / "Cargo.toml").write_text(
            f'[package]\nname="{name}"\nversion="0.1.0"\nedition="2021"\n[lib]\npath="lib.rs"\n'
        )
        manifest += f'{name}={{path="{name}"}}\n'
        functions = ",".join(f"{name}::step{i}" for i in range(STAGES-1, CHANNELS*STAGES, STAGES))
        main += f"    for f in [{functions}] {{ out.extend_from_slice(&f(x).to_le_bytes()); }}\n"
        for x, values in result.items():
            for value in values:
                expected[x].extend(value.to_bytes(8, "little"))
    (path / "Cargo.toml").write_text(manifest)
    (path / "main.rs").write_text(main + "    std::io::stdout().write_all(&out).unwrap();\n}\n")
    subprocess.run(["cargo", "generate-lockfile", "--offline"], cwd=path, env=env, check=True)
    return expected
