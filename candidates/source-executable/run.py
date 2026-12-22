"""Measure complete fresh executables with and without a persistent compiler."""

from contextlib import ExitStack
from statistics import median
import random
import resource
import signal
import struct
import subprocess

from experiment import (
    CLOCK,
    DRIVER,
    MASK,
    check,
    control,
    execute,
    inspect_elf,
    programs,
    require,
    service,
    setup,
    sha,
    trace,
    validate,
    write,
    request,
    graph,
)


def build(folder, src, mode, srv, *, bad=False):
    crate = src.stem
    folder.mkdir()
    dest = folder / crate
    env = check.env_for(folder)
    if srv:
        srv.check_identity()
        count = len(srv.rows())
        env.update(srv.env, GPU_SSA_MASK=str(MASK))
        command = [DRIVER, crate, src, dest]
    else:
        command = [
            control.RUSTC,
            src,
            "--edition=2021",
            "-Copt-level=3",
            "-Ccodegen-units=1",
            "--crate-name",
            crate,
            "-o",
            dest,
        ]
    start = CLOCK()
    p = subprocess.run(command, capture_output=True, env=env, timeout=120)
    wall = CLOCK() - start
    stderr = p.stderr.decode()
    (folder / "stderr").write_text(stderr)
    result = dict(mode=mode, wall_ns=wall, command=command, status=p.returncode)
    if srv:
        row = srv.completed(count + 1)[-1]
        result.update(row=row)
    source = src.read_text()
    if bad:
        require(
            p.returncode
            and not dest.exists()
            and "SRC6 diagnostic=" in stderr
            and row["request"] == graph.fingerprint(request(crate, source))
            and row["elf"] == 16,
            (folder, stderr),
        )
    else:
        require(not p.returncode and dest.is_file(), (folder, stderr))
        raw = dest.read_bytes()
        if srv:
            result["elf"] = validate(row, crate, source, raw)
            require(
                stderr.strip()
                == f"SRC6 crate={crate} nonce={row['nonce']} request={row['request']} object={row['object']} bytes={len(raw)}",
                stderr,
            )
        result.update(
            size=len(raw),
            digest=sha(raw),
            **execute(dest, 0 if crate == "models" else None),
        )
    write(folder / "result.json", result)
    return result


def wrong_target(folder, src, meta):
    exe = folder / src.stem
    raw = bytearray(exe.read_bytes())
    # Redirect the first body call back to shop. A valid function address
    # alone is insufficient to validate the original inventory graph.
    start = meta["target"]
    for at in range(start, len(raw), 4):
        word = struct.unpack_from("<I", raw, at)[0]
        if word >> 26 == 0b100101:
            struct.pack_into(
                "<I", raw, at, 0x94000000 | ((start - at) // 4 & 0x3FFFFFF)
            )
            try:
                inspect_elf.inspect(raw, src.read_text(), src.stem)
            except ValueError as exc:
                require(str(exc) == "inventory calls", exc)
            else:
                raise AssertionError("recursive call mutation undetected")
            struct.pack_into("<I", raw, at, word)
            break
    else:
        raise AssertionError("missing inventory call")
    # Replace BL to the root by a breakpoint. Require both independent checks.
    struct.pack_into("<I", raw, meta["entry_call"], 0xD4200000)
    try:
        inspect_elf.inspect(raw, src.read_text(), src.stem)
    except ValueError:
        pass
    else:
        raise AssertionError("entry call corruption undetected")
    bad = folder / "corrupt"
    bad.write_bytes(raw)
    bad.chmod(0o755)
    p = subprocess.run([bad], capture_output=True, timeout=5)
    require(p.returncode == -signal.SIGTRAP, p)
    return p.returncode


def compare(batch):
    require(batch["cpu"]["digest"] == batch["gpu"]["digest"], "native mismatch")
    require(
        all(v["outputs"] == batch["stock"]["outputs"] for v in batch.values()),
        "stock mismatch",
    )


def run():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    root = setup("source-executable")
    original = programs.inventory()
    sources = {
        "models": programs.models(),
        "inventory": original,
        "changed": original.replace("n * 5", "n * 13"),
    }
    bad = {
        "missing": original.replace("shop(std", "absent(std"),
        "unsupported": original.replace("println!", "eprintln!"),
        "borrow": programs.borrow(),
        "signature": programs.main("shop") + "fn shop(n: u32) -> u32 { n }\n",
    }
    for crate, source in {**sources, **bad}.items():
        (root / (crate + ".rs")).write_text(source)
    rng = random.Random(programs.SEED)
    modes = ["stock", "cpu", "gpu"]
    summary = {}
    for crate in sources:
        src = root / (crate + ".rs")
        folder = root / crate
        folder.mkdir()
        groups = {}
        with ExitStack() as stack:
            servers = {
                m: stack.enter_context(service(folder / m, m, 1))
                for m in modes
                if m != "stock"
            }
            for group in ("cold", "0", "1", "2"):
                batch = groups[group] = {}
                for mode in rng.sample(modes, len(modes)):
                    path = folder / (group + "-" + mode)
                    srv = servers.get(mode)
                    result = batch[mode] = build(path, src, mode, srv)
                    if group == "cold":
                        result["cold_ns"] = result["wall_ns"] + (
                            srv.stats["startup_ns"] if srv else 0
                        )
                compare(batch)
            if crate == "inventory":
                for m, srv in servers.items():
                    for invalid in bad:
                        build(
                            folder / (m + "-" + invalid),
                            root / (invalid + ".rs"),
                            m,
                            srv,
                            bad=True,
                        )
                summary["trap"] = wrong_target(
                    folder / "2-gpu", src, batch["gpu"]["elf"]
                )
        with service(folder / "profile", "gpu", 1, True) as traced:
            test = build(folder / "profile-gpu", src, "gpu", traced)
            require(test["digest"] == batch["gpu"]["digest"], "trace differs")
        profile = trace(traced, test["wall_ns"])
        write(folder / "trace.json", profile)
        warm = [groups[g] for g in ("0", "1", "2")]
        results = summary[crate] = dict(
            cold_ms={m: groups["cold"][m]["cold_ns"] / 1e6 for m in modes},
            warm_ms={m: median(b[m]["wall_ns"] for b in warm) / 1e6 for m in modes},
            paired={
                m: [b[m]["wall_ns"] / b["gpu"]["wall_ns"] for b in warm]
                for m in modes[:-1]
            },
            elf=batch["gpu"]["elf"],
            stages_ns=profile["totals_ns"],
            outputs=batch["gpu"]["outputs"],
        )
        print(crate, results, flush=True)
    require(
        summary["changed"]["outputs"] != summary["inventory"]["outputs"], "edit inert"
    )
    write(root / "summary.json", summary)


if __name__ == "__main__":
    run()
