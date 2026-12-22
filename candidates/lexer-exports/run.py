"""Publish original runtime bodies, then import in independent stock processes."""

from pathlib import Path
import argparse
import json
import re
import runpy
import secrets
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-intern"))
from mutations import Reader, mutations

runtime = runpy.run_path(str(HERE.parent / "lexer-runtime-mir/run.py"))
lib = runtime["lib"]
from inputs import STOCK, FORK, control, invoke, require, sha, write
import consumers

DEV = control.FORK / "build/host/stage1/bin/rustc"
CLIENT = HERE.parent / "lexer-library/client.rs"


def publication(
    root,
    folder,
    case,
    policy,
    tool,
    obj,
    kind,
    *,
    reject=None,
    probe=None,
    dependency=None,
    packet=None,
    direct_unwind=False,
    attributes=False,
):
    packet = packet or root / case / policy
    folder.mkdir(parents=True)
    env = lib["wrapper"].publication(
        dict(policy=policy, pin=control.PIN[:9]),
        obj,
        packet / "input.qin",
        packet / "stamp",
    )
    env.update(RUSTC_GPU_INTERN="1", RUSTC_GPU_EXPORT="1")
    if direct_unwind:
        env["RUSTC_GPU_INLINE_MIR"] = "specialize" if direct_unwind == "specialize" else "1"
    if attributes:
        env["RUSTC_GPU_ATTRIBUTES"] = "1"
    if probe:
        env["RUSTC_GPU_ITERATOR_PROBE"] = probe
    # Match the reference crate flags, with no request to force extra MIR.
    cmd = [
        tool,
        root / case / "src/lib.rs",
        "--crate-name=rustc_lexer",
        "--edition=2018",
        "-Copt-level=3",
        "-Ccodegen-units=1",
        "-Cpanic=unwind",
        "-Cembed-bitcode=no",
        "--cap-lints=allow",
        "--extern",
        f"unicode_xid={dependency or root / 'libunicode_xid.rlib'}",
        "--crate-type=rlib",
        "--sysroot",
        control.SYSROOT,
        "-Zmetadata-crate-hash",
        "-Zvalidate-mir",
        "--out-dir",
        folder,
        "--emit=" + kind,
    ]
    elapsed, log = invoke(folder, "publish", cmd, extra=env, code=int(bool(reject)))
    meta = folder / "librustc_lexer.rmeta"
    archive = meta.with_suffix(".rlib")
    if reject:
        require(reject in log and not (meta.exists() or archive.exists()), log[-800:])
        return dict(reason=reject, wall_us=elapsed)
    link = kind == "metadata,link"
    expected_symbols = [22, 26, 40, 45, 49, 61, 62, 67, 68] if link else []
    require(f"GPU LRM1 native_only={expected_symbols}" in log, log[-700:])
    r = Reader(obj.read_bytes())
    folded = sum(x.op >= 23 for b in r.bodies.values() for x in b.code.values())
    require(bool(folded) == (direct_unwind == "specialize"), "unexpected specialization")
    require(
        f"phases=Initial,PostCleanup,Optimized required=0 promotions=0 mentions={148-folded} guards=0"
        in log,
        log[-700:],
    )
    require(
        "GPU LRM1 admitted=35" in log and meta.is_file() and archive.exists() == link,
        folder,
    )
    times = {k: int(v) for k, v in re.findall(r"(\w+_us)=(\d+)", log)}
    require(
        {"intern_us", "validation_us", "finish_us", "metadata_us"} <= times.keys(),
        log[-500:],
    )
    row = dict(
        completed_ns=time.monotonic_ns(),
        wall_us=elapsed,
        metadata=sha(meta.read_bytes()),
        **times,
    )
    require(
        sum(x.op == 20 for b in r.bodies.values() for x in b.code.values()) == 14,
        "unlowered discriminants",
    )
    require(
        sum(x.op == 21 for b in r.bodies.values() for x in b.code.values()) == 1,
        "missing device call guard",
    )
    if link:
        member = subprocess.check_output(
            ["ar", "p", archive, "rustc_lexer.resident_gpu.rcgu.o"]
        )
        require(member == r.elf, "archive changed device ELF")
        row.update(archive=sha(archive.read_bytes()))
    return row


def owners(path):
    lines = path.read_text().splitlines()
    return sorted(
        tuple(w[:4] + w[6:]) if w[0] == "body" else tuple(w)
        for line in lines
        if (w := line.split()) and w[0] in ("body", "scalar")
    )


def inspect(root, folder, case, link):
    unit = folder / ("librustc_lexer.rlib" if link else "librustc_lexer.rmeta")
    deps = ["--extern", f"rustc_lexer={unit}", "-L", f"dependency={root}"]
    flags = [STOCK, "--edition=2021", "--emit=metadata", *deps]
    elapsed, _ = invoke(
        folder, "import", [*flags, CLIENT, "-o", folder / "client.rmeta"]
    )
    _, err = invoke(
        folder,
        "escape",
        [*flags, lib["itr"].HERE / "escape.rs", "-o", folder / "bad.rmeta"],
        code=1,
    )
    require("E0597" in err and not (folder / "bad.rmeta").exists(), err)
    original = root / case
    env = json.loads((original / "import-graph.json").read_text())["extra"]
    read_us, _ = invoke(
        folder,
        "import-graph",
        [
            root / "inspect",
            "--sysroot",
            control.SYSROOT,
            "--crate-type=lib",
            root / "empty.rs",
            *deps,
        ],
        extra=env,
    )
    expected = owners(original / "import-graph.out")
    actual = owners(folder / "import-graph.out")
    if not link:
        expected = [w for w in expected if w[0] == "scalar"]
    require(
        expected == actual,
        (folder, set(expected) - set(actual), set(actual) - set(expected)),
    )
    return dict(import_us=elapsed, read_us=read_us, owners=actual)


def trial(root, out, case, policy, tool, obj, originals, *, direct_unwind=False, attributes=False):
    row = {}
    for name, kind in [("metadata", "metadata"), ("link", "metadata,link")]:
        d = out / name
        m = row[name] = publication(root, d, case, policy, tool, obj, kind,
                                    direct_unwind=direct_unwind, attributes=attributes)
        print(d, "wall_us", m["wall_us"], "metadata_us", m["metadata_us"], flush=True)
        m.update(inspect(root, d, case, name == "link"))
    d = out / "link"
    row.update(consumers.compare_allocations(root / case, d))
    clients = lib["clients"](d, root / "libunicode_xid.rlib")
    for tag in ("multi", "novel"):
        require(
            (d / (tag + ".out")).read_bytes()
            == (root / case / (tag + ".out")).read_bytes(),
            (d, tag),
        )
        clients[tag]["specializations"] = consumers.verify(root, originals[tag], d, tag)
    row["helpers"] = consumers.executed(d)
    row["clients"] = clients
    us, _ = invoke(
        d,
        "edited-client",
        [
            STOCK,
            *lib["module"]["PROFILE"],
            HERE.parent / "lexer-runtime-mir/client.rs",
            "--extern",
            f"rustc_lexer={d}/librustc_lexer.rlib",
            "-L",
            f"dependency={root}",
            "-o",
            d / "client",
        ],
    )
    invoke(d, "edited-run", [d / "client"])
    require(
        (d / "edited-run.out").read_bytes()
        == (root / case / "client-output.out").read_bytes(),
        d,
    )
    row["edited_client_us"] = us
    if case == "original":
        rejects = row["negative"] = {}
        altered = out / "libunicode_xid.rlib"
        invoke(
            out,
            "other-dependency",
            [
                STOCK,
                "--edition=2015",
                "--crate-name=unicode_xid",
                "--crate-type=lib",
                "-O",
                "-Cpanic=unwind",
                "-Cembed-bitcode=no",
                "--cfg",
                'feature="default"',
                "-Cmetadata=alternate",
                lib["resolved"]["derive"]["unicode_source"]("unicode-xid", "0.2.6"),
                "-o",
                altered,
            ],
        )
        rejects["dependency"] = publication(
            root,
            out / "dependency",
            case,
            policy,
            tool,
            obj,
            "metadata,link",
            reject="stale projected dependency",
            dependency=altered,
            direct_unwind=direct_unwind,
            attributes=attributes,
        )
        variants = mutations(obj.read_bytes())
        for label, reason in (
            ("parent", "owner parent or root identity"),
            ("cleanup", "cleanup edge"),
            ("literal", "literal identity"),
            ("omit", "missing required body 24"),
            ("typeck", "host body type check"),
            ("mir", "host MIR construction"),
            ("stale", "stale input"),
        ):
            path = obj
            probe = None
            if label in ("parent", "cleanup", "literal"):
                path = out / (label + ".o")
                path.write_bytes(variants[label])
            elif label == "stale":
                path = (
                    obj.with_name(obj.name.replace("original", "edited"))
                    if "original" in obj.name
                    else root / "edited" / policy / "gpu.o"
                )
            else:
                probe = label
            rejects[label] = publication(
                root,
                out / label,
                case,
                policy,
                tool,
                path,
                "metadata,link",
                reject=reason,
                probe=probe,
                direct_unwind=direct_unwind,
                attributes=attributes,
            )
    return row


def cold(root, folder, case, policy):
    # Rebuild from source with the prepared dependency and pinned declaration
    # table. Time the entire path, including process launches and file I/O.
    base = root / case
    packet = base / policy
    typed = policy == "typed"
    tag = "QIN5" if typed else "QIN4"
    source = base / "src/lib.rs"
    args = [
        source,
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
    ]
    trailer = (
        b""
        if typed
        else (packet / "input.qin").read_bytes()[
            (packet / (tag + ".qin")).stat().st_size :
        ]
    )
    timings = {}
    stock = folder / "stock"
    stock.mkdir(parents=True)
    stock_us, _ = invoke(
        stock,
        "compile",
        [
            STOCK,
            *args,
            "-Zmetadata-crate-hash",
            "-Zvalidate-mir",
            "--emit=metadata,link",
            "--out-dir",
            stock,
        ],
    )
    require(
        all((stock / ("librustc_lexer." + ext)).is_file() for ext in ("rlib", "rmeta")),
        stock,
    )
    for mode in ("cpu", "gpu"):
        d = folder / mode
        started = time.monotonic_ns()
        projection = lib["project"](d, args, policy, trailer)
        obj = d / "fresh.o"
        us, _ = invoke(
            d,
            "worker",
            [
                root / "shared" / mode,
                *(["--typed"] if typed else []),
                d / "input.qin",
                obj,
                "1",
            ],
        )
        row = publication(
            root, d / "link", case, policy, FORK, obj, "metadata,link", packet=d
        )
        require(
            obj.read_bytes() == (packet / "gpu.o").read_bytes(),
            "non-reproducible fresh run",
        )
        timings[mode] = dict(
            start_ns=started,
            wall_us=(row["completed_ns"] - started) / 1000,
            worker_us=us,
            projection=projection,
            publication=row,
        )
    m = json.loads((root / "measurements.json").read_text())[case][policy]
    final = m["gpu"]["trace"]["copies"][-1]
    require(final[:2] == [2, m["gpu"]["terminal_bytes"]], final)
    return dict(
        cold=timings,
        warm_cpu_us=m["cpu"]["warm_us"],
        warm_gpu_us=m["gpu"]["warm_us"],
        final_transfer_us=(final[3] - final[2]) / 1000,
        stock_us=stock_us,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--development", type=Path)
    opt = parser.parse_args()
    tool = DEV if opt.development else FORK
    root = opt.development.resolve() if opt.development else runtime["main"](HERE)
    tag = secrets.token_hex(5)
    out = root / ("exports-" + tag)
    out.mkdir()
    report = dict(development=bool(opt.development), compiler=sha(tool.read_bytes()))
    print(out, flush=True)
    for case in ("original", "edited"):
        stock = lib["clients"](root / case, root / "libunicode_xid.rlib")
        report[case] = dict(stock=stock)
        originals = {
            name: consumers.concrete(root, root / case, name)
            for name in ("multi", "novel")
        }
        for policy in ("typed", "resolved"):
            obj = (
                control.ROOT / "runs/dev142" / (case + "-" + policy + "-v3.o")
                if opt.development
                else root / case / policy / "gpu.o"
            )
            row = trial(root, out / case / policy, case, policy, tool, obj, originals)
            if not opt.development:
                row["timing"] = cold(root, out / case / policy / "cold", case, policy)
            report[case][policy] = row
            write(out / "results.json", report)


if __name__ == "__main__":
    main()
