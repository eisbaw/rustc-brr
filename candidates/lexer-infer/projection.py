"""Fresh untyped inputs and independent stock controls for CUDA inference."""
import importlib.util
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("tokens", HERE.parent / "lexer-token/run.py")
tokens = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tokens)
native = tokens.native
projection = native.lowering.projection
from inputs import invoke, write, STOCK, FORK, require, control, sha, FLAGS, unicode_source
from image import Image

CASES = ("original", "edited", "method", "capture", "decoy", "mismatch", "loan")
INVALID = dict(decoy="E0599", mismatch="E0308", loan="E0499")
CANONICAL = {"RUSTC_GPU_QUERY_CANONICAL": "1"}
FAST = {"RUSTC_GPU_QUERY_FAST": "1"}


def flags_for(d, case):
    d.mkdir(parents=True)
    dep = d / "libunicode_xid.rlib"
    invoke(d, "dependency", [STOCK, "--edition=2015", "--crate-name=unicode_xid", "--crate-type=lib",
           "-O", "-Cpanic=abort", "-Cembed-bitcode=no", "--cfg", 'feature="default"',
           unicode_source("unicode-xid", "0.2.6"), "-o", dep])
    lib = unicode_source("rustc_lexer", "0.1.0")
    if case != "original":
        lib = shutil.copytree(lib.parent, d.parent / "src") / "lib.rs"
        p = lib.with_name("unescape.rs")
        start = "let mut chars = literal_text.chars();"
        changes = {
            "edited": (r"'n' => '\n',", "'n' => 'N',"),
            "method": ("if mode.in_single_quotes()", "if mode.in_double_quotes()"),
            "capture": ("literal_text.len() - chars.as_str().len()", "literal_text.len()"),
            "decoy": ("mode.is_bytes()", "chars.is_bytes()"),
            "mismatch": (r"first_char != '\\'", "first_char != 1u32"),
            "loan": (start, start + " let held = &mut chars; let second = &mut chars; held.next(); second.next();"),
        }
        tokens.replace(p, *changes[case])
    return [lib, "--crate-name=rustc_lexer", "--edition=2018", *FLAGS[1:],
            "--extern", f"unicode_xid={dep}", "--crate-type=lib"]


def resolved(d, flags):
    row = projection.project(d, FORK, flags, "QIN4", "QIN4", extra=CANONICAL)
    path = d / "QIN4.qin"
    q = Image(path)
    require(q.magic == b"QIN4" and len(q.bodies) == 74 and not q.typed, path)
    return dict(**row, bytes=path.stat().st_size, sha=sha(path.read_bytes()),
                source=sha(flags[0].with_name("unescape.rs").read_bytes()),
                dep=sha((d / "libunicode_xid.rlib").read_bytes()), candidates=len(q.candidates))


def control_images(d, case, flags):
    data = {}
    if case in INVALID:
        _, log = invoke(d, "invalid", [STOCK, *flags, "--emit=metadata", "--error-format=json",
                        "-o", d / "unexpected.rmeta"], code=1)
        data["diagnostic"] = dict(code=INVALID[case], span=native.guards.primary(
                                  log, INVALID[case], flags[0].with_name("unescape.rs")))
        if case != "loan":
            return data
    data["typed"] = projection.project(d, FORK, flags, "QIN5")
    if case == "loan":
        return data
    invoke(d, "stock-thir", [STOCK, *flags, "-Zunpretty=thir-tree"])
    lib = d / "librustc_lexer.rlib"
    data["stock_rlib_us"], _ = invoke(d, "stock-library", [STOCK, *flags, "-o", lib])
    data["stock"] = native.execute(d, "stock", ["--cfg", "pristine", "--extern",
                                             f"rustc_lexer={lib}", "-L", f"dependency={d}"])
    return data
