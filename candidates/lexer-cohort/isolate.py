"""Private edited Cargo libraries and cancellation at the LPB1 worker boundary."""

from contextlib import ExitStack
import json
import os
import secrets
import shutil
from pathlib import Path
import socket
import struct
import subprocess
import time

import edits
import grids
import isolation
from graph_control import FRAME


def import_client(g, root, row, source):
    deps = root / "targets" / row["tag"] / "release/deps"
    (lib,) = deps.glob("librustc_lexer-*.rlib")
    exe = root / "attempts" / row["tag"] / (source.stem + "-client")
    subprocess.run(
        [
            g.c.RUSTC,
            "--edition=2021",
            source,
            "--extern",
            f"rustc_lexer={lib}",
            "-L",
            f"dependency={deps}",
            "-o",
            exe,
        ],
        check=True,
    )
    return g.c.output(exe)


def libraries(exp, *, variants=None, candidate="gpu-grouped"):
    g, r, root = exp.g, exp.report, exp.root
    source = root / "marker.rs"
    source.write_text("""fn main() {
        for c in 0x2100..0x2108 {
            print!("{}", rustc_lexer::is_whitespace(char::from_u32(c).unwrap()) as u8);
        }
        let mut n = 0;
        rustc_lexer::unescape::unescape_str("a\\\\nΩ", &mut |_,v| n += v.unwrap() as u32);
        println!(" {n}");
    }""")
    cases = []
    for i in range(8):
        home, cfg, private = edits.project(g, root, r, g.LEX, prefix=f"sibling-{i}-")
        edits.replace(
            g, private / "src/lib.rs", r"'\u{2029}'", "'\\u{%x}'" % (0x2100 + i)
        )
        cases.append((home, cfg))
    if variants is None:
        variants = {"gpu-grouped": "gpu-isolation"}
    controls = {}
    for mode in ("stock", "gpu-indexed", "gpu-slots", candidate):
        result = controls[mode] = []
        variant = variants.get(mode, mode)
        with exp.worker(variant, "edited-" + mode, 8) as srv, ExitStack() as stack:
            items = []
            for i, (work, cfg) in enumerate(cases):
                tag = f"edited-{mode}-{i}"
                if not srv:
                    result.append(g.build(root, cfg, None, tag, project=work))
                else:
                    items.append(
                        isolation.start(
                            g, root, cfg, stack, srv, next(exp.ids), tag, work, 1
                        )
                    )
            for item in items:
                result.append(isolation.finish(g, srv, item))
        for i, row in enumerate(result):
            row["import"] = import_client(g, root, row, source)
            g.require(
                row["import"].split() == ["0" * i + "1" + "0" * (7 - i), "1044"],
                row["import"],
            )
            if mode != "stock":
                rec = g.load(root / "attempts" / row["tag"] / "rustc_lexer.json")
                g.require(
                    rec["source"] == cases[i][1]["configuration"]["lib"], row["tag"]
                )
                row["lexer"] = {
                    k: rec[k] for k in ("packet", "metadata", "object", "source_sha256")
                }
                if mode != "gpu-indexed":
                    prior = controls["gpu-indexed"][i]
                    g.parity([prior, row])
                    g.require(prior["lexer"] == row["lexer"], row["tag"])
        if mode != "stock":
            for key in ("source_sha256", "object", "packet"):
                g.require(len({t["lexer"][key] for t in result}) == 8, key)
        if mode in ("gpu-slots", candidate):
            sample = dict(targets=result)
            grids.bind(
                g,
                root,
                sample,
                "slots" if mode == "gpu-slots" else "grouped",
                geometry_for=grids.geometry if mode == "gpu-slots" else exp.geometry,
            )
            controls[mode + "-grids"] = sample["lexer_grids"]
    g.require(
        max(map(len, controls[candidate + "-grids"].values())) > 1, "no grouped edits"
    )
    controls["bad_sibling"] = bad_sibling(exp, cases, controls[candidate])
    return controls


def bad_sibling(exp, cases, good):
    g, root = exp.g, exp.root
    work, cfg = cases[0]
    old = "pub fn unescape_char(literal_text: &str) -> Result<char, (usize, EscapeError)> {\n    let mut chars = literal_text.chars();"
    edits.replace(
        g,
        Path(cfg["configuration"]["lib"]).with_name("unescape.rs"),
        old,
        old
        + " let held = &mut chars; let second = &mut chars; held.next(); second.next();",
    )
    stock = subprocess.run(
        cfg["command"],
        cwd=work,
        env=g.p.cargo.delivery.build_env(root / "targets" / "invalid-stock"),
        capture_output=True,
        timeout=60,
    )
    (root / "invalid-stock.err").write_bytes(stock.stderr)
    g.require(stock.returncode and b"E0499" in stock.stderr, stock.stderr[-1200:])
    with exp.worker("gpu-isolation", "invalid-group", 8) as srv, ExitStack() as stack:
        items = [
            isolation.start(
                g,
                root,
                config,
                stack,
                srv,
                next(exp.ids),
                f"invalid-group-{i}",
                project,
                1,
            )
            for i, (project, config) in enumerate(cases)
        ]
        bad = items[0]
        result = isolation.finish(g, srv, bad, "assertion `left == right` failed")
        rejected = g.load(bad.folder / "worker.out")
        g.require(
            rejected["error"] == 499
            and not (bad.folder / "native.o").exists()
            and not (bad.folder / "rustc_lexer.json").exists()
            and not list((bad.target / "release/deps").glob("*rustc_lexer*")),
            rejected,
        )
        peers = []
        for item, reference in zip(items[1:], good[1:], strict=True):
            row = isolation.finish(g, srv, item)
            g.parity([row, reference])
            peers.append(g.load(item.folder / "worker.out")["cohort"])
        job = rejected["cohort"]
        siblings = [j for j in peers if j["leader"] == job["leader"]]
        group = [job, *siblings]
        width = len(group)
        g.require(
            2 <= width <= 4
            and {j["width"] for j in group} == {width}
            and len({j["slot"] for j in group}) == width
            and len({j["nonce"] for j in group}) == width
            and {j["index"] for j in group} == set(range(width))
            and any(j["nonce"] == job["leader"] and j["index"] == 0 for j in group),
            group,
        )
        result.update(device=rejected, peers=peers)
    return result


def runtime(exp, edited, candidate="gpu-grouped"):
    import probes

    g, r, root = exp.g, exp.report, exp.root
    r["loader"] = g.providers(root, r, edited[candidate][0])
    cleanup = shutil.copytree(root / "project", root / "cleanup")
    edits.replace(
        g,
        cleanup / "compiler/src/main.rs",
        "let value =",
        probes.CLEANUP + "\nlet value =",
    )
    with exp.worker(candidate, "cleanup-grouped", 1) as srv:
        r["cleanup"] = [
            g.build(
                root,
                r,
                srv if i else None,
                "cleanup-" + str(i),
                graph_id=next(exp.ids),
                project=cleanup,
                cleanup=True,
            )
            for i in range(2)
        ]


def cancel(exp, edited):
    """Cancel a live request after grid submission. Four successors fill every slot."""
    g, root = exp.g, exp.root
    inputs = [root / "attempts" / v["tag"] for v in edited["gpu-indexed"]]
    result = {}
    with exp.worker("gpu-isolation", "cancel-cohort", 8, cancel=True) as srv:
        log = srv.path / "stderr"
        for group, indices in (
            ("interrupt", [0, 1, 2, 3]),
            ("replace", [4, 5, 6, 7]),
            ("partial", [1]),
        ):
            with ExitStack() as stack:
                requests = {}
                # Prepare files and graph handles first to keep submission skew small.
                for i in indices:
                    ident = next(exp.ids)
                    stack.enter_context(g.subject(srv, 2, ident))
                    work = root / "attempts" / f"cancel-{group}-{i}"
                    work.mkdir()
                    (work / "input.qin").write_bytes(
                        (inputs[i] / "input.qin").read_bytes()
                    )
                    s = stack.enter_context(socket.socket(socket.AF_UNIX))
                    s.settimeout(10)
                    nonce = secrets.randbits(64) or 1
                    requests[nonce] = (s, work, ident, i)
                messages = {}
                for nonce, (s, work, ident, i) in requests.items():
                    tag = work.name.encode()
                    packet = (
                        struct.pack("<III", 0x3142504C, 0, len(tag))
                        + tag
                        + b"\0" * (-len(tag) % 4)
                    )
                    s.connect(srv.env["GPU_WHOLE_SOCKET"])
                    pid, uid, _ = struct.unpack(
                        "3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                    )
                    g.require((pid, uid) == (srv.pid, os.geteuid()), pid)
                    key = nonce, g.clock() // 1000, 0, ident
                    messages[nonce] = key
                    s.sendall(
                        FRAME.pack(srv.version.encode(), len(packet), *key) + packet
                    )
                    s.shutdown(socket.SHUT_WR)
                if group == "interrupt":
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        issued = [
                            g.worker.fields(line)
                            for line in log.read_text().splitlines()
                            if line.startswith("lexer_issued ")
                            and len(line.split()) == 4
                            and line[-1].isdigit()
                        ]
                        leaders = [
                            v
                            for v in issued
                            if v["leader"] == v["nonce"]
                            and sum(t["leader"] == v["leader"] for t in issued) > 1
                        ]
                        if leaders:
                            break
                        time.sleep(0.0002)
                    g.require(leaders, issued)
                    dead = int(leaders[0]["nonce"])
                    slot = int(leaders[0]["slot"])
                    requests[dead][0].close()
                    result["cancel"] = dict(
                        nonce=dead, slot=slot, issued=issued, closed_ns=g.clock()
                    )
                survivors = result[group] = []
                for nonce, (s, work, ident, i) in requests.items():
                    if nonce == dead:
                        continue
                    with s.makefile("rb") as f:
                        reply = f.read(FRAME.size)
                        size = FRAME.unpack(reply)[1]
                        g.require(
                            0 < size < 4096
                            and reply
                            == FRAME.pack(srv.version.encode(), size, *messages[nonce]),
                            reply,
                        )
                        data = f.read(size)
                        g.require(len(data) == size and not f.read(1), work)
                    response = json.loads(data)
                    job = response["cohort"]
                    g.require(
                        job["nonce"] == nonce
                        and not response["error"]
                        and (work / "native.o").read_bytes()
                        == (inputs[i] / "native.o").read_bytes(),
                        work,
                    )
                    survivors.append(
                        dict(input=inputs[i].name, graph_id=ident, job=job)
                    )
                if group == "interrupt":
                    g.require(
                        any(t["job"]["leader"] == dead for t in survivors), survivors
                    )
                    rejected = f"resident rejected slot={slot}: lexer cohort client disconnected"
                    deadline = time.monotonic() + 5
                    while (
                        rejected not in log.read_text() and time.monotonic() < deadline
                    ):
                        time.sleep(0.001)
                    g.require(
                        rejected in log.read_text()
                        and not (requests[dead][1] / "native.o").exists()
                        and f"retained graph={requests[dead][2]} role=0 "
                        not in srv.log.read_text(),
                        rejected,
                    )
                if group == "replace":
                    g.require(
                        any(
                            t["job"]["slot"] == slot and t["job"]["reused"]
                            for t in survivors
                        ),
                        survivors,
                    )
                if group == "partial":
                    g.require(survivors[0]["job"]["width"] == 1, survivors)
    return result
