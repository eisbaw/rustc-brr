"""Generate independent stock and guarded projections for the cursor screen."""
import json
from pathlib import Path
import re
import sys
import time
import subprocess
import os

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / n) for n in ("whole-backend", "resolved-declarations")]
from check import control, require, sha, unicode_source
from image import Image

FLAGS = ["--edition=2021", "-Copt-level=3", "-Ccodegen-units=1", "-Cpanic=abort",
         "-Cembed-bitcode=no", "--cap-lints=allow"]
STOCK, FORK = control.RUSTC, control.CANDIDATE_RUSTC
ENV = {k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "RUSTC_GPU_"))}
ERRORS = {"decoy": "E0599", "reborrow": "E0499", "move": "E0382"}
RENAMES = {"Cursor": "Window", "initial_len": "start_size", "EOF_CHAR": "END_MARK",
           "new": "open", "prev": "previous", "nth_char": "look", "is_eof": "finished",
           "len_consumed": "offset", "chars": "rest", "bump": "advance"}


def write(path, value):
    path.write_text(json.dumps(value, default=str, indent=2) + "\n")


def invoke(folder, name, cmd, *, extra=None, code=0):
    start = time.monotonic_ns()
    run = subprocess.run(cmd, capture_output=True, timeout=120, env={**ENV, **(extra or {})})
    us = (time.monotonic_ns() - start) / 1000
    write(folder / (name + ".json"), dict(cmd=cmd, extra=extra, us=us, status=run.returncode))
    (folder / (name + ".out")).write_bytes(run.stdout)
    (folder / (name + ".err")).write_bytes(run.stderr)
    log = run.stderr.decode(errors="replace")
    require(run.returncode == code and "internal compiler error" not in log,
            (folder, name, run.returncode, log[-1500:]))
    return us, log


def source(folder):
    lexer = unicode_source("rustc_lexer", "0.1.0")
    if folder.name == "lexer":
        xid = unicode_source("unicode-xid", "0.2.6")
        dep = folder / "libunicode_xid.rmeta"
        invoke(folder, "dependency", [STOCK, "--edition=2015", "--crate-name=unicode_xid",
               "--crate-type=lib", "-O", "--cfg", 'feature="default"', "--emit=metadata",
               xid, "-o", dep])
        return [lexer, "--crate-name=rustc_lexer", "--edition=2018", *FLAGS[1:],
                "--extern", f"unicode_xid={dep}", "--crate-type=lib"]
    raw = lexer.with_name("cursor.rs").read_text()
    caller = (HERE / "caller.rs").read_text()
    if folder.name == "renamed":
        # Retain the unrelated str::chars and the caller's own iterator operations.
        for old, new in RENAMES.items():
            raw = re.sub(rf"\b{old}\b", new, raw)
            caller = caller.replace("agg_" + old, "agg_" + new)
        raw = raw.replace("input.rest()", "input.chars()")
    elif folder.name == "decoy":
        raw = raw.replace("fn chars(&self) -> Chars<'a> {\n        self.chars.clone()",
                          "fn chars(&self) -> usize {\n        self.initial_len")
    elif folder.name in ("move", "reborrow"):
        probe = ("fn probe(&self, flag: bool) -> Chars<'a> { let x = self.chars.clone(); "
                 "if flag { let y = x; } x }" if folder.name == "move" else
                 "fn probe(&mut self) -> Option<char> { let a = &mut self.chars; "
                 "let b = &mut self.chars; a.next() }")
        raw = raw[:raw.rindex("}")] + probe + "\n}\n"
    (folder / "cursor.rs").write_text(raw)
    (folder / "caller.rs").write_text(caller)
    src = folder / "lib.rs"
    src.write_text("mod cursor;\n")
    return [src, "--crate-name=cursor_test", "--crate-type=lib", *FLAGS]


def project(folder):
    flags = source(folder)
    error = ERRORS.get(folder.name)
    stock = [STOCK, *flags]
    report = {}
    report["stock_us"], log = invoke(folder, "stock", [*stock, "--error-format=json",
        "--emit=metadata", "-o", folder / "stock.rmeta"], code=1 if error else 0)
    if error:
        primary, = [s for row in map(json.loads, log.splitlines())
                    if (row.get("code") or {}).get("code") == error
                    for s in row["spans"] if s["is_primary"]]
        report["error"] = [error, primary["byte_start"], primary["byte_end"]]
    elif folder.name != "lexer":
        for tag in ("thir-tree", "mir"):
            invoke(folder, tag, [*stock, "-Zmir-opt-level=0", "-Zunpretty=" + tag])
    forbidden = folder / "unexpected.rmeta"
    for mode in ("DECLS", "TYPED"):
        out = folder / (mode + ".qin")
        fail = mode == "TYPED" and error == "E0599"
        env = {"RUSTC_GPU_QUERY_" + mode: "1", "RUSTC_GPU_SOURCE_ABI": control.PIN[:9],
               "RUSTC_GPU_QUERY_INPUT": str(out)}
        if folder.name == "lexer":
            env["RUSTC_GPU_QUERY_IMPORT"] = "unicode_xid"
        us, log = invoke(folder, mode, [FORK, *flags, "--sysroot", control.SYSROOT,
            "--emit=metadata", "-o", forbidden], extra=env, code=1 if fail else 0)
        require(not forbidden.exists() and out.exists() != fail, (folder, mode, log))
        if fail:
            require(error in log, log)
            report[mode] = dict(host_error=error, process_us=us)
        else:
            image = Image(out)
            require(image.magic == (b"QIN4" if mode == "DECLS" else b"QIN3"), out)
            report[mode] = dict(prepare_us=int(re.search(r"prepare_us=(\d+)", log)[1]),
                                process_us=us, bytes=out.stat().st_size, sha=sha(out.read_bytes()))
    write(folder / "inputs.json", report)
    return report
