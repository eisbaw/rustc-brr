"""Feed only source bytes to both native workers. Load stock oracles after all runs."""

from pathlib import Path
import re
import runpy
import secrets
import shutil
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
front = HERE.parent / "lexer-front"
sys.path.insert(0, str(front))
base = SimpleNamespace(**runpy.run_path(str(front / "experiment.py")))
stock_client = SimpleNamespace(**runpy.run_path(str(HERE / "client.py")))
contracts = SimpleNamespace(**runpy.run_path(str(HERE / "contracts.py")))
view_check = SimpleNamespace(**runpy.run_path(str(HERE / "view_check.py")))
raw = base.raw
require = raw.require
OUT = raw.ROOT / "runs/lexer-source-graph"
raw.INVALID.update(
    stale_binding=(11, "E0308"), escape=(10, "E0515"), nested_obligation=(7, "E0369")
)


def edited(root, source):
    folders, cutoff = base.edited(root, source)
    fresh = secrets.token_hex(4)
    for case in (
        "escape",
        "nested_obligation",
        "payload",
        "renamed",
        "constructor",
        "stale_binding",
        "callback",
        "view_edit",
    ):
        folder = folders[case] = root / case
        shutil.copytree(source, folder / "src")
        lib = folder / "src/lib.rs"
        text = lib.read_text()
        if case == "view_edit":
            start = text.index("pub fn strip_shebang")
            end = text.index("\n}", start)
            prefix = secrets.choice(["%!", "&!"])
            edited = re.sub(r"\binput\b", f"arg_{fresh}", text[start:end])
            text = (
                text[:start]
                + edited.replace("#!", prefix).replace(r"'\n'", "'|'")
                + text[end:]
            )
            cursor = folder / "src/cursor.rs"
            old = cursor.read_text()
            require(old.count(r"'\0'") == 2, case)
            cursor.write_text(old.replace(r"'\0'", "'~'", 1).replace(r"'\0'", "'Q'"))
        elif case == "callback":
            src = folder / "src/unescape.rs"
            src.write_text(re.sub(r"\bF\b", "G" + fresh, src.read_text()))
        elif case == "constructor":
            old = "fn new(kind: TokenKind, len: usize) -> Token {\n        Token { kind, len }"
            require(text.count(old) == 1, case)
            text = text.replace(
                old,
                f"fn new(tag_{fresh}: TokenKind, size_{fresh}: usize) -> Token {{\n        Token {{ len: size_{fresh}, kind: tag_{fresh} }}",
            )
        elif case == "stale_binding":
            text = text.replace("Token { kind, len }", "Token { kind: len, len }")
        elif case == "escape":
            text += f"\npub fn escaped_{fresh}()->&'static u32{{let temp_{fresh}=7; &temp_{fresh}}}\n"
        elif case == "nested_obligation":
            text += "\n#[derive(Debug)] pub enum Leaf { A, B }\n#[derive(PartialEq)] pub enum Bad { A { slot: Leaf } }\n"
        elif case == "renamed":
            old = "is_whitespace(c: char) -> bool"
            require(text.count(old) == 1, case)
            start = text.index(old)
            end = text.index("\n}", start)
            text = (
                text[:start]
                + re.sub(r"\bc\b", f"letter_{fresh}", text[start:end])
                + text[end:]
            )
        else:
            text = text.replace(
                "LineComment,\n    BlockComment { terminated: bool },",
                "BlockComment { terminated: bool },\n    LineComment,",
            )
            text += f"""
#[derive(Clone, Copy, PartialEq, Eq, Ord, PartialOrd, Debug)]
pub enum Fresh{fresh} {{
    Unit,
    Payload {{ name_{fresh}: u32, kind: Base, size: usize, active: bool }},
}}
"""
        lib.write_text(text)
    return folders, cutoff


def decode(raw, folder, mode):
    product = base.verify.decode(raw, folder, mode, trailer=contracts.SIZE)
    if product["error"]:
        return product
    contracts.decode(raw, folder, mode, product)
    generated = 0
    for b in product["owners"]:
        if b["derive"]:
            require(not b["reason"], b["path"])
            generated += 1
        b["view"] = bool(b["ir"] and b["ir"][0][0] == 48)
        special = bool(b["ir"] and b["ir"][0][0] == 32)
        b["aggregate"] = special and bool(b["derive"])
        b["constructor"] = special and not b["derive"]
        if special:
            require(b["ir"][-1][0] == 39, b["path"])
            require(
                [i for i, x in enumerate(b["ir"]) if x[0] == 40]
                == ([len(b["ir"]) - 2] if b["constructor"] else []),
                b["path"],
            )
            for i, (op, _, a, v, target, nxt) in enumerate(b["ir"]):
                require(32 <= op <= 40 and nxt == i + 1, op)
                if op in (34, 37):
                    require(i < target < len(b["ir"]), target)
    require(sum(b["constructor"] for b in product["owners"]) == 1, "constructor")
    product["generated"] = generated
    return product


def compare(raw, folder, result, stock, thir):
    contracts.compare(raw, folder, result, stock, thir)
    verified = compare_nonflow(raw, folder, result, stock, thir)
    require(len(verified) == result["accepted"], len(verified))
    return verified


def compare_nonflow(raw, folder, result, stock, thir):
    # Keep the original module indices for call targets inside view bodies.
    scalars = [
        b
        for b in result["owners"]
        if not b["aggregate"]
        and not b["view"]
        and not (b["ir"] and b["ir"][0][0] == 80)
    ]
    verified = base.verify.compare(
        raw, folder, dict(result, owners=scalars), stock, thir
    )
    types, sites = stock_client.inventory(folder)
    source = b"".join(raw.inputs(folder / "src"))
    oracle = {o["path"]: o for o in stock}
    verified.update(view_check.compare(raw, base.verify, folder, result, oracle, thir))
    ids = {}
    primitives = {"bool": 2, "u8": 4, "u32": 5, "usize": 8}

    def identifier(node):
        return re.match(rb"\w+", source[node["binding"] :])[0].decode()

    def shape(nodes, index, name):
        node = nodes[index]
        rows = types[name][1]
        require(
            node["kind"] == "Match"
            and identifier(node) == name
            and node["type"] >= 64
            and ids.setdefault(name, node["type"]) == node["type"],
            name,
        )
        require(node["value"] == len(rows) == len(node["children"]), name)
        for tag, (arm, (variant, fields)) in enumerate(
            zip(node["children"], rows, strict=True)
        ):
            v = nodes[arm]
            require(
                v["kind"] == "Arm" and identifier(v) == variant and v["value"] == tag,
                variant,
            )
            for i, (slot, (field, ty)) in enumerate(
                zip(v["children"], fields, strict=True)
            ):
                f = nodes[slot]
                require(
                    f["kind"] == "FieldExpr"
                    and identifier(f) == field
                    and f["value"] == i,
                    slot,
                )
                if ty in primitives:
                    require(f["type"] == primitives[ty] and not f["children"], field)
                else:
                    (child,) = f["children"]
                    shape(nodes, child, ty)
                    require(f["type"] == nodes[child]["type"], ty)

    for b in result["owners"]:
        if not b["aggregate"]:
            continue
        row = oracle[b["path"]]
        method = row["derive"]
        name = sites[row["file"], row["start"], method]
        path = types[name][0].removeprefix("stock::")
        arg = "&'{erased} " + path
        methods = {
            "Clone": (2, b["input"], f"fn({arg}) -> {path}"),
            "PartialEq": (3, 2, f"fn({arg}, {arg}) -> bool"),
            "Eq": (4, 1, f"fn({arg})"),
            "PartialOrd": (
                5,
                10,
                f"fn({arg}, {arg}) -> std::option::Option<std::cmp::Ordering>",
            ),
            "Ord": (6, 9, f"fn({arg}, {arg}) -> std::cmp::Ordering"),
            "Debug": (
                7,
                11,
                "fn("
                + arg
                + ", &'{erased} mut std::fmt::Formatter<'{erased}>) -> std::result::Result<(), std::fmt::Error>",
            ),
        }
        tag, ty, signature = methods[method]
        actual = re.search(
            r"body_type: (?:Fn|Const)\(\s+([^\n]+),", thir[row["def_id"]]
        )[1]
        root = b["graph"][b["root"]]
        require(
            actual == signature
            and root["kind"] == "Block"
            and root["value"] == b["ir"][0][2] == tag
            and b["result"] == ty
            and identifier(root) == name,
            (signature, actual),
        )
        (match,) = root["children"]
        shape(b["graph"], match, name)
        require(b["input"] == ids[name] and b["input"] == b["ir"][0][3], name)
        verified[b["path"]] = dict(
            receiver=name,
            method=method,
            stock_signature=actual,
            shape_nodes=b["count"],
            instructions=b["nir"],
        )
    require(len(set(ids.values())) == len(ids), ids)
    return verified


if __name__ == "__main__":
    base.screen(
        worker=OUT,
        edits=edited,
        decode=decode,
        compare=compare,
        caller=stock_client.test,
        extra=8,
        response=base.verify.SIZE + contracts.SIZE,
        required=39,
        trap_edits=(
            "payload",
            "escape",
            "renamed",
            "constructor",
            "stale_binding",
            "callback",
            "view_edit",
        ),
        abi="private UTF-8 views, scalar u32 and packed active enum fields, with a stock UnicodeXID implementation at final link",
    )
