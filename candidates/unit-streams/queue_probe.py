"""Estimate socket queue delays separately with synchronized bursts on GX10."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
from statistics import median
import tempfile
import threading
import time

from measure_streams import batch, captured, events, submit, worker


def main():
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="stream-queue-", dir=batch.RUNS))
    print(root, flush=True)
    stats = {}
    pairs = captured(root)
    with ExitStack() as stack:
        services = {
            "single": stack.enter_context(worker(root, "single", 1, stats)),
            "streams": stack.enter_context(worker(root, "streams", 2, stats)),
            "batch": stack.enter_context(batch.worker(root, "batch", 2, 500, stats,
                                                      ir_schedule="lanes", unit_schedule="block"))
        }
        # Linux time.monotonic and C++ steady_clock both use CLOCK_MONOTONIC.
        # Include setup of the Unix socket, connect and scheduling before accept.
        gate = threading.Barrier(8, timeout=10)
        launched = {name: {} for name in services}

        def request(nonce):
            gate.wait()
            start = time.monotonic_ns() // 1000
            submit(env, version, nonce, pairs[nonce % 2])
            return nonce, start, time.monotonic_ns() // 1000

        with ThreadPoolExecutor(8) as pool:
            for i in range(11):
                for name in (list(services) if i % 2 else reversed(services)):
                    env = services[name]
                    version = stats[name]["version"].encode()
                    for nonce, start, end in pool.map(request, range(1+8*i, 9+8*i)):
                        launched[name][nonce] = (start, end)
        for name in services:
            calls = events(root, name)
            if set(launched[name]) != {r[0] for r in calls}:
                raise RuntimeError(f"Incomplete burst log for {name}")
            samples = []
            for row in calls:
                nonce, accept, dispatch = row[0], row[3], row[4]
                start, end = launched[name][nonce]
                if not start <= accept <= dispatch <= end:
                    raise RuntimeError(f"Clock or routing error for {name} {nonce}")
                samples.append(dict(nonce=nonce, pre_accept_us=accept-start,
                                    accept_to_dispatch_us=dispatch-accept, round_trip_us=end-start))
            stats[name]["calls"] = samples
            print(name, {k: median(s[k] for s in samples if s["nonce"] > 8)
                         for k in samples[0] if k.endswith("_us")})
    (root / "queue.json").write_text(json.dumps(stats))


if __name__ == "__main__":
    main()
