"""Paired summaries for independent diagnostic workloads."""
import random
import statistics
import subprocess
import time

from resident import require


def summary(samples):
    rng = random.Random(520023)
    sample = sorted(statistics.median(rng.choices(samples,k=len(samples))) for _ in range(10000))
    return dict(samples=samples, median=statistics.median(samples), ci=[sample[250], sample[9749]])


def runtime(binary, expected):
    samples = []
    for _ in range(12):
        start = time.monotonic_ns()
        output = subprocess.check_output([binary],timeout=30)
        samples.append(time.monotonic_ns()-start)
        require(output == expected,"native mismatch")
    return dict(bytes=binary.stat().st_size, executions_ns=samples[1:],
                median_ns=statistics.median(samples[1:]))
