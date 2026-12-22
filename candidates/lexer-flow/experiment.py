"""Measure source compiler service separately from the stock Rust oracle."""

import os
from pathlib import Path
import runpy
import secrets
import shutil
from statistics import median
import struct
import subprocess
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
graph = SimpleNamespace(
    **runpy.run_path(str(HERE.parent / "lexer-source-graph/experiment.py"))
)
raw = graph.raw
require = raw.require
OUT = raw.ROOT / "runs/lexer-flow"
SIZE = graph.base.verify.SIZE + graph.contracts.SIZE
MODES = ("cpu-indexed", "parallel")
METHODS = {
    **dict.fromkeys(
        ("line_comment", "block_comment", "whitespace", "ident", "raw_ident"),
        "kind(value)",
    ),
    **dict.fromkeys(
        (
            "single_quoted_string",
            "double_quoted_string",
            "eat_decimal_digits",
            "eat_hexadecimal_digits",
        ),
        "[value as u64,0,0]",
    ),
    "float_exponent": "[value.is_err() as u64,0,0]",
    "eat_literal_suffix": "{let () = value; [0;3]}",
}


def source(root, case):
    folder = root / case
    shutil.copytree(
        graph.base.unicode_source("rustc_lexer", "0.1.0").parent, folder / "src"
    )
    file = folder / "src/lib.rs"
    if case != "original":
        text = file.read_text()
        start = text.index("fn eat_decimal_digits")
        end = text.index("fn eat_hexadecimal_digits")
        fn = text[start:end]
        if case == "edit":
            fn = fn.replace("has_digits", "seen_" + secrets.token_hex(4)).replace(
                "'0'..='9'", "'0'..='" + secrets.choice("23456") + "'"
            )
        elif case == "broken":
            fn = fn.replace("has_digits = true", "has_digits = 1usize")
        else:
            raise ValueError(case)
        require(fn != text[start:end], case)
        file.write_text(text[:start] + fn + text[end:])
    return folder


def method_key(body):
    return body["path"] if body["kind"] in ("Fn", "Closure") else body["name"]


def check_object(folder, product):
    obj = folder / "native.o"
    symbols = subprocess.check_output(
        ["nm", "-g", "--defined-only", "-S", obj], text=True
    ).splitlines()
    owners = product["owners"]
    expected = [
        (4 * b["word"], 4 * b["words"], "T", f"raw_{i:03}")
        for i, b in enumerate(owners, 1)
        if b["symbol"]
    ]
    require(
        [
            (int(a, 16), int(size, 16), kind, name)
            for a, size, kind, name in map(str.split, symbols)
        ]
        == expected,
        symbols,
    )
    # The private ELF puts text last. Check actual signed BL and ADR immediates
    # against every direct edge recorded by the device before linking.
    code = struct.unpack(
        f"<{product['words']}I", obj.read_bytes()[-4 * product["words"] :]
    )
    calls = {}
    for b in owners:
        if not b["ir"] or b["ir"][0][0] != 80:
            continue
        emitted = []
        for pc in range(b["word"], b["word"] + b["words"]):
            if code[pc] >> 26 == 0b100101:
                delta = code[pc] & 0x3FFFFFF
                emitted.append((False, pc + (delta ^ 0x2000000) - 0x2000000))
            elif code[pc] & 0x9F000000 == 0x10000000:
                require(code[pc] & 0x6000001F == 0, "unaligned or non-x0 ADR")
                delta = (code[pc] >> 5) & 0x7FFFF
                emitted.append((True, pc + (delta ^ 0x40000) - 0x40000))
        destinations = [(x[3] == 4, x[4]) for x in b["ir"] if x[0] == 15]
        require(
            b["words"] > 0
            and emitted == [(ref, owners[k - 1]["word"]) for ref, k in destinations],
            b["path"],
        )
        calls[method_key(b)] = [owners[k - 1]["path"] for _, k in destinations]
    return calls


def compile_case(
    folder, case, *, output=OUT, methods=METHODS, dependents=(), extra_generated=0
):
    groups = []
    checksum = None
    for i in range(6 if case == "original" else 1):
        d = folder
        if i:
            d = folder.parent / f"repeat-{i}"
            shutil.copytree(folder / "src", d / "src")
        group = {}
        for mode in MODES[:: 1 if i % 2 else -1]:
            group[mode] = raw.launch(
                mode, d, 16 if case == "original" else 3, output=output, response=SIZE
            )
            digest = raw.sha((d / (mode + ".bin")).read_bytes())
            if not checksum:
                checksum = digest
            require(digest == checksum, (case, i, mode))
        groups.append(group)
    product = graph.decode(raw, folder, "parallel")
    require(
        product["body_count"] == product["parsed"] == 74 + extra_generated
        and product["generated"] == 21 + extra_generated
        and not product["error"],
        case,
    )
    raw.write(folder / "product.json", product)
    owners = product["owners"]
    bindings = {}
    for i, b in enumerate(owners, 1):
        if not b["ir"] or b["ir"][0][0] != 80:
            continue
        name = method_key(b)
        path = name if b["kind"] in ("Fn", "Closure") else "{impl#1}::" + name
        require(b["path"] == path and name not in bindings, name)
        bindings[name] = f"raw_{i:03}"
        for op, _, _, _, target, _ in b["ir"]:
            if op == 15:
                require(
                    0 < target <= len(owners) and owners[target - 1]["symbol"],
                    (name, target),
                )
            if op in (16, 17, 81, 82, 90, 91):
                require(0 < target < b["nir"], (name, target))
    expected = set(methods)
    if case == "broken":
        expected -= {"float_exponent", "eat_decimal_digits", *dependents}
        for name in dependents:
            failed = next(b for b in owners if method_key(b) == name)
            require(failed["status"] == "dependency" and not failed["symbol"], name)
        failed = next(b for b in owners if b["name"] == "eat_decimal_digits")
        require(
            failed["status"] == "type"
            and failed["at"]
            == (folder / "src/lib.rs").read_bytes().index(b"1usize", failed["start"]),
            case,
        )
        require(
            next(b for b in owners if b["name"] == "float_exponent")["status"]
            == "dependency",
            case,
        )
    require(
        set(bindings) == expected
        and product["accepted"] == 39 + extra_generated + len(expected),
        bindings,
    )
    return dict(
        sources=[raw.sha(f) for f in raw.inputs(folder / "src")],
        response=checksum,
        accepted=product["accepted"],
        words=product["words"],
        object=product["object"],
        calls=check_object(folder, product),
        bindings=bindings,
        groups=groups,
        warm_us={m: median(g[m]["median_ns"] for g in groups) / 1000 for m in MODES},
        trap=graph.base.trap(folder, output),
    )


def compare(folder, row, xid):
    require([raw.sha(f) for f in raw.inputs(folder / "src")] == row["sources"], folder)
    flags = [
        raw.control.RUSTC,
        "--edition=2018",
        "-O",
        "-Cdebug-assertions=no",
        "--cap-lints=allow",
        "--extern",
        f"unicode_xid={xid}",
    ]
    if folder.name == "broken":
        result, _ = raw.stock(
            folder, "reject", flags + ["--crate-type=lib", "src/lib.rs"], fail=True
        )
        require(b"E0308" in result.stderr, result.stderr)
        return
    decl = []
    checks = []
    for name, expr in METHODS.items():
        decl.append(
            f'#[link_name="{row["bindings"][name]}"] pub fn {name}(c:*mut u64,n:usize,r:*mut u64);'
        )
        checks.append(
            f'check("{name}",native::{name},|c| {{let value=c.{name}(); {expr}}});'
        )
    code = (
        (HERE / "probe.rs")
        .read_text()
        .replace("// BRIDGE", graph.base.client.BRIDGE)
        .replace("// DECLARATIONS", "\n".join(decl))
        .replace("// CHECKS", "\n".join(checks))
    )
    (folder / "probe.rs").write_text(code)
    require(raw.sha((folder / "native.o").read_bytes()) == row["object"], folder)
    raw.stock(
        folder, "link", flags + ["probe.rs", "-Clink-arg=native.o", "-o", "probe"]
    )
    observed, _ = raw.stock(folder, "calls", [folder / "probe"])
    lines = observed.stdout.decode().splitlines()
    row["counts"] = {
        name: sum(line.startswith(name + " ") for line in lines) for name in METHODS
    }
    require(
        set(row["counts"].values()) == {39} and len(lines) == 39 * len(METHODS),
        row["counts"],
    )
    return lines


def method_changes(original, edit):
    return {a.split()[0] for a, b in zip(original, edit, strict=True) if a != b}, {}


def main(
    *,
    output=OUT,
    prepare=source,
    compile_source=compile_case,
    trace_extra=12,
    check_trace=None,
    oracle=compare,
    changes=method_changes,
    expected_changes=("eat_decimal_digits", "float_exponent"),
    experiment=None,
):
    root = Path(
        tempfile.mkdtemp(dir=OUT.parent, prefix=(experiment or output.name) + "-")
    )
    print(root)
    identity = raw.control.preflight()
    cpus = os.sched_getaffinity(0)
    core = max(
        cpus,
        key=lambda i: int(
            Path(f"/sys/devices/system/cpu/cpu{i}/cpu_capacity").read_text()
        ),
    )
    raw.write(root / "identity.json", dict(**identity, core=core))
    workers = {m: raw.sha((output / m).read_bytes()) for m in ("cpu", "gpu")}
    os.sched_setaffinity(0, {core})
    cases = {}
    for case in ("original", "edit", "broken"):
        row = cases[case] = compile_source(prepare(root, case), case)
        print(case, row["accepted"], row["warm_us"])
    trace = raw.profile(
        root,
        "parallel",
        output=output,
        response=SIZE,
        extra=trace_extra,
        reference="cpu-indexed",
    )
    if check_trace:
        check_trace(trace)
    os.sched_setaffinity(0, cpus)
    xid = root / "libunicode_xid.rlib"
    raw.stock(
        root,
        "xid",
        [
            raw.control.RUSTC,
            "--edition=2015",
            "--crate-name=unicode_xid",
            "--crate-type=lib",
            "-O",
            "-Cembed-bitcode=no",
            "--cfg",
            'feature="default"',
            graph.base.unicode_source("unicode-xid", "0.2.6"),
            "-o",
            xid,
        ],
    )
    results = {k: oracle(root / k, v, xid) for k, v in cases.items()}
    changed, detail = changes(results["original"], results["edit"])
    require(
        changed == set(expected_changes)
        and cases["original"]["object"] != cases["edit"]["object"],
        changed,
    )
    require(
        identity == raw.control.preflight()
        and all(raw.sha((output / m).read_bytes()) == v for m, v in workers.items()),
        "input drift",
    )
    raw.write(
        root / "results.json",
        dict(
            cases=cases, trace=trace, changed=sorted(changed), workers=workers, **detail
        ),
    )
    print(root / "results.json")


if __name__ == "__main__":
    main()
