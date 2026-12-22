"""Recompute Cargo timing populations from backed-up artifacts, outside GX10."""

import hashlib
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "source-executable"))
import programs
import inspect_elf


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(path):
    return json.loads(path.read_text())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact(path, reference):
    result = read(path / "result.json")
    mode = result["mode"]
    phase = result["phase"]
    native = mode not in ("stock", "disabled")
    wall = result["end_ns"] - result["begin_ns"]
    startup = 0
    if native and phase == "cold":
        dirs = [path.parents[1] / (s + mode) for s in ("cold-service-", "cold-")]
        (folder,) = [d for d in dirs if (d / "stats.json").is_file()]
        service = read(folder / "stats.json")
        check(
            service["slots"] == "8"
            and service["mode"] == ("serial" if mode == "serial" else "live"),
            folder,
        )
        startup = service["startup_ns"]
    check(
        (result["wall_ns"], result["startup_ns"], result["total_ns"])
        == (wall, startup, wall + startup),
        path,
    )
    cargo = [json.loads(line) for line in (path / "cargo.out").read_text().splitlines()]
    check(
        cargo[-1] == {"reason": "build-finished", "success": phase != "invalid"}, path
    )
    artifacts = [a for a in cargo if a["reason"] == "compiler-artifact"]
    check(
        sorted(a["target"]["name"] for a in artifacts if not a["fresh"])
        == sorted(result["changed"]),
        path,
    )
    actions = [read(x) for x in (path / "actions").glob("*.json")]
    selected = [a for a in actions if a["kind"] == "selected"]
    requests = result.get("requests", [])
    check(
        len(selected)
        == len(requests)
        == (len(result["changed"]) + int(phase == "invalid") if native else 0),
        path,
    )
    check(sorted(result["products"]) == sorted(result["changed"]), path)
    if native:
        check(
            sorted(a["crate"] for a in selected)
            == (["model3"] if phase == "invalid" else sorted(result["changed"])),
            path,
        )
    for act in selected:
        cmd = act["command"]
        name = act["crate"]
        check(
            "src/bin/" + name + ".rs" in cmd
            and "--emit=dep-info,link" in cmd
            and "codegen-units=1" in cmd
            and "opt-level=3" in cmd
            and "--extern" not in cmd,
            act,
        )
        if phase == "invalid":
            check(not act["ok"] and requests[0]["elf"] == 16 and name == "model3", act)
        else:
            (hit,) = [r for r in requests if r["nonce"] == act["nonce"]]
            check(
                hit["request"] == act["request"]
                and hit["object"] == act["object"]
                and hit["flags"] == 240,
                act,
            )
    for name, p in result["products"].items():
        f = path / name
        check(digest(f) == p["digest"] and p["size"] == f.stat().st_size, f)
        if phase == "edited":
            check(name == "model3" and p["outputs"] == reference["edited"], f)
        else:
            check(p["outputs"] == reference[name], f)
            if native:
                check(p["digest"] == reference["native"][name], f)
    return result, wall + startup


def verify(root):
    design = read(root / "design.json")
    modes = design["modes"]
    bins = sorted(design["inputs"])
    rounds = [str(i) for i in range(design["persistent"])]
    fastest = (
        "gpu_shared" if "gpu_shared" in modes else "scan" if "scan" in modes else "gpu"
    )
    check(len(bins) == 8 and design["slots"] == 8 and "-j8" in design["command"], root)
    ref = {"native": {}}
    for i, name in enumerate(bins):
        src = root / "project/src/bin" / (name + ".rs")
        check(
            src.read_text() == programs.models(i)
            and digest(src) == design["inputs"][name]["digest"],
            src,
        )
        ref[name] = {str(n): programs.value(n, i) for n in programs.INPUTS}
        exe = root / "attempts/cold-gpu" / name
        ref["native"][name] = digest(exe)
        meta = inspect_elf.inspect(exe.read_bytes(), src.read_text(), name)
        check(meta["reached"] == meta["functions"] == 1023, exe)
    if design["edit"]:
        ref["edited"] = read(root / "attempts/edited-stock/result.json")["products"][
            "model3"
        ]["outputs"]
        check(ref["edited"] != ref["model3"], root)
    times = {}
    runs = {m: [] for m in modes}
    physical = 0
    for folder in sorted((root / "attempts").iterdir()):
        r, ns = artifact(folder, ref)
        mode, phase = r["mode"], r["phase"]
        check(mode in modes and mode not in times.setdefault(phase, {}), folder)
        times[phase][mode] = ns
        physical += len(r.get("requests", []))
        if phase in rounds or phase == "cold":
            check(sorted(r["changed"]) == bins, folder)
            if phase != "cold":
                for p in r["products"].values():
                    check(len(p["runtime_ns"]) == 5, folder)
                    runs[mode].extend(p["runtime_ns"])
        elif phase in ("noop", "clean", "edited", "invalid", "repair"):
            expected = ["model3"] if phase in ("edited", "repair") else []
            check(r["changed"] == expected, folder)
            if phase != "invalid":
                for n in set(bins) - set(expected):
                    check(
                        digest(root / "attempts" / ("2-" + mode) / n) == r["fresh"][n],
                        folder,
                    )
    phases = {k: set(modes) for k in ("cold", "warmup", *rounds)}
    if design["edit"]:
        phases.update(
            {k: set(modes) for k in ("noop", "edited", "invalid", "repair", "clean")}
        )
        phases.update(
            {f"{name}{i}": {"gpu"} for name in ("fresh", "idle") for i in range(3)}
        )
        phases["profile"] = {"serial", "gpu"}
    elif fastest == "scan":
        phases["trace"] = {"scan", "gpu"}
    else:
        phases["profile"] = {"gpu_shared"}
    check(
        {phase: set(batch) for phase, batch in times.items()} == phases,
        ("incomplete trial set", root),
    )
    ratios = {m: median(times[i][m] / times[i][fastest] for i in rounds) for m in modes}
    cold = {m: times["cold"][m] / times["cold"][fastest] for m in modes}
    if fastest == "scan":
        original = read(root / "schedule.json")["speed"]
    elif fastest == "gpu_shared":
        original = read(root / "summary.json")["ratios"]
    else:
        original = read(root / "summary.json")["paired"]
    check(all(abs(ratios[k] - v) < 1e-10 for k, v in original.items()), root)
    return dict(
        modes=sorted(modes),
        native=ref["native"],
        physical=physical,
        paired=ratios,
        cold=cold,
        runtime_us={m: median(ts) / 1000 for m, ts in runs.items()},
        attempts=sum(len(v) for v in times.values()),
    )


if __name__ == "__main__":
    roots = [Path(d) for d in sys.argv[1:]]
    designs = [read(root / "design.json") for root in roots]
    expected = [
        ["stock", "disabled", "cpu", "serial", "gpu"],
        ["cpu", "gpu", "scan"],
        ["stock", "cpu", "gpu", "cpu_shared", "gpu_shared"],
    ]
    check(
        [d["modes"] for d in designs] == expected
        and [d["persistent"] for d in designs] == [3, 3, 5]
        and [d["edit"] for d in designs] == ["model3", None, None],
        "wrong experiment designs or order",
    )
    data = [verify(d) for d in roots]
    check(
        len(data) == 3 and all(r["native"] == data[0]["native"] for r in data),
        "native parity",
    )
    print(json.dumps(data, indent=2))
