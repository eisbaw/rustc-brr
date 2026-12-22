"""Compile the frozen release package using LRM1 publication and the GPU7 backend."""

import argparse
import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "compiler-program"
sys.path.insert(0, str(BASE))
spec = importlib.util.spec_from_file_location("compiler_program", BASE / "run.py")
program = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = program
spec.loader.exec_module(program)


def rejected(message, check, *args, **kwargs):
    try:
        check(*args, **kwargs)
    except RuntimeError as error:
        if str(error) != message:
            raise
        return message
    raise RuntimeError(f"accepted invalid input, expected {message}")


def escape(folder, archive):
    """A native selector must reject the dangling borrow before backend entry."""
    out = folder / "escape"
    out.mkdir()
    cmd = [
        program.FORK,
        "--crate-name",
        "compiler",
        "--edition=2021",
        "--crate-type=bin",
        "-Copt-level=3",
        program.cargo.ITERATOR / "escape.rs",
        "--extern",
        f"rustc_lexer={archive}",
        "-L",
        f"dependency={archive.parent}",
        "--emit=metadata,link",
        "--out-dir",
        out,
        "--sysroot",
        program.control.SYSROOT,
    ]
    env = program.cargo.delivery.build_env(folder / "unused")
    env.update(program.program_env(program.resident.check.capture(folder)))
    result = subprocess.run(cmd, env=env, capture_output=True, timeout=60)
    (folder / "escape.err").write_bytes(result.stderr)
    program.require(
        result.returncode == 1
        and b"E0597" in result.stderr
        and not any(out.iterdir())
        and not (folder / "request").exists(),
        (folder, result.stderr[-1000:]),
    )
    return dict(command=cmd, error="E0597", backend_requests=0, artifacts=0)


def clients(root, report):
    """Keep the original generic callback controls separate from the native iterator."""
    rows = report["clients"] = {}
    controls = report["guards"] = []
    workers = program.read(root / "identity.json")["workers"]
    crossed = dict(workers, gpu=workers["cpu"])
    controls.append(
        rejected(
            "stale original worker",
            program.check_workers,
            program.control.ROOT / "runs/original-program",
            crossed,
        )
    )
    for mode in ("stock", "resolved-gpu-native", "typed-gpu-native"):
        sample = report["steady"][0][mode]
        deps = root / "targets" / sample["tag"] / "release/deps"
        (archive,) = deps.glob("librustc_lexer-*.rlib")
        (dep,) = deps.glob("libunicode_xid-*.rlib")
        folder = root / "clients" / mode
        folder.mkdir(parents=True)
        shutil.copyfile(archive, folder / "librustc_lexer.rlib")
        row = rows[mode] = program.lib["clients"](folder, dep)
        if mode == "stock":
            stock = archive
            continue
        receipt = sample["receipt"]
        program.require(row["archive"] == receipt["archive"], archive)
        controls.append(
            rejected(
                "stale dependency",
                program.check_dependency,
                stock,
                receipt,
                original_mir=True,
            )
        )
        for case in ("multi", "novel"):
            program.require(
                row[case]["instances"]
                and row[case]["stream"] == rows["stock"][case]["stream"],
                (mode, case),
            )
        row["escape"] = escape(folder, archive)


def main(args):
    root, report = program.setup(original_mir=True)
    if args.smoke:
        spec = (args.policy, args.device, "native")
        with program.session(root, report, "smoke", [spec]) as state:
            report["smoke"] = program.attempt(
                root, report, "smoke-native", spec, state, cold=True
            )
    else:
        from timing import profile_builds

        profile_builds(program, root, report)
        program.experiment(root, report)
        clients(root, report)
    program.write(root / "results.json", report)
    print(root / "results.json", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--smoke", action="store_true", help="one fresh native Cargo build"
    )
    parser.add_argument("--policy", choices=program.POLICIES, default="resolved")
    parser.add_argument("--device", choices=program.DEVICES, default="cpu")
    args = parser.parse_args()
    if not args.smoke and (args.policy != "resolved" or args.device != "cpu"):
        parser.error("--policy and --device select a single --smoke build")
    main(args)
