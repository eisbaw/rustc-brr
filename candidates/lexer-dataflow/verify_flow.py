"""Diagnostic-only comparisons after terminal synchronization and error injection."""

from hashlib import sha256
import json
from pathlib import Path
import runpy
import struct
from time import monotonic_ns

BASE = Path(__file__).resolve().parents[1]
submit = runpy.run_path(str(BASE / "compiler-program/submission.py"))["submit"]
Reader = runpy.run_path(str(BASE / "lexer-runtime-mir/reader.py"))["Reader"]

SECTIONS = (
    "packet typed types parameters bindings captures sites adjustments "
    "info signatures counts failures functions instructions reachable exports locals places"
).split()


def read(g, folder):
    rec = g.load(folder / "rustc_lexer.json")
    data = {}
    with (folder / "facts.bin").open("rb") as f:
        g.require(f.readline() == f"LDF1 {rec['library_nonce']}\n".encode(), folder)
        for key in SECTIONS:
            name, n, width = f.readline().split()
            size = int(n) * int(width)
            g.require(name.decode() == key and 0 < size <= 16 * 1024 * 1024, key)
            data[key] = f.read(size)
            g.require(len(data[key]) == size, key)
        g.require(not f.read(1), folder)
    g.require(
        data["packet"] == (folder / "input.qin").read_bytes()
        and sha256(data["packet"]).hexdigest() == rec["packet"],
        folder,
    )
    return data


def compare(exp, pair):
    g = exp.g
    folders = [exp.root / "attempts" / t["tag"] for t in pair]
    g.parity(pair)
    a, b = [read(g, f) for f in folders]
    for name in SECTIONS:
        if a[name] != b[name]:
            at = next(
                (i for i, (x, y) in enumerate(zip(a[name], b[name])) if x != y),
                min(len(a[name]), len(b[name])),
            )
            raise RuntimeError(("first differing fact", folders, name, at))
    first, second = [(f / "native.o").read_bytes() for f in folders]
    g.require(first == second, folders)
    decoded = Reader(first)
    _, _, _, nodes, owners = struct.unpack_from("<4s4I", a["packet"])
    g.require(
        len(decoded.rows) == owners == 74
        and len(decoded.bodies) == 35
        and len(a["sites"]) == 16 * nodes
        and len(a["counts"]) == 4 * owners
        and not any(a["failures"]),
        folders,
    )
    code = list(struct.iter_unpack("<16I", a["instructions"]))
    # Keep operand position, repeated uses, branch polarity and unwind targets.
    edges = [
        (pc, k, target)
        for pc, x in enumerate(code)
        if x[0]
        for k, target in enumerate(x[10:13])
        if target
    ]
    calls = [(pc, x) for pc, x in enumerate(code) if x[0] == 1]
    blocks = [block for body in decoded.bodies.values() for block in body.code.values()]
    for body in decoded.bodies.values():
        g.require(
            body.entry in body.code
            and all(
                dst in body.code
                for x in body.code.values()
                for dst in (x.normal, x.other, x.unwind)
                if dst
            ),
            body.entry,
        )
    summary = dict(
        owners=owners,
        sites=sum(bool(t) for t, *_ in struct.iter_unpack("<4I", a["sites"])),
        adjustments=sum(struct.unpack(f"<{owners}I", a["counts"])),
        lir_edges=len(edges),
        lir_calls=len(calls),
        runtime_bodies=len(decoded.bodies),
        runtime_blocks=len(blocks),
        runtime_calls=sum(x.op == 12 for x in blocks),
        places=sum(len(x.args) for x in blocks),
        unwinds=sum(bool(x.unwind) for x in blocks),
        substitutions=sum(len(x.params) for x in blocks),
        closures=sum(x.op == 10 for x in blocks),
    )
    g.require(min(summary.values()) > 0, summary)
    return dict(
        tags=[t["tag"] for t in pair],
        counts=summary,
        sections={k: sha256(v).hexdigest() for k, v in a.items()},
    )


def original(exp, client):
    g, r, root = exp.g, exp.report, exp.root
    rows = {}
    for mode in ("stock", "cpu-indexed", "gpu-slots-facts", "gpu-dataflow-facts"):
        tag = "facts-" + mode
        with exp.worker(mode, tag, 1) as srv:
            t = rows[mode] = g.build(root, r, srv, tag, graph_id=next(exp.ids))
        t["caller"] = client(g, root, t)
        g.require(t["caller"] == rows["stock"]["caller"] and "Ok(" in t["caller"], tag)
    g.parity([t for m, t in rows.items() if m != "stock"])
    rows["comparison"] = compare(
        exp, [rows["gpu-slots-facts"], rows["gpu-dataflow-facts"]]
    )
    return rows


def replay(exp, srv, tag, packet, error):
    g = exp.g
    folder = exp.root / "attempts" / tag
    folder.mkdir()
    (folder / "input.qin").write_bytes(packet)
    row = dict(
        graph_id=next(exp.ids), policy="resolved", socket=srv.env["GPU_WHOLE_SOCKET"]
    )
    start = monotonic_ns()
    with g.subject(srv, 2, row["graph_id"]):
        raw = submit(srv, folder, row, row)
    elapsed = monotonic_ns() - start
    (folder / "worker.out").write_bytes(raw)
    answer = json.loads(raw)
    g.require(
        answer["cohort"]["nonce"] == row["library_nonce"]
        and answer["error"] == error
        and elapsed < 5_000_000_000,
        (tag, answer, elapsed),
    )
    g.require(
        not (folder / "native.o").exists()
        and not answer["output_bytes"]
        and f"retained graph={row['graph_id']} role=0 " not in srv.log.read_text(),
        tag,
    )
    return dict(
        job=row["library_nonce"],
        elapsed_ns=elapsed,
        diagnosis=[answer[k] for k in ("error", "owner", "at")],
    )


def challenges(exp, faults, client):
    g, r, root = exp.g, exp.report, exp.root
    packet = (root / "attempts/facts-gpu-slots-facts/input.qin").read_bytes()
    loan = (root / "attempts/invalid-group-0/input.qin").read_bytes()
    answers = {}
    for variant in ("gpu-slots", "gpu-dataflow"):
        with exp.worker(variant, "refuse-" + variant, 1) as srv:
            for test, pos in (
                ("bytes", 1),
                ("fn-mut", 5),
                ("slice", 33),
                ("loan", None),
            ):
                if pos is None:
                    data = loan
                else:
                    data = bytearray(packet)
                    struct.pack_into("<I", data, len(packet) - 144 + 4 * pos, 0)
                hit = replay(
                    exp,
                    srv,
                    f"reject-{variant}-{test}",
                    data,
                    499 if pos is None else 95,
                )
                group = answers.setdefault(test, {})
                group[variant] = hit
                g.require(group["gpu-slots"]["diagnosis"] == hit["diagnosis"], group)
                if pos is None:
                    bad = r["edited"]["bad_sibling"]["device"]
                    g.require(
                        hit["diagnosis"] == [bad[k] for k in ("error", "owner", "at")],
                        bad,
                    )
            # Ordinary publication and stock import must still work on this worker.
            tag = "recover-" + variant
            row = g.build(root, r, srv, tag, graph_id=next(exp.ids))
            g.parity([r["original"]["cpu-indexed"], row])
            g.require(client(g, root, row) == r["original"]["stock"]["caller"], tag)
            answers[tag] = row
    for fault in faults:
        tag = "gpu-fault-" + fault
        with exp.worker(tag, tag, 1) as srv:
            hit = replay(
                exp, srv, tag + "-test", packet, 431 if fault == "late" else 476
            )
        markers = [
            g.worker.fields(line)
            for line in (srv.path / "stderr").read_text().splitlines()
            if line.startswith("lexer_fault ")
        ]
        g.require(
            len(markers) == 1
            and markers[0]["name"] == fault
            and int(markers[0]["nonce"]) == hit["job"],
            markers,
        )
        answers[fault] = hit
    return answers


def callback(exp):
    """Change the argument graph in a real FnMut closure and read it from stock Rust."""
    import edits
    import isolate

    g, root = exp.g, exp.root
    work, cfg, private = edits.project(g, root, exp.report, g.LEX, prefix="callback-")
    call = "callback(range, char.map(byte_from_char))"
    old = (
        "unescape_str_or_byte_str(literal_text, Mode::ByteStr, &mut |range, char| {\n        "
        + call
    )
    edits.replace(
        g,
        private / "src/unescape.rs",
        old,
        old.replace("range, char.map", "range.start + 2..range.end + 2, char.map"),
    )
    source = root / "byte_callback.rs"
    source.write_text(r"""fn main() {
        rustc_lexer::unescape::unescape_byte_str("a\\n", &mut |r,c| {
            println!("{}..{}={}",r.start,r.end,c.unwrap());
        });
    }""")
    baseline = isolate.import_client(g, root, exp.report["original"]["stock"], source)
    g.require(baseline.split() == ["0..1=97", "1..3=10"], baseline)
    rows = {}
    for mode in ("stock", "cpu-indexed", "gpu-slots-facts", "gpu-dataflow-facts"):
        tag = "callback-" + mode
        with exp.worker(mode, tag, 1) as srv:
            t = rows[mode] = g.build(
                root, cfg, srv, tag, project=work, graph_id=next(exp.ids)
            )
        t["caller"] = isolate.import_client(g, root, t, source)
        g.require(t["caller"].split() == ["2..3=97", "3..5=10"], (tag, t["caller"]))
    g.parity([t for m, t in rows.items() if m != "stock"])
    rows["comparison"] = compare(
        exp, [rows["gpu-slots-facts"], rows["gpu-dataflow-facts"]]
    )
    original = exp.report["original"]["comparison"]
    for field in ("sites", "lir_edges", "runtime_blocks"):
        g.require(
            rows["comparison"]["counts"][field] > original["counts"][field], field
        )
    return rows
