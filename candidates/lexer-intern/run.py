"""Private compiler session fed only the original sources, projection and GPU reply."""

from pathlib import Path
import argparse
import re
import runpy
from statistics import median
import secrets

from mutations import Reader, mutations

HERE = Path(__file__).resolve().parent
runtime = runpy.run_path(str(HERE.parent / "lexer-runtime-mir/run.py"))
from inputs import FORK, control, invoke, require, sha, write

DEV = control.FORK / "build/host/stage1/bin/rustc"
POLICIES = ("typed", "resolved")


def compile_one(
    root, tool, case, policy, tag, *, bad=None, probe=None, stale=False, adapter=False
):
    base = root / case
    packet = base / policy
    original = (packet / "gpu.o").read_bytes()
    out = packet / "intern" / tag
    out.mkdir(parents=True)
    obj = packet / "gpu.o"
    if adapter:
        # Time the previous LPB1 metadata policy separately. It only uses
        # the ELF prefix and still publishes four host-generated forwarders.
        obj = out / "adapter.o"
        obj.write_bytes(Reader(original).elf)
    if bad is not None:
        obj = out / "changed.o"
        obj.write_bytes(bad)
    if stale:
        obj = root / "edited" / policy / "gpu.o"
    env = runtime["lib"]["wrapper"].publication(
        dict(policy=policy, pin=control.PIN[:9]),
        obj,
        packet / "input.qin",
        packet / "stamp",
    )
    if not adapter:
        env["RUSTC_GPU_INTERN"] = "1"
    if probe:
        env["RUSTC_GPU_ITERATOR_PROBE"] = probe
    command = [
        tool,
        base / "src/lib.rs",
        "--crate-name=rustc_lexer",
        "--edition=2018",
        "-Copt-level=3",
        "-Ccodegen-units=1",
        "-Cpanic=unwind",
        "-Cembed-bitcode=no",
        "--cap-lints=allow",
        "--extern",
        f"unicode_xid={root}/libunicode_xid.rlib",
        "--crate-type=rlib",
        "--sysroot",
        control.SYSROOT,
        "-Zmetadata-crate-hash",
        "--out-dir",
        out,
        "--emit=metadata",
    ]
    if not adapter:
        command.append("-Zvalidate-mir")
    reject = bad is not None or probe or stale
    us, stderr = invoke(out, "session", command, extra=env, code=int(bool(reject)))
    if adapter:
        meta = out / "librustc_lexer.rmeta"
        require(meta.is_file() and not list(out.glob("*.rlib")), out)
        times = {k: int(v) for k, v in re.findall(r"(\w+_us)=(\d+)", stderr)}
        require("metadata_us" in times and "GPU LRM1" not in stderr, stderr)
        return dict(wall_us=us, metadata_bytes=meta.stat().st_size, **times)
    require(not list(out.glob("*.rmeta")) and not list(out.glob("*.rlib")), out)
    if reject:
        reason = {
            "typeck": "host body type check",
            "mir": "host MIR construction",
            "cleanup": "LRM1 cleanup edge",
            "literal": "LRM1 literal identity",
            "parent": "LRM1 owner parent or root identity",
            "stale": "LPB1 stale input",
        }[tag.split("-")[-1]]
        require(reason in stderr and "GPU LRM1 bodies=" not in stderr, stderr[-700:])
        return dict(error=stderr[-700:])
    r = Reader(original)
    expected = {
        owner: dict(
            parent=b.parent,
            root=b.root,
            blocks=len(b.code),
            locals=len(b.locals),
            calls=sum(x.op == 12 for x in b.code.values()),
            validated=1,
        )
        for owner, b in r.bodies.items()
    }
    require(len(expected) == 35 and set(r.scalars) == {9}, out)
    seen = {}
    for line in stderr.splitlines():
        if line.startswith("GPU LRM1 owner="):
            fields = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", line)}
            owner = fields.pop("owner")
            require(
                owner in expected
                and owner not in seen
                and expected[owner].items() <= fields.items(),
                line,
            )
            seen[owner] = fields
    require(
        set(seen) == set(expected),
        (out, "missing or unexpected owner", set(expected) - set(seen)),
    )
    ((intern, validation),) = re.findall(
        r"^GPU LRM1 bodies=35 scalar=9 allocations=53 intern_us=(\d+) validation_us=(\d+) published=0$",
        stderr,
        re.M,
    )
    return dict(
        intern_us=int(intern),
        validation_us=int(validation),
        wall_us=us,
        owners=seen,
        packet=sha(original),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--development",
        type=Path,
        help="reuse an existing GX10 projection for dev compiler diagnostics only",
    )
    opt = parser.parse_args()
    tool = DEV if opt.development else FORK
    root = opt.development.resolve() if opt.development else runtime["main"]()
    serial = secrets.token_hex(5)
    report = dict(
        tool=tool,
        tool_sha=sha(tool.read_bytes()),
        private_session=True,
        metadata_published=False,
        development=bool(opt.development),
    )
    print(root, serial, flush=True)
    for case in ("original", "edited"):
        for policy in POLICIES:
            tag = f"{case}-{policy}"
            rows = [
                compile_one(root, tool, case, policy, f"{serial}-{i}")
                for i in range(1 if opt.development else 3)
            ]
            result = report[tag] = dict(
                intern_us=median(r["intern_us"] for r in rows),
                validation_us=median(r["validation_us"] for r in rows),
                wall_us=median(r["wall_us"] for r in rows),
                samples=rows,
            )
            print(tag, result["intern_us"], result["wall_us"], flush=True)
            result["adapter_control"] = compile_one(
                root, tool, case, policy, serial + "-adapter", adapter=True
            )
            if case == "original":
                raw = (root / case / policy / "gpu.o").read_bytes()
                negatives = result["negatives"] = {}
                variants = {k: dict(bad=v) for k, v in mutations(raw).items()}
                variants.update(
                    typeck=dict(probe="typeck"),
                    mir=dict(probe="mir"),
                    stale=dict(stale=True),
                )
                for label, kwargs in variants.items():
                    negatives[label] = compile_one(
                        root, tool, case, policy, serial + "-" + label, **kwargs
                    )
            write(root / ("intern-" + serial + ".json"), report)


if __name__ == "__main__":
    main()
