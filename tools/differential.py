"""Generate scalar Rust programs, link each backend and check independent results."""

import argparse
from dataclasses import dataclass
from itertools import product
import json
import os
from pathlib import Path
import random
import re
import shlex
import subprocess
import tempfile

import control
import oracle
from linked import batch
from compare import CPU


@dataclass(frozen=True)
class Program:
    shape: tuple
    threshold: int
    left: int
    right: int
    pressure: tuple

    def evaluate(self, x, n):
        """Reference arithmetic uses Python integers reduced after each operation."""
        flow, graph, _, less, add = self.shape

        def step(value, count):
            test = value < self.threshold if less else value > self.threshold
            if test:
                return (value + self.left if add else self.left - value) & oracle.MAX
            return ((value - self.right) + count) & oracle.MAX

        def update(value, count):
            a = step(value, count)
            if graph == "single":
                return a
            if graph == "nested":
                return step(a, value)
            if graph == "double":
                return (2 * a) & oracle.MAX
            return (a - step(count, value)) & oracle.MAX

        if flow == "once":
            return update(x, n)
        if flow == "spill":
            return (update(x, n) + sum(self.pressure)) & oracle.MAX
        carry = x
        for counter in range(n, 0, -1):
            if flow == "conditional" and x < counter:
                x = (counter - x) & oracle.MAX
            else:
                x = update(x, counter)
            if flow == "carried":
                carry = (carry + x) & oracle.MAX
                x = (x - carry) & oracle.MAX
        return x

    def source(self, index, mutate=False):
        flow, graph, generic, less, add = self.shape
        test = f"x {'<' if less else '>'} {self.threshold}"
        yes = f"x + {self.left}" if add else f"{self.left}u64 - x"
        no = f"x - {self.right} + n"
        branch = (f"choose({test}, {yes}, {no})" if generic
                  else f"if {test} {{ {yes} }} else {{ {no} }}")
        step = f"step{index}"
        update = f"update{index}"
        combine = {"single": "a", "double": "a + a", "nested": f"{step}(a, x)",
                   "cross": f"a - {step}(n, x)"}[graph]
        assign = f"x = {update}(x, n);"
        if flow == "spill":
            locals_ = " ".join(f"let v{i} = {k}u64;" for i, k in enumerate(self.pressure))
            uses = " ".join(f"x += v{i};" for i in range(len(self.pressure)))
            body = f"{locals_} {assign} {uses}"
        elif flow == "once":
            body = assign
        else:
            before = ""
            if flow == "carried":
                before = "let mut carry = x;"
                assign += " carry += x; x -= carry;"
            if flow == "conditional":
                assign = f"if x < n {{ x = n - x; }} else {{ {assign} }}"
            body = f"{before} while n > 0 {{ {assign} n -= 1; }}"
        return f"""
fn {step}(x:u64, n:u64) -> u64 {{ {branch} }}
fn {update}(x:u64, n:u64) -> u64 {{ let a = {step}(x, n); {combine} }}
#[no_mangle]
pub extern "C" fn case{index}(mut x:u64, mut n:u64) -> u64 {{
    {body}
    {'x + 1' if mutate else 'x'}
}}
"""


def programs(seed):
    rng = random.Random(seed)
    flows = ["once", "counted", "conditional", "carried", "spill"]
    graphs = ["single", "nested", "double", "cross"]
    cases = []
    for shape in product(flows, graphs, (True, False), (True, False), (True, False)):
        pressure = tuple(rng.getrandbits(64) for _ in range(12)) if shape[0] == "spill" else ()
        cases.append(Program(shape, rng.randrange(1, oracle.MAX), rng.getrandbits(64),
                             rng.choice([1, 4095, 4096, oracle.MAX, rng.getrandbits(64)]), pressure))
    return cases


def source(cases, mutant=None):
    return ("#![no_std]\n#![allow(unused_mut)]\n"
            "fn choose<T:Copy>(c:bool, a:T, b:T)->T { if c {a} else {b} }\n"
            + "".join(case.source(i, i == mutant) for i, case in enumerate(cases)))


def vectors(cases):
    common = list(oracle.cases())
    for i, case in enumerate(cases):
        boundary = [(case.threshold + offset, 1) for offset in (-1, 0, 1)]
        for x, n in common + boundary:
            yield i, x, n, case.evaluate(x, n)


def driver(count):
    names = [f"case{i}" for i in range(count)]
    declarations = "\n".join(f"extern fn {name};" for name in names)
    return """#include <inttypes.h>
#include <stdio.h>
typedef uint64_t fn(uint64_t, uint64_t);
""" + declarations + "\nstatic fn *const cases[] = {" + ",".join(names) + r"""};
int main(void) {
    unsigned i;
    uint64_t x, n;
    while (scanf("%u %" SCNu64 " %" SCNu64, &i, &x, &n) == 3) {
        if (i >= sizeof(cases)/sizeof(*cases)) return 2;
        printf("%" PRIu64 "\n", cases[i](x,n));
    }
    return feof(stdin) ? 0 : 1;
}
"""


def mismatch(rows, actual):
    if len(actual) != len(rows):
        raise ValueError(f"Expected {len(rows)} answers but got {len(actual)}")
    for row, answer in zip(rows, actual):
        if str(row[-1]) != answer:
            return *row, answer
    return None


def compile_object(mode, opt, mutant):
    stem = f"{mode}{opt}" + ("-mutant" if mutant else "")
    compiler = control.RUSTC
    backend = None
    if mode != "llvm":
        compiler = batch.RUSTC
        worker = batch.FRESH if mode == "gpu" else CPU
        backend = Path.cwd() / (stem + ".capture")
        backend.write_text("#!/usr/bin/env bash\nset -eo pipefail\n"
                           f"tee {stem}.mir | {shlex.quote(str(worker))} | tee {stem}.elf\n")
        backend.chmod(0o700)
    src = "mutant.rs" if mutant else "programs.rs"
    result = oracle.invoke(compiler, *oracle.FLAGS, "-Cpanic=abort", f"-Copt-level={opt}",
                           src, "-o", stem + ".o", backend=backend, allow_failure=True)
    Path(stem + ".stderr").write_bytes(result.stderr)
    if result.returncode or (mode == "gpu" and b"GPU upload=" not in result.stderr):
        raise RuntimeError(f"Failed {stem}, inspect {stem}.stderr")
    if mode == "gpu" and f"GPU unit={os.environ['GPU_UNIT_SCHEDULE']}".encode() not in result.stderr.splitlines():
        raise RuntimeError(f"No unit schedule proof for {stem}")
    if mode == "gpu" and f"GPU ir={os.environ['GPU_IR_SCHEDULE']}".encode() not in result.stderr.splitlines():
        raise RuntimeError(f"No IR schedule proof for {stem}")
    if backend and Path(stem + ".elf").read_bytes() != Path(stem + ".o").read_bytes():
        raise RuntimeError(f"Compiler output differs from {stem} worker output")
    return stem


def execute(stem, rows):
    oracle.invoke("cc", "driver.o", stem + ".o", "-o", stem)
    command = f"./{stem} < inputs > {stem}.out"
    with open("commands.sh", "a") as log:
        print(command, file=log)
    with open("inputs", "rb") as inputs, open(stem + ".out", "wb") as out:
        subprocess.run(["./" + stem], stdin=inputs, stdout=out, check=True, timeout=10)
    error = mismatch(rows, Path(stem + ".out").read_text().splitlines())
    if error:
        i, x, n, expected, actual = error
        replay = f"echo '{i} {x} {n}' | ./{stem}"
        Path(stem + ".failure").write_text(f"# expected {expected}, got {actual}\n{replay}\n")
    return error


def coverage(stem, opt, count):
    assembly = oracle.invoke("objdump", "-dr", stem + ".o")
    Path(stem + ".asm").write_text(assembly)
    bodies = re.findall(r"^[0-9a-f]+ <case(\d+)>:\n(.*?)(?=\n\n|\Z)", assembly, re.M | re.S)
    framed = [int(i) for i, body in bodies if re.search(r"\bsub\s+sp,", body)]
    if {int(i) for i, _ in bodies} != set(range(count)):
        raise RuntimeError("Missing or unexpected exported function")
    if (opt == 0 and len(framed) != count) or (opt == 3 and not 0 < len(framed) < count):
        raise RuntimeError(f"Unexpected stack frame coverage {framed}")
    spills = int(re.search(r"spills=(\d+)", Path(stem + ".stderr").read_text())[1])
    if not spills:
        raise RuntimeError("Expected register spills")
    return dict(optimized=count-len(framed), framed=framed, spills=spills,
                mir=batch.digest(Path(stem + ".mir")), elf=batch.digest(Path(stem + ".o")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=oracle.SEED)
    parser.add_argument("--unit-schedule", choices=("block", "warp"), default="block")
    parser.add_argument("--ir-schedule", choices=("serial", "lanes"), default="serial")
    options = parser.parse_args()
    seed = options.seed
    batch.clear_worker_settings()
    root = Path(tempfile.mkdtemp(prefix="differential-", dir=batch.RUNS))
    print(root, flush=True)
    manifest = batch.manifest()
    os.environ["GPU_UNIT_SCHEDULE"] = options.unit_schedule
    os.environ["GPU_IR_SCHEDULE"] = options.ir_schedule
    manifest.update(unit_schedule=options.unit_schedule, ir_schedule=options.ir_schedule,
                    seed=seed, cpu=batch.digest(CPU), flat_threads=8)
    os.chdir(root)
    Path("identity.json").write_text(json.dumps(manifest, indent=2))
    Path("commands.sh").write_text("set -e\nunset RUSTC_GPU_BACKEND RUSTC_GPU_RLIB GPU_CLEANUP\n"
                                   f"export GPU_UNIT_SCHEDULE={options.unit_schedule}\n"
                                   f"export GPU_IR_SCHEDULE={options.ir_schedule}\n"
                                   "export FLAT_THREADS=8\n")
    os.environ["FLAT_THREADS"] = "8"
    cases = programs(seed)
    rows = list(vectors(cases))
    Path("programs.rs").write_text(source(cases))
    Path("inputs").write_text("".join(f"{i} {x} {n}\n" for i, x, n, _ in rows))
    Path("expected").write_text("".join(f"{answer}\n" for _, _, _, answer in rows))
    Path("driver.c").write_text(driver(len(cases)))
    oracle.invoke("cc", "-c", "driver.c", "-o", "driver.o")
    results = dict(seed=seed, programs=len(cases), vectors=len(rows))
    for opt in (0, 3):
        for mode in ("llvm", "flat", "gpu"):
            stem = compile_object(mode, opt, False)
            if error := execute(stem, rows):
                raise RuntimeError(f"{stem} mismatch {error}, see {stem}.failure")
        for suffix in ("mir", "o"):
            if Path(f"flat{opt}.{suffix}").read_bytes() != Path(f"gpu{opt}.{suffix}").read_bytes():
                raise RuntimeError(f"O{opt} {suffix} differs between GPU and flat CPU")
        results[f"O{opt}"] = coverage(f"gpu{opt}", opt, len(cases))
    mutant = len(cases) // 2
    Path("mutant.rs").write_text(source(cases, mutant))
    stem = compile_object("gpu", 3, True)
    error = execute(stem, rows)
    first = next(row for row in rows if row[0] == mutant)
    if error != (*first, str((first[-1] + 1) & oracle.MAX)):
        raise RuntimeError(f"Expected mutation of {first}, observed {error}")
    results["detected_mutation"] = error
    Path("results.json").write_text(json.dumps(results, indent=2))
    print(json.dumps(results))


if __name__ == "__main__":
    main()
