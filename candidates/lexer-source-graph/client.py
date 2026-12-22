"""Exercise the private packed enum ABI against stock after device publication."""

from pathlib import Path
import re
import runpy

scalar = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "lexer-front/client.py")
)
views = runpy.run_path(str(Path(__file__).with_name("view_client.py")))

# Exercise each field independently. A usize difference exclusively above bit
# 31 is important even when small discriminants fit in a w register.
VALUES = {
    "bool": ["false", "true"],
    "u8": ["0", "u8::MAX"],
    "u32": ["0", "u32::MAX"],
    "usize": ["0", "1usize << 40", "usize::MAX"],
}


def variants(body):
    """Independent reader for public enums with unit and named variants."""
    body = re.sub(r"//[^\n]*", "", body).strip()
    rows = []
    while body:
        item = re.match(r"(\w+)\s*(?:\{([^{}]*)\})?\s*(?:,|$)", body)
        if not item:
            raise ValueError(f"unsupported stock variant near {body[:60]!r}")
        fields = []
        for field in (item[2] or "").split(","):
            if field.strip():
                name, ty = field.split(":")
                fields.append((name.strip(), ty.strip()))
        rows.append((item[1], fields))
        body = body[item.end() :].strip()
    return rows


def inventory(folder):
    """Index derive sites by source byte, independently of device token IDs."""
    sites = {}
    types = {}
    for filename, module in (("lib.rs", ""), ("unescape.rs", "unescape::")):
        data = (folder / "src" / filename).read_bytes()
        for match in re.finditer(
            rb"#\[derive\(([^)]*)\)\]\s*pub\s+enum\s+(\w+)\s*\{((?:[^{}]|\{[^{}]*\})*)\}",
            data,
        ):
            name = match[2].decode()
            if name in types:
                raise ValueError(f"ambiguous enum {name}")
            types[name] = ("stock::" + module + name, variants(match[3].decode()))
            for trait in re.finditer(rb"\w+", match[1]):
                offset = match.start(1) + trait.start()
                sites[filename, offset, trait[0].decode()] = name
    return types, sites


def samples(types, name):
    if name in VALUES:
        return VALUES[name]
    path, rows = types[name]
    result = []
    for variant, fields in rows:
        stem = f"{path}::{variant}"
        if not fields:
            result.append(stem)
            continue
        choices = {field: samples(types, ty) for field, ty in fields}
        base = {field: options[0] for field, options in choices.items()}
        cases = [base]
        for field, options in choices.items():
            cases.extend({**base, field: value} for value in options[1:])
        if len(choices) > 1:
            # A nonzero trailing field after a variable-length nested payload
            # exposes an incorrect fixed offset even when padding happens to be zero.
            cases.append({field: options[-1] for field, options in choices.items()})
        for values in cases:
            args = ", ".join(f"{field}: {v}" for field, v in values.items())
            result.append(f"{stem} {{ {args} }}")
    return result


def packer(name, path, rows):
    # Matching actual Rust values gives an independent encoder for both
    # inputs and the stock result of Clone. No padding between active fields.
    arms = []
    for tag, (variant, fields) in enumerate(rows):
        pattern = f"{path}::{variant}"
        if fields:
            pattern += (
                " { "
                + ", ".join(f"{f}: v{i}" for i, (f, _) in enumerate(fields))
                + " }"
            )
        code = [f"dst.push({tag});"]
        for i, (_, ty) in enumerate(fields):
            if ty in VALUES:
                code.append(f"dst.push(*v{i} as u64);")
            else:
                code.append(f"pack_{ty}(v{i}, dst);")
        arms.append(pattern + " => { " + " ".join(code) + " }")
    return (
        f"fn pack_{name}(value:&{path}, dst:&mut Vec<u64>) {{ match value {{ "
        + ",\n".join(arms)
        + " } }"
    )


def exercise(name, path, functions, values, constructor=None):
    code = [
        f"{{ let values = [{', '.join(values)}];",
        f"let pack = |x:&{path}| {{let mut v=vec![]; pack_{name}(x,&mut v); v}};",
        "for x in &values { let left = pack(x);",
    ]
    if constructor:
        # Token::new is private. Compare to the unmodified public record
        # with the same field values, including lengths above 32 bits.
        code.append(f"""
        for len in [0usize, 7, (1usize << 40) + 3, usize::MAX] {{
            let token = stock::Token {{ kind: *x, len }};
            let mut expected = pack(&token.kind);
            expected.push(token.len as u64);
            assert!(expected.len() < WORDS);
            let (n, data) = invoke({constructor}, &left, &[len as u64]);
            assert_eq!(n, expected.len() as i32, "Token::new {{:?}}", expected);
            assert_eq!(&data[..expected.len()], expected.as_slice(), "Token::new");
            assert_eq!(data[expected.len()], POISON, "Token::new");
        }}
        """)
    compare = []
    for trait, symbol in functions.items():
        desc = f'"{name}::{trait} {{:?}}", left'
        if trait == "Clone":
            code.append(f"""
            let expected = pack(&<{path} as Clone>::clone(x));
            assert!(expected.len() < WORDS);
            let (len, data) = invoke({symbol}, &left, &left);
            assert_eq!(len, expected.len() as i32, {desc});
            assert_eq!(&data[..expected.len()], expected.as_slice(), {desc});
            assert_eq!(data[expected.len()], POISON, {desc});
            """)
        elif trait == "Debug":
            code.append(f"""
            let expected = format!("{{:?}}", x);
            assert!(expected.len() <= WORDS * 8);
            let (len, data) = invoke({symbol}, &left, &left);
            let bytes = data.map(u64::to_le_bytes);
            assert_eq!(len, expected.len() as i32, {desc});
            assert_eq!(&bytes.as_flattened()[..expected.len()], expected.as_bytes(), {desc});
            """)
        elif trait == "Eq":
            # The compiler-only field assertion has no callable stable API.
            code.append(
                f"require_eq::<{path}>(); assert_eq!(invoke({symbol}, &left, &left).0, 0, {desc});"
            )
        else:
            expr = {
                "PartialEq": "x.eq(y)",
                "PartialOrd": "x.partial_cmp(y).unwrap()",
                "Ord": "x.cmp(y)",
            }[trait]
            compare.append(
                f'assert_eq!(invoke({symbol}, &left, &right).0, {expr} as i32, "{name}::{trait} {{:?}} {{:?}}", left, right);'
            )
    if compare:
        code.extend(["for y in &values { let right = pack(y);", *compare, "}"])
    code.append("} }")
    return "\n".join(code)


PRELUDE = r"""
use rustc_lexer as stock;
type Operation = unsafe extern "C" fn(*const u64, *const u64, *mut u64) -> i32;
const POISON: u64 = 0xabababababababab;
const WORDS: usize = 64;
fn invoke(op: Operation, left: &[u64], right: &[u64]) -> (i32, [u64; WORDS]) {
    let mut dst = [POISON; WORDS];
    let ret = unsafe { op(left.as_ptr(), right.as_ptr(), dst.as_mut_ptr()) };
    (ret, dst)
}
fn require_eq<T: Eq>() {}
"""


def token_constructor(folder, owners, stock):
    indices = [
        i for i, b in enumerate(owners, 1) if b.get("constructor") and not b["reason"]
    ]
    if not indices:
        return None
    (index,) = indices
    owner = owners[index - 1]
    (row,) = [b for b in stock if b["path"] == owner["path"]]
    source = (folder / "src/lib.rs").read_bytes()
    if (
        row["file"] != "lib.rs"
        or row["name"] != "new"
        or row["kind"] != "AssocFn"
        or any(owner[k] != row[k] for k in ("name", "file", "start", "end"))
        or not re.search(rb"impl\s+Token\s*\{\s*$", source[: row["start"]])
        or not re.match(
            rb"fn\s+new\s*\(\s*\w+\s*:\s*TokenKind\s*,\s*\w+\s*:\s*usize\s*,?\s*\)\s*->\s*Token\s*\{",
            source[row["start"] : row["end"]],
        )
        or not re.search(
            rb"pub\s+struct\s+Token\s*\{\s*pub\s+kind\s*:\s*TokenKind\s*,\s*pub\s+len\s*:\s*usize\s*,?\s*\}",
            source,
        )
    ):
        raise ValueError(f"unexpected Token constructor {row}")
    return f"raw_{index:03}"


def probe(folder, owners, stock, constructor=None, view_symbols=None):
    types, sites = inventory(folder)
    reference = {row["path"]: row for row in stock}
    groups = {}
    declarations = []
    if constructor:
        declarations.append(
            f"fn {constructor}(kind:*const u64,length:*const u64,out:*mut u64) -> i32;"
        )
    for index, owner in enumerate(owners, 1):
        if (
            owner["reason"]
            or owner.get("constructor")
            or owner.get("view")
            or not owner.get("aggregate")
        ):
            continue
        oracle = reference[owner["path"]]
        trait = oracle["derive"]
        name = sites[oracle["file"], oracle["start"], trait]
        funcs = groups.setdefault(name, {})
        if trait in funcs:
            raise ValueError(f"duplicate {name}::{trait}")
        symbol = f"raw_{index:03}"
        funcs[trait] = symbol
        declarations.append(
            f"fn {symbol}(a:*const u64,b:*const u64,out:*mut u64) -> i32;"
        )
    if not groups:
        raise ValueError("no packed enum bodies reached the stock caller")
    if constructor:
        groups.setdefault("TokenKind", {})
    parts = [
        PRELUDE,
        scalar["BRIDGE"],
        '#[link(name="device",kind="static")] extern "C" {',
        *declarations,
        "}",
    ]
    parts.extend(packer(name, *spec) for name, spec in types.items())
    parts.append("fn main(){")
    counts = {}
    for name, funcs in groups.items():
        values = samples(types, name)
        counts[name] = len(values)
        symbol = constructor if name == "TokenKind" else None
        parts.append(exercise(name, types[name][0], funcs, values, symbol))
    if view_symbols:
        parts.append('print!("matched"); views::check(); println!(); }')
        parts.append(views["probe"](view_symbols))
    else:
        parts.append('println!("matched"); }')
    return "\n".join(parts), counts, groups


def test(raw, case, folder, r, xid, stock):
    # Preserve symbol numbering when selecting the original scalar controls.
    owners = r["owners"]
    constructor = token_constructor(folder, owners, stock)
    view_symbols = views["symbols"](owners, stock)
    only_scalars = [
        dict(b, reason=1)
        if b.get("aggregate")
        or b.get("constructor")
        or b.get("view")
        or (b["ir"] and b["ir"][0][0] == 80)
        else b
        for b in owners
    ]
    result = scalar["test"](raw, case, folder, dict(r, owners=only_scalars), xid, stock)
    source, counts, groups = probe(folder, owners, stock, constructor, view_symbols)
    (folder / "derived.rs").write_text(source)
    _, result["timings_ns"]["derived"] = raw.stock(
        folder,
        "derived",
        [
            raw.control.RUSTC,
            "--edition=2021",
            "-O",
            "--cap-lints=allow",
            "--extern",
            f"unicode_xid={xid}",
            "--extern",
            "rustc_lexer=librustc_lexer.rlib",
            "-L",
            "native=.",
            "-L",
            f"dependency={xid.parent}",
            "derived.rs",
            "-o",
            "derived",
        ],
    )
    p, result["timings_ns"]["derived-execute"] = raw.stock(
        folder, "derived-execute", ["./derived"]
    )
    result["view_matches"] = views["matches"](p.stdout)
    result["view_symbols"] = view_symbols
    result["called"].extend(view_symbols)
    result["called"].extend(
        f"{name}::{trait}" for name, funcs in groups.items() for trait in funcs
    )
    if constructor:
        result["called"].append("Token::new")
        result["constructor_symbol"] = constructor
    return dict(result, enum_cases=counts, enum_symbols=groups)
