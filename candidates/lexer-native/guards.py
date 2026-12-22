"""Reproduce the cursor ABI, ownership and projection-pair controls on fresh inputs."""
import json
from pathlib import Path
import re

from image import Image
from inputs import FLAGS, FORK, STOCK, control, invoke, require, sha, unicode_source

HERE = Path(__file__).resolve().parent
CLIENT = """#[cfg(stock)] mod subject {
    include!("cursor.rs");
    pub fn go(){println!("{}",Cursor::probe("abc",41));}
}
#[cfg(stock)] fn main(){subject::go()}
#[cfg(not(stock))] extern "C"{fn agg_probe(p:*const u8,len:usize,n:usize)->usize;}
#[cfg(not(stock))] fn main(){println!("{}",unsafe {agg_probe("abc".as_ptr(),3,41)});}
"""


def primary(log, error, source):
    span, = [s for row in map(json.loads, log.splitlines())
             if (row.get("code") or {}).get("code") == error
             for s in row["spans"] if s["is_primary"]]
    require(Path(span["file_name"]) == source, span)
    return [span["byte_start"], span["byte_end"]]


def distort_core(path, crate="core"):
    im = Image(path)
    c, = [c for c in im.crates if im.text(c[3]) == crate]
    identity = im.text(c[4]).encode()
    data = bytearray(path.read_bytes())
    pos = data.index(identity) + len(identity) - 4
    data[pos] = ord("1") if data[pos] != ord("1") else ord("2")
    path.write_bytes(data)
    other = Image(path)
    require(other.text(c[4]) != im.text(c[4]), c)


def check(root):
    worker = root / "worker"
    invoke(root, "build-guards", ["/usr/local/cuda/bin/nvcc", "-ccbin", "/usr/bin/g++",
           "-arch=sm_121", "-O2", "-std=c++17", HERE.parent / "borrowed-aggregates/worker.cu",
           "-o", worker], extra={"PATH": "/usr/local/cuda/bin:/usr/bin:/bin"})
    report = dict(worker=sha(worker.read_bytes()))
    base = unicode_source("rustc_lexer", "0.1.0").with_name("cursor.rs").read_text()
    for name, probe, code in [
        ("pair", "fn probe(input:&'a str,n:usize)->usize { n }", 0),
        ("whole", "fn probe(&mut self)->Option<char>{ let a=&mut self.chars; self.chars(); a.next() }", 3),
        ("stale", None, 2), ("mixed", None, 2),
    ]:
        d = root / name
        d.mkdir()
        row = report[name] = {}
        cursor = d / "cursor.rs"
        cursor.write_text(base[:base.rindex("}")] + probe + "\n}\n" if probe else base)
        src = d / "lib.rs"
        src.write_text("mod cursor;\n")
        flags = [src, "--crate-name=cursor_test", "--crate-type=lib", *FLAGS, "--emit=metadata"]
        _, log = invoke(d, "stock", [STOCK, *flags, "--error-format=json", "-o", d / "stock.rmeta"],
                        code=int(name == "whole"))
        if name == "whole":
            row["stock"] = primary(log, "E0502", cursor)
        if name == "pair":
            client = d / "main.rs"
            client.write_text(CLIENT)
            invoke(d, "caller", [STOCK, *FLAGS, client, "--cfg", "stock", "-o", d / "exe-stock"])
            invoke(d, "baseline", [d / "exe-stock"])
            row["stock"] = (d / "baseline.out").read_text().strip()
            require(row["stock"] == "41", row)
        for tag in ("DECLS", "TYPED"):
            if name == "stale" and tag == "TYPED":
                edited = base.replace(r"'\0'", r"'\n'")
                require(base != edited and len(edited) == len(base), name)
                cursor.write_text(edited)
            path = d / (tag + ".qin")
            invoke(d, tag, [FORK, *flags, "--sysroot", control.SYSROOT, "-o", d / "never.rmeta"],
                   extra={"RUSTC_GPU_QUERY_" + tag: "1", "RUSTC_GPU_SOURCE_ABI": control.PIN[:9],
                          "RUSTC_GPU_QUERY_INPUT": str(path)})
            require(not (d / "never.rmeta").exists(), path)
            if name == "mixed" and tag == "TYPED":
                distort_core(path)
        for cut in (("resolved", "typed") if probe else ("typed",)):
            for mode in ("cpu", "gpu"):
                tag = cut + "-" + mode
                obj = d / (tag + ".o")
                _, log = invoke(d, tag, [worker, mode, d / "DECLS.qin",
                    d / "TYPED.qin" if cut == "typed" else "-", obj, "diagnostic"], code=code)
                require(obj.exists() == (code == 0), tag)
                if code == 0:
                    exe = d / ("exe-" + tag)
                    invoke(d, tag + "-link", [STOCK, *FLAGS, client, f"-Clink-arg={obj}", "-o", exe])
                    invoke(d, tag + "-call", [exe])
                    row[tag] = (d / (tag + "-call.out")).read_text().strip()
                    require(row[tag] == row["stock"], row)
                elif code == 3:
                    im = Image(d / "DECLS.qin")
                    start, = [a for a, _, f, _ in im.files
                              if im.text(f) == str(cursor)]
                    lo, hi = re.findall(r"probe error=E0502 node=\d+ lo=(\d+) hi=(\d+)",
                                        (d / (tag + ".out")).read_text())[0]
                    row[tag] = [int(lo) - start, int(hi) - start]
                    require(row[tag] == row["stock"], row)
                else:
                    require("invalid QIN projection" in log, log)
                    row[tag] = log.strip()
    return report
