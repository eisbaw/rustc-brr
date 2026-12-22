"""Freshly prime each edit. Only unchanged dependencies can share device storage."""

import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
from time import monotonic_ns as clock
from types import SimpleNamespace


def replace(g, path, old, new):
    text = path.read_text()
    g.require(text.count(old) == 1, (path, old))
    path.write_text(text.replace(old, new))


def project(g, root, report, case, *, prefix=""):
    work = shutil.copytree(root / "project", root / (prefix + "edit-" + case))
    if case not in (g.XID, g.LEX):
        return work, report, None
    package, version = ("unicode-xid", "0.2.6") if case == g.XID else (g.LEX, "0.1.0")
    src = g.g.check.unicode_source(package, version)
    path = shutil.copytree(src.parents[1], root / (prefix + "private-" + package))
    with (work / "Cargo.toml").open("a") as file:
        file.write(f'\n[patch.crates-io]\n{package} = {{ path = "../{path.name}" }}\n')
    proc = subprocess.run(
        ["cargo", "update", "--offline", "-p", package],
        cwd=work,
        env=g.p.cargo.delivery.build_env(root / "update-target"),
        capture_output=True,
        timeout=30,
    )
    (work / "update.err").write_bytes(proc.stderr)
    g.require(not proc.returncode, proc.stderr[-1200:])
    if case == g.LEX:
        report = dict(
            report,
            configuration=dict(report["configuration"], lib=str(path / "src/lib.rs")),
        )
    return work, report, path


def mutate(g, work, case, path):
    if case in ("leaf", "public"):
        return g.g.corpus.edit(work, g.BIN, case)
    if case == g.LEX:
        replace(g, path / "src/lib.rs", r"'\u{2029}'", r"'\u{202A}'")
    else:
        table = path / "src/tables.rs"
        text = table.read_text()
        start = text.index("static XID_Start_table:")
        end = text.index("];", start)
        pair = r"('\u{aa}', '\u{aa}')"
        g.require(text[start:end].count(pair) == 1, table)
        table.write_text(
            text[:start]
            + text[start:end].replace(pair, pair.replace("aa", "a1"))
            + text[end:]
        )
    return 0


def stock_client(g, target, folder, case):
    # The frozen consumer doesn't expose every change. Ask unmodified Rust
    # to check the scalar type, Unicode lookup and lexer separately.
    deps = target / "release/deps"
    externs = []
    for name in (g.LEX, g.XID, g.BIAS):
        (lib,) = deps.glob(f"lib{name}-*.rlib")
        externs.extend(["--extern", f"{name}={lib}"])
    source = folder / "client.rs"
    source.write_text(
        """use unicode_xid::UnicodeXID;
fn main() {
    let n: WIDTH = bench_input::BIAS;
    println!("{} {} {} {} {}", n, '¡'.is_xid_start(), 'ª'.is_xid_start(),
        rustc_lexer::is_whitespace('\\u{2029}'), rustc_lexer::is_whitespace('\\u{202A}'));
}
""".replace("WIDTH", "u16" if case == "public" else "u32")
    )
    exe = folder / "client"
    proc = subprocess.run(
        [
            g.c.RUSTC,
            "--edition=2021",
            source,
            "-L",
            f"dependency={deps}",
            *externs,
            "-o",
            exe,
        ],
        capture_output=True,
        timeout=60,
    )
    (folder / "import.err").write_bytes(proc.stderr)
    g.require(not proc.returncode, proc.stderr[-1600:])
    observed = g.c.output(exe)
    expected = " ".join(
        map(
            str,
            (
                10 if case == "public" else 1,
                case == g.XID,
                case != g.XID,
                case != g.LEX,
                case == g.LEX,
            ),
        )
    ).lower()
    g.require(observed == expected, (observed, expected))
    return observed


def cargo(
    g, root, report, srv, work, target, tag, child, inherit, expected, reject=False
):
    folder = root / "attempts" / tag
    folder.mkdir()
    env = g.environment(
        report, srv, folder, target, "resolved", 2, child, inherit=inherit
    )
    base = len(srv.rows())
    start = clock()
    proc = subprocess.run(
        report["command"], cwd=work, env=env, capture_output=True, timeout=120
    )
    row = dict(
        tag=tag,
        start_ns=start,
        end_ns=clock(),
        graph_id=child,
        policy="resolved",
        pie=2,
    )
    row["total_ns"] = row["end_ns"] - start
    (folder / "cargo.err").write_bytes(proc.stderr)
    (folder / "cargo.out").write_bytes(proc.stdout)
    events = [
        e
        for e in map(json.loads, proc.stdout.splitlines())
        if e["reason"] == "compiler-artifact"
    ]
    dirty = {e["target"]["name"] for e in events if not e["fresh"]}
    issued = {name for name in g.UNITS if (folder / (name + ".json")).exists()}
    g.require(
        proc.returncode != 0 if reject else proc.returncode == 0,
        (tag, proc.stderr[-1800:]),
    )
    g.require(
        dirty == issued == expected
        and len(events) == 4 - int(reject)
        and {e["target"]["name"] for e in events}
        == set(g.UNITS) - ({g.BIN} if reject else set()),
        (tag, dirty, issued, expected),
    )
    g.require(
        any(
            line.startswith("library ") and g.worker.fields(line)["tag"] == tag
            for line in srv.log.read_text().splitlines()
        )
        == (g.LEX in expected),
        tag,
    )
    if reject:
        g.require(b"changed parent receipt" in proc.stderr, proc.stderr[-1000:])
    if not expected:
        g.require(len(srv.rows()) == base, tag)
    row.update(inherit=inherit, dirty=sorted(dirty), rejected=reject)
    return row, folder, base


def exercise(g, root, report, srv, case, parent):
    from graph_control import open_graph, close_graph, inherit_graph

    work, cfg, private = project(g, root, report, case)
    tag = "prime-" + case
    target = root / "targets" / tag
    exe = target / "release/compiler"
    dirty = {"leaf": set(), "public": {g.BIAS}, g.LEX: {g.LEX}, g.XID: {g.XID, g.LEX}}[
        case
    ] | {g.BIN}
    keep = set(g.UNITS) - dirty
    mask = sum(1 << i for i, n in enumerate((g.LEX, g.XID, g.BIAS)) if n in keep)
    child = parent + 1
    open_graph(srv, parent)
    try:
        prime = g.build(
            root, cfg, srv, tag, project=work, graph_id=parent, attached=True
        )
        origin = root / "attempts" / tag
        if private:
            (selected,) = [
                event["target"]["src_path"]
                for event in map(
                    json.loads, (origin / "cargo.out").read_text().splitlines()
                )
                if event["reason"] == "compiler-artifact"
                and event["target"]["name"] == case
            ]
            g.require(Path(selected) == private / "src/lib.rs", selected)
        if case == "leaf":
            # A reused lexer without its Unicode dependency is not a valid graph.
            errors = srv.path / "stderr"
            previous = errors.stat().st_size
            try:
                inherit_graph(srv, 100, parent, 1)
            except RuntimeError as err:
                g.require(
                    "graph control rejected" in str(err)
                    and b"invalid graph inheritance" in errors.read_bytes()[previous:],
                    err,
                )
                prime["invalid_inheritance_rejected"] = True
            else:
                raise RuntimeError("lexer inherited without Unicode")
        prime["import"] = stock_client(g, target, origin, None)
        noop, _, _ = cargo(
            g, root, cfg, srv, work, target, "noop-" + case, parent, {}, set()
        )
        g.require(g.p.wrapper.digest(exe) == prime["binary"], case)
        inherited = {
            n: dict(
                tag=tag,
                parent=parent,
                sha256=g.p.wrapper.digest(origin / (n + ".json")),
            )
            for n in keep
        }
        inherit_graph(srv, child, parent, mask)
    finally:
        close_graph(srv, parent)
    # Dropping the parent before the build exercises shared allocation lifetime.
    try:
        delta = mutate(g, work, case, private)
        stock = g.build(root, cfg, None, "stock-" + case, project=work, bias=1 + delta)
        ref = root / "targets" / stock["tag"]
        stock["import"] = stock_client(g, ref, root / "attempts" / stock["tag"], case)
        failed = None
        if case == "leaf":
            stale = dict(inherited)
            stale[g.LEX] = dict(stale[g.LEX], sha256="0" * 64)
            failed, _, _ = cargo(
                g,
                root,
                cfg,
                srv,
                work,
                target,
                "reject-" + case,
                child,
                stale,
                set(),
                True,
            )
        row, folder, base = cargo(
            g, root, cfg, srv, work, target, "change-" + case, child, inherited, dirty
        )
        g.verify(
            row,
            srv,
            folder,
            target,
            base,
            10 if case == "public" else 1,
            inherit=inherited,
        )
        g.require(
            set(row["physical"]) == dirty and row["reuploaded_bytes"] == 0, row["tag"]
        )
        g.require(
            f"inherited graph={child} parent={parent} mask={mask}"
            in srv.log.read_text(),
            case,
        )
        g.g.outputs(exe, delta)
        row["import"] = stock_client(g, target, folder, case)
        g.require(row["import"] == stock["import"], case)
        if case == g.XID:
            for binary in (exe, ref / "release/compiler"):
                g.g.corpus.check_output(binary, ["¡"], 3)
                g.g.corpus.check_output(binary, ["ª"], 1)
        if case == "public":
            g.require(g.load(folder / "bench_input.json")["type"] == "u16", case)
        changed = {"leaf": "inner", "public": g.BIAS, g.XID: g.XID, g.LEX: g.LEX}[case]
        g.require(
            row["binary"] != prime["binary"]
            and (
                row["inner"] != prime["inner"]
                if changed == "inner"
                else row["products"][changed] != prime["products"][changed]
            ),
            case,
        )
        print(
            case,
            "changed",
            row["dirty"],
            "inherited",
            sorted(keep),
            row["import"],
            flush=True,
        )
        g.write(folder / "sample.json", row)
        return dict(prime=prime, noop=noop, stock=stock, failed=failed, edited=row)
    finally:
        close_graph(srv, child)


def run(graph, root, report):
    cases = {}
    with graph.service(root, report, "edit-gpu", "gpu") as srv:
        for i, case in enumerate(("leaf", "public", graph.LEX, graph.XID)):
            cases[case] = exercise(graph, root, report, srv, case, 2 * i + 1)
    return dict(cases=cases, service=srv.stats)


if __name__ == "__main__":
    module = Path(__file__).resolve().parents[1] / "graph-resident"
    sys.path.insert(0, str(module))
    graph = SimpleNamespace(**runpy.run_path(str(module / "run.py")))
    root, report = graph.prepare(False)
    report["edits"] = run(graph, root, report)
    graph.write(root / "results.json", report)
