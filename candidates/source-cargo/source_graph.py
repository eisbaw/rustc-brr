"""Cargo release driver and physical receipt checks for source and mixed graphs."""
from collections import Counter
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent/x) for x in ("whole-batch", "source-unicode")]
import resident
import graphs
import check_unicode
from resident import CLIENT, Service, graph, check, control, require, sha
from graph import baseline, corpus, member
from graphs import CRATES, MODELS

FROZEN = graph.PACKAGE
GENERATED = "driver"
SOURCE = "unicode_xid"
WIDE = "rustc_lexer"


def selected(package):
    require(package in (FROZEN, GENERATED), package)
    return list(graph.SELECTED) if package == FROZEN else CRATES


def all_units(package):
    return graph.UNITS if package == FROZEN else {package, *selected(package)}


def environment(package, target, mode, backend=CLIENT):
    if mode in ("stock", "disabled"):
        return graph.env(target, mode)
    if package == FROZEN:
        env = graph.env(target, mode, backend)
        if mode == "gpu":
            env.update(RUSTC_GPU_WHOLE=WIDE, RUSTC_GPU_SOURCE_RLIB=SOURCE,
                       RUSTC_GPU_SOURCE_BUNDLE=str(check_unicode.TEMPLATE))
    else:
        env = graph.env(target, "disabled")
        if mode == "gpu":
            env.update(RUSTC_GPU_SOURCE_RLIB=",".join(CRATES), RUSTC_GPU_BACKEND=str(backend))
        else:
            require(mode == "llvm", mode)
            env.update(RUSTC_GPU_WHOLE=",".join(CRATES), RUSTC_GPU_BACKEND="llvm", RUSTC_GPU_HIR="1")
    return env


def invoke(folder, work, target, package, mode, service=None, *, profile=False,
           backend=CLIENT, failure=None, mask=None):
    """Measure Cargo only. For cold service lifetime surround this with Service."""
    folder.mkdir(exist_ok=True)
    env = environment(package, target, mode, backend)
    if service:
        env.update(service.env)
    if mask is not None:
        env['GPU_SSA_MASK'] = str(mask)
    if profile:
        env["RUSTFLAGS"] = f"-Zself-profile={folder}"
    cmd = corpus.build_command(package, "release")
    log = folder/"cargo"
    start = time.monotonic_ns() // 1000
    if failure:
        result = subprocess.run(cmd, cwd=work, env=env, capture_output=True, timeout=90)
        log.with_suffix(".jsonl").write_bytes(result.stdout)
        log.with_suffix(".stderr").write_bytes(result.stderr)
        require(result.returncode == 101 and failure in result.stderr, result.stderr[-1500:])
        row = dict(exit=101, failure=failure.decode())
    else:
        row = baseline.invoke(cmd, work, env, log)
    row.update(start_us=start, end_us=time.monotonic_ns() // 1000)
    return row


def receipts(stderr, names):
    rows = [dict(x.split("=", 1) for x in line.split()[2:]) for line in stderr.splitlines()
            if line.startswith("GPU receipt ")]
    require(sorted(r["crate"] for r in rows) == sorted(names), f"unexpected receipt set {rows}")
    return {r["crate"]: r for r in rows}


def physical(row, requests, stderr, records, dirty, mask=None):
    """Ignore Cargo's replay of prior stderr. Only dirty units get physical requests."""
    wanted = {name: rec for name, rec in records.items() if name in dirty}
    index = {(r["request"], r["object"]): name for name, r in wanted.items()}
    require(len(index) == len(wanted) == len(requests), "physical request count")
    observed = {}
    printed = Counter(re.findall(r"^GPU resident nonce=(\d+) bytes=(\d+)$", stderr, re.M))
    for req in requests:
        name = index.get((req["request"], req["object"]))
        require(name and name not in observed, "missing or duplicate dispatch")
        magic = bytes.fromhex(req["magic"])[::-1]
        expect = {SOURCE: b"SRC4", WIDE: b"GPU7"}.get(name, b"SRC2")
        require(magic == expect and req["flags"] == (0 if mask is None else 256 if not mask else mask << 3), "wrong boundary or pass policy")
        require(printed[str(req["nonce"]), str(req["elf"]+16)] == 1, "wrong nonce")
        require(row["start_us"] <= req["sent"] <= req["received"] <= req["begin"] <=
                req["complete"] <= row["end_us"], "stale service event")
        observed[name] = req
    require(set(observed) == set(wanted), "missing dirty request")
    return observed


def source_bytes(name, src, scope):
    if name == SOURCE:
        return check_unicode.raw(src, check_unicode.TEMPLATE, scope)
    data = src.read_bytes()
    words = (56 + len(data) + 3)//4
    return (struct.pack("<4s5I", b"SRC2", words, len(data), 32, 0, 0) +
            scope + data.ljust(4*words-56, b"\0"))


def library(unit, rec, linked, binary, probes):
    name = unit["target"]["name"]
    archive, = [Path(p) for p in unit["filenames"] if p.endswith(".rlib")]
    obj = member(archive)
    require(graph.fingerprint(obj) == rec["object"], f"archive mismatch {name}")
    definitions = graph.text_symbols(archive)
    info = dict(receipt=rec, object=sha(obj), elf=len(obj), functions=len(definitions))
    if name != WIDE:
        scopes = {m[1] for symbol in definitions if (m := re.match(r"g32([0-9a-f]{32})_", symbol))}
        scope, = scopes
        request = source_bytes(name, Path(unit["target"]["src_path"]), scope.encode())
        require(graph.fingerprint(request) == rec["request"], f"source mismatch {name}")
        info.update(scope=scope, upload=len(request))
    if name in CRATES:
        models = [s for s in definitions if "_model_" in s]
        require(len(models) == MODELS and
                {s.rsplit("_", 1)[-1] for s in models} == {str(i) for i in range(MODELS)}
                and all(linked[s] == 1 for s in models), f"missing model {name}")
        if probes:
            graph.require_trap(binary, probes/f"trap-{name}", models[0])
    else:
        require(len(definitions) == (7 if name == SOURCE else 86), definitions)
        for fn in graph.WITNESSES[name]:
            marker = "g32" + info["scope"] if name == SOURCE else name
            symbol, = [s for s in definitions if marker in s and fn in s]
            require(linked[symbol] == 1, symbol)
            if probes:
                args = {"first_token": corpus.cases()[FROZEN][0],
                        "is_xid_start": [graph.EXTRA[1][0]], "is_xid_continue": [graph.EXTRA[2][0]]}[fn]
                clone = probes / fn
                graph.require_trap(binary, clone, symbol, args)
                if name == SOURCE:
                    corpus.check_output(clone, *corpus.cases()[FROZEN])
                else:
                    graph.require_trap(binary, probes/"lexer-unicode",symbol,[graph.EXTRA[0][0]])
    return info


def inspect(row, folder, target, package, mode, expected, *, requests=(), rebuilt=None,
            probes=False, failed_client=False, mask=None):
    """Verify outside the timing interval. Fresh artifacts can contain old receipts."""
    dirty = all_units(package) if rebuilt is None else rebuilt
    units = [m for m in map(json.loads, (folder/"cargo.jsonl").read_text().splitlines())
             if m["reason"] == "compiler-artifact"]
    index = {u["target"]["name"]: u for u in units}
    names = all_units(package) - ({package} if failed_client else set())
    require(len(index) == len(units) and set(index) == names, index.keys())
    actual = {name for name, unit in index.items() if not unit["fresh"]}
    require(dirty == actual, f"{folder} dirty {actual}, expected {dirty}")
    row.update(rebuilt=sorted(actual))
    stderr = (folder/"cargo.stderr").read_text()
    binary = target/"release"/package
    if not failed_client:
        if package == FROZEN:
            graph.outputs(binary, expected)
        else:
            require(subprocess.check_output([binary], timeout=30) == expected, "model values")
        row.update(binary=sha(binary.read_bytes()), bytes=binary.stat().st_size)
    if mode != "gpu":
        require(not requests and "GPU receipt " not in stderr and "GPU resident " not in stderr,
                "CPU control dispatched")
        if mode == "llvm" and package == FROZEN:
            graph.archives(units, binary, mode, stderr, probes=folder if probes else None)
        if mode == "llvm" and package == GENERATED:
            linked = graph.text_symbols(binary)
            for name in CRATES:
                require(sum(name in s and "model_" in s for s in linked) == MODELS, name)
        return row
    records = receipts(stderr, selected(package))
    row["physical"] = physical(row, requests, stderr, records, dirty, mask)
    if failed_client:
        for name in row["physical"]:
            archive, = [p for p in index[name]["filenames"] if p.endswith(".rlib")]
            require(graph.fingerprint(member(Path(archive))) == records[name]["object"], name)
        return row
    linked = Counter(graph.text_symbols(binary))
    infos = {name: library(index[name], rec, linked, binary, folder if probes else None)
             for name, rec in records.items()}
    stats = [resident.fields(line.removeprefix("GPU ")) for line in stderr.splitlines()
             if line.startswith("GPU library ")]
    by_scope = {r["scope"]: r for r in stats}
    raw = set(infos) - {WIDE}
    require(len(stats) == len(by_scope) == len(raw), "incomplete metadata costs")
    for name in raw:
        info = infos[name]
        r = by_scope[info["scope"]]
        prefix = "source_" if name == SOURCE else ""
        require(r[prefix+"bodies"] == r[prefix+"mir_keys"] == "0" and
                r["linked"] == "1" and int(r["exports"]) == (2 if name == SOURCE else MODELS),
                "source ownership")
        info["metadata"] = r
    row.update(libraries=infos, objects={name: i["object"] for name, i in infos.items()})
    return row
