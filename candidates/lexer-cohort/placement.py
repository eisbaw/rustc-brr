"""Sample actual Cargo and child CPU masks only during excluded warmups."""

from contextlib import contextmanager
import os
from pathlib import Path
import threading


def children(pid):
    try:
        for thread in Path(f"/proc/{pid}/task").iterdir():
            try:
                yield from map(int, (thread / "children").read_text().split())
            except (FileNotFoundError, ProcessLookupError):
                continue
    except (FileNotFoundError, ProcessLookupError):
        return


@contextmanager
def audit(pool, width):
    seen = {}
    stop = threading.Event()
    errors = []

    def sample():
        while not stop.wait(0.002):
            for pid in children(os.getpid()):
                try:
                    if Path(os.readlink(f"/proc/{pid}/exe")).name not in (
                        "cargo",
                        ".cargo-wrapped",
                    ):
                        continue
                    target = seen.setdefault(pid, {})
                    for child in (pid, *children(pid)):
                        if child in target:
                            continue
                        try:
                            name = Path(os.readlink(f"/proc/{child}/exe")).name
                            mask = os.sched_getaffinity(child)
                        except (FileNotFoundError, ProcessLookupError):
                            continue
                        if mask != pool:
                            errors.append((child, mask))
                        target[child] = (name, sorted(mask))
                except (FileNotFoundError, ProcessLookupError):
                    continue

    observer = threading.Thread(target=sample)
    observer.start()
    try:
        yield seen
    finally:
        stop.set()
        observer.join()
    if (
        errors
        or len(seen) != width
        or any(p not in v or len(v) < 2 for p, v in seen.items())
    ):
        raise RuntimeError(("Cargo affinity sample", errors, seen))
