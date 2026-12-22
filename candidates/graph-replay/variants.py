"""Bind a schedule to the actual compiler, process and request stream."""

from contextlib import contextmanager
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RUNS = BASE.parent / "runs"


def pins(g, d, modes, native_tools):
    version = g.c.worker_sources()
    digest = g.p.wrapper.digest
    g.require(g.c.output(d.DRIVER, "--version") == version, "discovery build")
    result = dict(
        native=version,
        driver=digest(d.DRIVER),
        host={f: digest(Path(f)) for f in native_tools},
        runtime=[
            g.runtime["identity"](Path(f)) for f in g.link["runtime"](g.p).values()
        ],
        backend=g.worker.identity(),
        variants={},
    )
    g.require(
        all(result["host"][f] == v["sha256"] for f, v in native_tools.items()),
        "host changed",
    )
    for mode in modes:
        if mode.startswith("stock") or mode.endswith("-cache"):
            continue
        dev, kind = mode.split("-")
        codegen = kind == "codegen"
        path = RUNS / ("graph-codegen" if codegen else "graph-resident")
        client = path / "client" if codegen else g.worker.CLIENT
        revision = (
            g.worker.sha(f"graph-codegen/{version}".encode()) if codegen else version
        )
        manifest = (path / "workers.sha256").read_text().splitlines()
        for exe in (path / dev, client):
            sha = digest(exe)
            g.require(g.c.output(exe, "--version") == revision, exe)
            if exe.parent == path:
                g.require(f"{sha}  {exe.name}" in manifest, exe)
        flags = ["GPU_COMPILER_PROGRAM", "GPU_COMPILER_PIE", "GPU_GRAPH_XID"]
        if codegen:
            flags.extend(["GPU7_HOT", "GPU7_NATIVE_QUALITY", "GPU_GRAPH_CODEGEN"])
        build = BASE / ("graph-codegen" if codegen else "compiler-program") / "build.sh"
        result["variants"][mode] = dict(
            version=revision,
            dev=dev,
            indexed=kind != "prior",
            codegen=codegen,
            worker=str(path / dev),
            sha256=digest(path / dev),
            client=str(client),
            client_sha256=digest(client),
            flags=flags,
            build_sha256=digest(build),
            wrapper="graph-native" if kind != "prior" else "graph-resident",
            large=codegen,
            ssa_mask=31,
            pie=2,
        )
    return result


def verify(g, srv, pin):
    srv.check_identity()
    maps = Path(f"/proc/{srv.pid}/maps").read_text()
    env = Path(f"/proc/{srv.pid}/environ").read_bytes().split(b"\0")
    for key, value in pin.get("settings", {}).items():
        g.require(f"{key}={value}".encode() in env, ("wrong live setting", key))
    for key in (
        "GPU_LEXER_FACTS",
        "GPU_LEXER_FLOW_FAULT",
        "GPU_LEXER_TRACE",
        "GPU_LEXER_CANCEL_TEST",
    ):
        expected = srv.settings.get(key)
        actual = [item for item in env if item.startswith((key + "=").encode())]
        g.require(
            actual == ([] if expected is None else [f"{key}={expected}".encode()]),
            ("diagnostic setting", key, actual),
        )
    g.require(
        str(srv.executable) == pin["worker"]
        and srv.digest == pin["sha256"]
        and srv.version == pin["version"]
        and str(getattr(srv, "client", g.worker.CLIENT)) == pin["client"]
        and (b"GPU_PARALLEL_TABLES=1" in env) == pin["indexed"]
        and (b"GPU_WHOLE_LARGE=1" in env) == pin["large"]
        and hasattr(srv, "native_stats") == pin["indexed"]
        and bool(re.search("libcuda|libnvidia|/dev/nvidia", maps, re.I))
        == (pin["dev"] == "gpu"),
        ("incorrect live variant", srv.pid, pin),
    )


@contextmanager
def worker(
    g,
    native,
    parallel,
    root,
    report,
    mode,
    label,
    width,
    trace=False,
    *,
    diagnostics=None,
):
    if mode.startswith("stock"):
        yield None
        return
    key = mode.removesuffix("-cache")
    pin = report["tools"]["variants"][key]
    srv = g.worker.Service(
        root / label,
        slots=2 if width == 1 else 4,
        large=pin["large"],
        executable=pin["worker"],
        warm=True,
        trace=trace,
        experiment_version=pin["version"],
    )
    srv.client = Path(pin["client"])
    srv.pie = True
    srv.settings.update(
        LPB_ATTEMPTS=str(root / "attempts"), LEXER_LOCKED="1", **report["runtime"]
    )
    if pin["indexed"]:
        srv.settings["GPU_PARALLEL_TABLES"] = "1"
    srv.settings.update(pin.get("settings", {}))
    if diagnostics:
        g.require(
            set(diagnostics) <= {"GPU_LEXER_TRACE", "GPU_LEXER_CANCEL_TEST"},
            diagnostics,
        )
        srv.settings.update(diagnostics)
    with (
        native.service(g, root, report, label, pin["dev"], base=srv)
        if pin["indexed"]
        else srv
    ):
        ready = g.clock()
        verify(g, srv, pin)
        srv.replay = key
        yield srv
        verify(g, srv, pin)
    lines = (srv.path / "stderr").read_text().splitlines()
    markers = parallel.indexed_requests(
        lines, srv.rows() if pin["indexed"] else [], pin["dev"]
    )
    report["services"][label] = dict(
        mode=mode,
        variant=key,
        launch_ns=srv.start,
        ready_ns=ready,
        end_ns=g.clock(),
        stats=srv.stats,
        settings=srv.settings,
        markers=markers,
        command=srv.command,
    )


def reject_swaps(g, report, srv):
    """Run on a live indexed trace, outside the timed builds."""
    rejected = []
    for mode in ("gpu-prior", "cpu-indexed", "gpu-codegen"):
        pin = report["tools"]["variants"][mode]
        if mode == "gpu-prior":
            g.require(
                pin["sha256"] == srv.digest, "control requires a shared executable"
            )
        try:
            verify(g, srv, pin)
        except RuntimeError as err:
            if err.args[0][0] != "incorrect live variant":
                raise
            rejected.append(mode)
        else:
            raise RuntimeError(("accepted swapped variant", mode))
    return rejected


def source_files(g, row):
    files = {}
    for name, unit in row["units"].items():
        src = Path(unit["source"])
        included = [src]
        if name == g.XID:
            included.extend([src.with_name("tables.rs"), src.with_name("tests.rs")])
        if name == g.LEX:
            included.extend([src.with_name("cursor.rs"), src.with_name("unescape.rs")])
        digests = {str(f): g.p.wrapper.digest(f) for f in included}
        g.require(unit.get("sources", digests) == digests, row["tag"])
        unit["sources"] = digests
        files[name] = {Path(f).name: v for f, v in digests.items()}
    return files


def bind(g, records, root, report, mode, srv, row):
    folder = records.artifacts(root, row)
    if srv:
        key = mode.removesuffix("-cache")
        pin = report["tools"]["variants"][key]
        cfg = g.load(folder / "config.json")
        selectors = cfg["selectors"]
        g.require(
            srv.replay == key
            and cfg["server"] == dict(pid=srv.pid, version=pin["version"])
            and cfg["worker"] == selectors["GPU_WHOLE_SERVER"] == pin["worker"]
            and selectors["GPU_WHOLE_DIGEST"] == pin["sha256"]
            and selectors["RUSTC_GPU_BACKEND"] == pin["client"]
            and int(selectors["GPU_SSA_MASK"]) == pin["ssa_mask"]
            and cfg["graph_id"] == row["graph_id"]
            and row["pie"] == pin["pie"]
            and row["reuploaded_bytes"] == 0,
            folder,
        )
        records.stages(
            folder,
            row,
            pin["indexed"],
            fused=getattr(srv, "native_env", {}).get("NATIVE_LEXER_SESSION") == "1",
        )
        if pin["indexed"]:
            g.require(row["server_pid"] == srv.native_stats["server_pid"], folder)
        row.update(variant=key, worker_pid=srv.pid, service=srv.path.name)
    files = source_files(g, row)
    g.require(
        files == report.setdefault("original_sources", files),
        ("source changed", folder),
    )


def transfers(g, root, report, sample, srv, copies):
    """Include runtime uploads once per service and account for mapped replies separately."""
    from collections import Counter

    expected = Counter()
    for name in ("STD", "GCC", "LIBC"):
        expected[1, Path(report["runtime"]["PIE_" + name]).stat().st_size] += 1
    mapped = sum(
        int(g.worker.fields(line[4:])["readback"])
        for line in (srv.path / "stderr").read_text().splitlines()
        if line.startswith("GPU whole ")
    )
    program_readbacks = Counter()
    for row in sample["targets"]:
        events = row["physical"]
        for n in (g.XID, g.BIAS):
            expected[1, events[n]["upload"]] += 1
        for n in (g.XID, g.BIN):
            program_readbacks[events[n]["elf"]] += 1
        mapped += 8 + events[g.BIAS]["metadata"]
        lib = g.load(root / "attempts" / row["tag"] / "rustc_lexer.json")["worker"]
        expected[1, lib["upload_bytes"]] += 1
        expected[2, lib["terminal_bytes"]] += 1
        expected[1, row["inner_bytes"]] += 1
        for part in row["retained"]:
            if int(part["bytes"]):
                expected[8, int(part["bytes"])] += 1
        if sample["codegen"]:
            expected[8, row["inner_bytes"]] += 1
    seen = Counter((kind, n) for _, _, n, kind in copies)
    g.require(seen == expected, ("unexpected copies", seen - expected, expected - seen))
    observed = Counter(
        int(g.worker.fields(line[4:])["elf"])
        for line in (srv.path / "stderr").read_text().splitlines()
        if line.startswith("GPU whole ")
    )
    g.require(
        observed == program_readbacks,
        ("unmatched mapped writes", observed, program_readbacks),
    )
    return dict(
        mapped_readback_bytes=mapped,
        **{
            key: sum(n for _, _, n, k in copies if k == code)
            for key, code in (("h2d_bytes", 1), ("d2h_bytes", 2), ("d2d_bytes", 8))
        },
    )
