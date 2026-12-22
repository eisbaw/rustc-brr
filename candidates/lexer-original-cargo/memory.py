"""Separate GX10 process-tree memory samples. Never include these builds in timings."""

from contextlib import ExitStack
import os
from pathlib import Path
import threading
import time

from inputs import require, write


def snapshot():
    # Include workers launched by the driver thread as well as Cargo's children.
    # Skip the measuring Python process itself and unrelated jobs on the machine.
    start = time.monotonic_ns()
    root = os.getpid()
    todo = [root]
    seen = set()
    processes = {}
    while todo:
        pid = todo.pop()
        if pid in seen:
            continue
        seen.add(pid)
        path = Path("/proc") / str(pid)
        try:
            for children in path.glob("task/*/children"):
                try:
                    todo.extend(map(int, children.read_text().split()))
                except (FileNotFoundError, ProcessLookupError):
                    continue
            if pid == root:
                continue
            name = (path / "comm").read_text().strip()
            kb = {}
            for line in (path / "smaps_rollup").read_text().splitlines():
                key, _, value = line.partition(":")
                if key in ("Pss", "Rss"):
                    kb[key] = int(value.split()[0])
            if len(kb) == 2:
                processes[pid] = dict(name=name, **kb)
        except (FileNotFoundError, ProcessLookupError):
            continue  # Short-lived subprocess exited during the sample.
    return dict(
        start_ns=start,
        end_ns=time.monotonic_ns(),
        processes=processes,
        pss_kib=sum(p["Pss"] for p in processes.values()),
        rss_kib=sum(p["Rss"] for p in processes.values()),
    )


def profile(root, cfg, report, replay):
    def build(mode, tag):
        with ExitStack() as stack:
            params, sockets = cfg, None
            if "-" in mode:
                params, sockets, _ = stack.enter_context(
                    replay["session"](root, cfg, report, tag, [mode])
                )
            row = replay["journey"].build(
                root, replay["cargo"], params, mode, tag, shared=sockets
            )
        if "-" not in mode:
            return row, None
        return row, report["pools"][tag]["sessions"][mode.split("-")[1]]["pid"]

    measure(root, report, replay["modes"], build)


def measure(root, report, modes, build):
    """Run a separate fresh build per mode, recording any service process ID."""
    results = report["memory"] = {}
    for mode in modes:
        tag = "memory-" + mode
        require(not (root / "targets" / tag).exists(), tag)
        samples, failures = [], []
        stop = threading.Event()

        def watch():
            try:
                while not stop.is_set():
                    samples.append(snapshot())
                    stop.wait(0.005)
            except Exception as exc:
                failures.append(exc)

        begin = time.monotonic_ns()
        thread = threading.Thread(target=watch)
        thread.start()
        try:
            row, pid = build(mode, tag)
        finally:
            stop.set()
            thread.join()
        if failures:
            raise failures[0]
        # Exclude post-Cargo output checks and service shutdown.
        end = row["start_ns"] + row["elapsed_ns"]
        samples = [s for s in samples if s["end_ns"] <= end]
        names = {p["name"] for s in samples for p in s["processes"].values()}
        require("rustc" in names and names & {"cargo", ".cargo-wrapped"}, (tag, names))
        require(row["output"] == report["cold"][0]["stock"]["output"], tag)
        arena = 0
        if pid is not None:
            require(any(pid in s["processes"] for s in samples), (tag, pid))
            arena = row["receipt"]["worker"]["arena_bytes"]
            require(arena > 0, tag)
        write(root / "attempts" / tag / "memory.json", samples)
        results[mode] = dict(
            tag=tag,
            begin_ns=begin,
            end_ns=end,
            samples=len(samples),
            peak_pss_kib=max(s["pss_kib"] for s in samples),
            peak_rss_kib=max(s["rss_kib"] for s in samples),
            worker_arena_bytes=arena,
            scope="Sampled Linux descendants through Cargo exit, including fresh services. "
            "RSS double-counts shared pages. PSS apportions them. Device arena is logical capacity.",
        )
