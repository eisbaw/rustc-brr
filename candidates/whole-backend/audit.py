"""One real typed crate, including a long chain, a large unwinding frame and ABI probes."""
from array import array
import json
from pathlib import Path
import random
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "typed-mir"))
import check_typed as typed
from check_typed import check, control, require, sha


def generated(seed):
    rng = random.Random(seed)
    chain = "\n".join(f"v = (v ^ {rng.getrandbits(63)}) + seed;" for _ in range(310))
    return f"""#![no_std]
pub fn divide(x:u8)->u8 {{ x / 3 }}
pub fn fixed(_i:usize)->u64 {{ 7 }}
pub fn niche(x:Option<&u64>)->u64 {{ match x {{ Some(p)=>*p,None=>0 }} }}
#[inline(never)] fn mix(a:u64, b:u64)->u64 {{ (a * 17) ^ b }}
pub fn large(x:&[u64], i:usize, seed:u64)->u64 {{
    let mut v=seed;
    {chain}
    let y = mix(v, seed);
    x[i] ^ y ^ seed ^ v
}}
"""


CLIENT = """use std::cell::Cell;
use std::panic::{catch_unwind, AssertUnwindSafe};

struct DropCount<'a>(&'a Cell<u64>);
impl Drop for DropCount<'_> {
    fn drop(&mut self) {
        assert!(std::thread::panicking());
        self.0.set(self.0.get()+1);
    }
}
fn main() {
    let count = Cell::new(0);
    assert!(catch_unwind(AssertUnwindSafe(|| {
        let _d = DropCount(&count);
        std::hint::black_box(subject::large(&[1], 2, 77));
    })).is_err());
    assert_eq!(count.get(),1);
    assert_eq!(subject::niche(None),0);
    for x in 0..=255u8 {
        let y = x as u64;
        assert_eq!(subject::divide(x), x/3);
        assert_eq!(subject::fixed(x as usize), 7);
        assert_eq!(subject::niche(Some(&y)), y);
        println!("{}", subject::large(&[y], 0, y));
    }
}
"""


def corruption(root):
    words = array("I", (root / "record/request").read_bytes())
    require(words.tobytes()[:4] == b"GPU4", "wrong mode")
    cases = {}
    for d in range(6, 6 + 12 * words[2], 12):
        if words[d] != 1:
            continue
        name = words.tobytes()[4*words[d+1]:4*words[d+1] + words[d+2]]
        start = words[d+4]
        for pc in range(start, start + 20 * words[d+5], 20):
            op = words[pc]
            if op == 5 and words[pc+10:pc+15].tolist() == [1, 3, 0, 0, 1]:
                cases["noncanonical literal"] = (pc + 11, [259])
                cases["bad arithmetic width"] = (pc + 14, [2])
            if op == 1 and b"fixed" in name and words[pc+15:pc+20].tolist() == [8, 0, 0, 0, 8]:
                cases["indexed non-array"] = (pc + 18, [2, 0x80008])
            if op == 22 and words[pc+10] and words[pc+15]:
                cases["panic argument contract"] = (pc + 10, [0] * 10)
    require(len(cases) == 4, cases)
    for reason, (offset, replacements) in cases.items():
        bad = words[:]
        bad[offset:offset+len(replacements)] = array("I", replacements)
        data = bad.tobytes()
        (root / reason.replace(" ", "-")).write_bytes(data)
        # Never install or run the output of a corrupt request.
        result = subprocess.run([check.WORKER], input=data, capture_output=True, timeout=30)
        require(result.returncode == 1 and not result.stdout and reason.encode() in result.stderr,
                (reason, result.returncode, result.stderr[-500:]))
    return cases


def main():
    root = check.begin("whole-audit-")
    source = root / "lib.rs"
    client = root / "main.rs"
    seed = 520023
    source.write_text(generated(seed))
    client.write_text(CLIENT)
    for mode in ("control", "unoptimized", "record"):
        rlib, _ = typed.build(root, "audit", source, mode)
        values, error = typed.run(typed.link(rlib, client))
        require(b"index out of bounds" in error, error)
        if mode == "control":
            expected = values
        require(values == expected and len(values.splitlines()) == 256, mode)
    obj = root / "audit.o"
    obj.write_bytes((root / "record/reply").read_bytes()[:-16])
    asm = control.output("objdump", "-dr", obj)
    body, = [b for b in asm.split("\n\n") if "large" in b.splitlines()[0]]
    frames = control.output("readelf", "-wf", obj)
    extent = max(map(int, re.findall(r"DW_CFA_def_cfa_offset: (\d+)", frames)))
    require(extent > 4096 and "stp\tx19, x20" in body and "str\txzr, [sp]" in body and
            "panic_bounds_check" in body, f"missing unwind probe, largest CFA {extent}")
    result = dict(seed=seed, source=sha(source.read_bytes()), values=sha(expected),
                  largest_cfa=extent, corruptions=corruption(root))
    (root / "audit.json").write_text(json.dumps(result, indent=2))
    print(result)


if __name__ == "__main__":
    main()
