"""Recompile outside the Cargo driver with allocation-level memory checking."""

from pathlib import Path
import struct
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "source-executable"))
import experiment as ex
from experiment import require, programs, inspect_elf


def redirect(file, name, text):
    raw = bytearray(file.read_bytes())
    offsets = {}
    meta = inspect_elf.inspect(raw, text, name, offsets=offsets)
    begin, size = offsets["model255"]
    first, _ = offsets["model511"]
    second, _ = offsets["model512"]
    for at in range(begin, begin + size, 4):
        word = struct.unpack_from("<I", raw, at)[0]
        if word >> 26 == 0b100101 and inspect_elf.branch_target(at, word) == first:
            struct.pack_into(
                "<I", raw, at, 0x94000000 | (((second - at) // 4) & 0x3FFFFFF)
            )
            break
    else:
        raise AssertionError("expected first leaf")
    try:
        inspect_elf.inspect(raw, text, name)
    except ValueError as err:
        require("call tree" in str(err), err)
    else:
        raise AssertionError("wrong callee undetected")
    changed = file.with_suffix(".redirect")
    changed.write_bytes(raw)
    changed.chmod(0o755)
    outputs = ex.execute(changed)["outputs"]
    require(any(outputs[n] != programs.value(n) for n in outputs), "mutation inert")
    return dict(
        elf=meta, offset=at, original=first, redirect=second, changed_outputs=outputs
    )


def main():
    root = Path(
        tempfile.mkdtemp(dir=ex.control.ROOT / "runs", prefix="executable-audit-")
    )
    worker = ex.check.WORKER
    version = ex.control.output(worker, "--version")
    require(version == ex.control.worker_sources(), "rebuild worker")
    print(root, flush=True)
    name = "model0"
    text = programs.models()
    packet = ex.request(name, text)
    (root / "input.src6").write_bytes(packet)
    report = dict(version=version, tool=ex.sha(worker.read_bytes()))
    for mode in ("gpu", "scan"):
        env = ex.check.env_for(root)
        env.update(GPU_SSA_MASK=str(ex.MASK), GPU_SOURCE_SCAN=str(int(mode == "scan")))
        log = root / (mode + ".log")
        cmd = [
            "compute-sanitizer",
            "--tool",
            "memcheck",
            "--error-exitcode",
            "42",
            "--log-file",
            log,
            worker,
        ]
        p = subprocess.run(cmd, input=packet, capture_output=True, env=env, timeout=240)
        (root / (mode + ".stderr")).write_bytes(p.stderr)
        require(
            not p.returncode and "ERROR SUMMARY: 0 errors" in log.read_text(),
            (mode, p.returncode, log),
        )
        raw = p.stdout[:-16]
        receipt = struct.unpack("<QQ", p.stdout[-16:])
        require(
            [f"{x:016x}" for x in receipt]
            == [ex.graph.fingerprint(z) for z in (packet, raw)],
            mode,
        )
        file = root / mode
        file.write_bytes(raw)
        file.chmod(0o755)
        report[mode] = dict(digest=ex.sha(raw), command=cmd, **ex.execute(file, 0))
        print(mode, report[mode]["digest"], flush=True)
    require(report["scan"]["digest"] == report["gpu"]["digest"], "compiler drift")
    report["redirect"] = redirect(root / "scan", name, text)
    ex.write(root / "device.json", report)


if __name__ == "__main__":
    main()
