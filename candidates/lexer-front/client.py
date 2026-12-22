"""Link only the accepted device functions into a private stock Rust test library."""

import shutil

# UnicodeXID is an external dependency, linked by a separately compiled
# Rust caller. These symbols provide its trait implementation for char.
BRIDGE = r"""
#[no_mangle] pub extern "C" fn front_xid_start(c:u32)->u32 {
    unicode_xid::UnicodeXID::is_xid_start(char::from_u32(c).unwrap()) as u32
}
#[no_mangle] pub extern "C" fn front_xid_continue(c:u32)->u32 {
    unicode_xid::UnicodeXID::is_xid_continue(char::from_u32(c).unwrap()) as u32
}
"""
PROBE = r"""
use rustc_lexer as stock;
use front as native;
use stock::unescape::Mode;
fn main(){
    let mut matched=0;
    for c in (0..=0x10ffff).filter_map(char::from_u32) {
        let v=c as u32;
        assert_eq!(native::is_whitespace(v),stock::is_whitespace(c) as u32);
        assert_eq!(native::is_id_start(v),stock::is_id_start(c) as u32);
        assert_eq!(native::is_id_continue(v),stock::is_id_continue(c) as u32);
        assert_eq!(native::is_ascii(v),stock::unescape::internal_ascii(v) as u32);
        matched+=1;
    }
    assert_eq!(native::is_ascii(u32::MAX),stock::unescape::internal_ascii(u32::MAX) as u32);
    assert_eq!(native::EOF_CHAR(),stock::internal_eof() as u32);
    for (i,c) in [Mode::Char, Mode::Str, Mode::Byte, Mode::ByteStr].into_iter().enumerate(){
        let v=i as u32;
        assert_eq!(native::in_single_quotes(v),c.in_single_quotes() as u32);
        assert_eq!(native::in_double_quotes(v),c.in_double_quotes() as u32);
        assert_eq!(native::is_bytes(v),c.is_bytes() as u32);
        assert_eq!(native::mode_clone(v),c.clone() as u32);
    }
    for (i,c) in [stock::Base::Binary,stock::Base::Octal,stock::Base::Hexadecimal,stock::Base::Decimal].into_iter().enumerate(){
        assert_eq!(native::base_clone(i as u32), c.clone() as u32);
    }
    for n in 0..=255 {
        assert_eq!(native::byte_predicate(n),stock::unescape::internal_predicate(n as u8) as u32);
    }
    println!("{} {} {} {} {}",matched,native::is_ascii(0),native::is_ascii(128),native::byte_predicate(13),native::is_whitespace(0x2029));
}
"""


def test(raw, case, folder, r, xid, stock):
    timings = {}

    def invoke(label, *args):
        p, timings[label] = raw.stock(folder, label, list(args))
        return p.stdout

    def rust(label, *args):
        return invoke(
            label,
            raw.control.RUSTC,
            "--edition=2021",
            "-O",
            "--cap-lints=allow",
            "--extern",
            f"unicode_xid={xid}",
            *args,
        )

    invoke("inspect", "readelf", "-aW", "native.o")
    invoke("code", "objdump", "-dr", "native.o")
    invoke("archive", "ar", "crs", "libdevice.a", "native.o")
    declarations = []
    wrappers = []
    called = []
    for i, b in enumerate(r["owners"], 1):
        if b["reason"]:
            continue
        name = b["name"]
        if b["derive"] == "Clone":
            name = "base_clone" if b["file"] == "lib.rs" else "mode_clone"
        if b["kind"] == "Closure":
            raw.require("skip_ascii_whitespace" in b["path"], b["path"])
            name = "byte_predicate"
        called.append(name)
        sym = f"raw_{i:03}"
        arg = "v:u32" if b["input"] else ""
        value = "v" if arg else ""
        declarations.append(f"fn {sym}({arg}) -> u32;")
        wrappers.append(f"pub fn {name}({arg}) -> u32 {{unsafe{{{sym}({value})}}}}")
    expected = set(
        "base_clone mode_clone byte_predicate is_ascii is_whitespace is_id_start is_id_continue in_single_quotes in_double_quotes is_bytes EOF_CHAR".split()
    )
    if case == "public":
        expected.add("start_bool")
    raw.require(len(called) == len(expected) and set(called) == expected, called)
    adapter = (
        BRIDGE
        + '#[link(name="device",kind="static")] extern "C" {\n'
        + "\n".join(declarations)
        + "\n}\n"
        + "\n".join(wrappers)
    )
    (folder / "front.rs").write_text(adapter)
    rust(
        "adapter",
        "--crate-type=rlib",
        "front.rs",
        "-L",
        "native=.",
        "-o",
        "libfront.rlib",
    )
    contents = invoke("members", "ar", "t", "libfront.rlib")
    raw.require(
        contents.splitlines().count(b"native.o") == 1
        and invoke("member", "ar", "p", "libfront.rlib", "native.o")
        == (folder / "native.o").read_bytes(),
        "changed device object",
    )
    # Separate comparator crate makes two private definitions and the
    # original byte predicate callable. The primary HIR oracle is pristine.
    copy = shutil.copytree(folder / "src", folder / "expose")
    (pred,) = [x for x in stock if "skip_ascii_whitespace::{closure" in x["path"]]
    predicate = (
        (copy / "unescape.rs").read_bytes()[pred["start"] : pred["end"]].decode()
    )
    with (copy / "unescape.rs").open("a") as out:
        out.write("\npub fn internal_ascii(n:u32)->bool {is_ascii(n)}\n")
        out.write(f"pub fn internal_predicate(n:u8)->bool {{({predicate})(n)}}\n")
    with (copy / "lib.rs").open("a") as out:
        out.write("\npub fn internal_eof()->char {cursor::EOF_CHAR}\n")
    invoke(
        "exposed",
        raw.control.RUSTC,
        "--edition=2018",
        "--crate-type=rlib",
        "--crate-name=rustc_lexer",
        "--cap-lints=allow",
        "-O",
        "--extern",
        f"unicode_xid={xid}",
        "expose/lib.rs",
        "-o",
        "libexposed.rlib",
    )
    probe = PROBE
    if case == "public":
        probe = probe.replace(
            "let v=c as u32;",
            "let v=c as u32;assert_eq!(native::start_bool(v),stock::start_bool(c) as u32);",
        )
    (folder / "probe.rs").write_text(probe)
    rust(
        "native-client",
        "probe.rs",
        "--extern",
        "front=libfront.rlib",
        "--extern",
        "rustc_lexer=libexposed.rlib",
        "-L",
        f"dependency={xid.parent}",
        "-o",
        "probe",
    )
    output = invoke("execute", "./probe").decode().split()
    raw.require(output[0] == "1112064", output)
    return dict(observed=output, timings_ns=timings, called=called)
