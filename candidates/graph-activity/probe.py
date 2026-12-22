"""Fresh edited Cargo clients. Wall clocks exclude worker setup and validation."""

import inspect
import os
from pathlib import Path
import sys
from cost_screen import bulk, activity, begin, finish, check, HERE, MODES
from build_probe import sha

GPU = bulk.GPU
variants = bulk.flow["cohort"].variants
grids = bulk.flow["grids"]
RECORD_BYTES = 88


def edited_batch(batch):
    # Reuse the exact pinned launcher. Only change the job count, per-client
    # input, and within-batch parity (now checked across modes for each edit).
    src = inspect.getsource(batch)
    for old, new in [
        ("str(8 // width)", "str(max(1, 8 // width))"),
        (
            "bias = i + 2 if variants else 1",
            'bias = i + 2\n        (work / "bench-input/src/lib.rs").write_text(f"pub const BIAS: u32 = {bias};\\n")',
        ),
        (
            "graph.parity(rows)",
            'require(len({r["binary"] for r in rows}) == width, "shared edited output")',
        ),
    ]:
        check(src.count(old) == 1, old)
        src = src.replace(old, new)
    scope = batch.__globals__.copy()
    exec(src, scope)
    return scope["batch"]


class Probe(bulk.Bulk):
    def tools(self):
        pins = super().tools()
        manifest = activity.read(self.build / "manifest.json")
        check(
            manifest["pin"] == activity.PIN
            and manifest["builder"] == sha(HERE / "build_probe.py"),
            "probe identity",
        )
        for dev in ("cpu", "gpu", "client"):
            path = self.build / dev
            check(
                sha(path) == manifest["hashes"][dev]
                and self.g.c.output(path, "--version") == manifest["version"],
                path,
            )
        for mode, dev in [(bulk.CPU, "cpu"), (GPU, "gpu")]:
            pins["variants"][mode].update(
                version=manifest["version"],
                worker=str(self.build / dev),
                client=str(self.build / "client"),
                sha256=manifest["hashes"][dev],
                client_sha256=manifest["hashes"]["client"],
                build_sha256=manifest["builder"],
            )
        pins["probe"] = manifest
        return pins

    def batch(self, width, mode, label, srv):
        g = self.g
        if srv:
            for pid in (srv.pid, srv.native_stats["server_pid"]):
                check(os.sched_getaffinity(pid) == bulk.session.POOL, pid)
        sample = edited_batch(self.parallel.batch)(
            self.root, self.report, self.ids, width, mode, label, srv
        )
        sample.update(
            through_cargo_ns=sample["last_cargo_exit_ns"] - sample["start_ns"],
            arm=mode,
            indexed=bool(srv),
        )
        for i, t in enumerate(sample["targets"]):
            folder = self.root / "attempts" / t["tag"]
            wall = t["cargo_exit_ns"] - t["start_ns"]
            t.update(
                charge_start_ns=t["start_ns"],
                through_close_ns=t["total_ns"],
                total_ns=wall,
                elapsed_ns=wall,
                dispatch={},
            )
            if srv:
                t["host"] = bulk.session.replay["gpu_profile"].host_intervals(
                    self.root, t
                )
                t["dispatch"] = {
                    n: g.load(folder / (n + ".json"))["begin_ns"] for n in g.UNITS
                }
            self.d.dispatch(g.p, t)
            per_edit = self.inputs.setdefault(i, self.report.copy())
            variants.bind(g, self.records, self.root, per_edit, mode, srv, t)
            check(t["bias"] == i + 2, t["tag"])
            exe = Path(t["executable"])
            t["observed"] = int(g.c.output(exe, "\u0301"))
            check(t["observed"] == i + 2, t["tag"])
            if srv:
                check(t["compiler_sessions"] == 4, t["tag"])
                rec = g.load(folder / "rustc_lexer.json")
                t["units"][g.LEX].update(
                    worker_nonce=rec["library_nonce"],
                    product={
                        k: rec[k]
                        for k in (
                            "source_sha256",
                            "packet",
                            "archive",
                            "metadata",
                            "object",
                            "elf",
                        )
                    },
                )
        if mode == GPU:
            grids.bind(g, self.root, sample, "dataflow", geometry_for=self.geometry)
        return sample

    def trace_result(self, sample, srv):
        metrics = grids.profile(self.g, sample, srv)
        timeline = self.g.load(srv.path / "timeline.json")
        copies = timeline["activity"]["copies"].copy()
        witness = 0
        for leader in sample["lexer_grids"]:
            n = RECORD_BYTES * sum(
                k["grid"] * k["grid_y"]
                for k in timeline["kernels"]
                if k["issuer"] == leader
            )
            idx = next(i for i, row in enumerate(copies) if row[2:] == [n, 2])
            copies.pop(idx)
            witness += n
        return dict(
            sample=sample,
            metrics=metrics,
            witness_bytes=witness,
            transfers=variants.transfers(
                self.g, self.root, self.report, dict(sample, codegen=False), srv, copies
            ),
            work=bulk.flow["work"](self.g, sample, srv.path),
        )

    def measure(self, width):
        group = self.report["controls"][str(width)] = {}
        key = f"{width}-{GPU}"
        for mode in MODES:
            label = f"plain-{width}-{mode}"
            with self.worker(mode, label, width) as srv:
                group[mode] = self.batch(width, mode, label, srv)
        label = "trace-" + key
        with self.worker(GPU, label, width, True) as srv:
            sample = self.batch(width, GPU, label, srv)
        self.report["traces"][key] = self.trace_result(sample, srv)
        for i, t in enumerate(sample["targets"]):
            self.g.parity([t, group[GPU]["targets"][i], group[bulk.CPU]["targets"][i]])
        self.g.write(self.root / f"probe-{width}.json", self.report)


if __name__ == "__main__":
    Probe.build = Path(sys.argv[1]).resolve(strict=True)
    exp = begin(Probe)
    exp.inputs = {}
    exp.report.update(
        selector="activity-probe",
        probe_sha=sha(Path(__file__)),
        cpus=sorted(bulk.session.POOL),
        controls={},
        traces={},
    )
    for width in (1, 8, 32):
        exp.measure(width)
    exp.report["edits"] = {k: v["original_sources"] for k, v in exp.inputs.items()}
    finish(exp)
