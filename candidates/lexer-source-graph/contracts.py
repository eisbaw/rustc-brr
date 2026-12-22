"""Decode the terminal declaration table and audit it against stock HIR and THIR."""

import re
import struct

ROW = struct.Struct("<76I")
SIZE = ROW.size * 257
LEAVES = {
    1: "()",
    2: "bool",
    3: "char",
    4: "u8",
    5: "u32",
    8: "usize",
    12: "str",
    19: "'{erased}",
}
LIBRARY = {
    20: "std::str::Chars",
    21: "std::option::Option",
    22: "std::result::Result",
    23: "std::ops::Range",
}


def decode(raw, folder, mode, product):
    data = (folder / (mode + ".bin")).read_bytes()[-SIZE:]
    owners = product["owners"]
    n = 0
    for i, words in enumerate(ROW.iter_unpack(data)):
        b = owners[i - 1] if 0 < i <= len(owners) else None
        if not b or b["derive"] or b["kind"] == "Closure":
            raw.require(not any(words), ("unexpected declaration", i))
            continue
        count, arity, error, bound = words[:4]
        raw.require(
            not error
            and 0 < count <= 32
            and arity <= 8
            and not any(words[4 + arity : 12])
            and not any(words[12 + 2 * count :]),
            (b["path"], words[:4]),
        )
        b["contract"] = dict(
            bindings=words[4 : 4 + arity],
            bound=bound,
            terms=[
                (code & 65535, code >> 16, origin)
                for code, origin in zip(
                    words[12 : 12 + count * 2 : 2],
                    words[13 : 13 + count * 2 : 2],
                    strict=True,
                )
            ],
        )
        n += 1
    product["declarations"] = n


def compare(raw, folder, result, stock, thir):
    require = raw.require
    data = raw.inputs(folder / "src")
    source = b"".join(data)
    offsets = {f: sum(map(len, data[:i])) for i, f in enumerate(raw.FILES)}
    sections = {
        int(s.split(":")[1].split()[0]): s
        for s in re.split(
            r"(?=^DefId\()", (folder / "oracle-hir.out").read_text(), flags=re.M
        )
        if s.startswith("DefId(")
    }
    rows = {b["path"]: b for b in stock if not b["derive"] and b["kind"] != "Closure"}
    files = {}
    audit = {}

    def identifier(origin):
        require(
            0 < origin < len(source)
            and not re.match(rb"\w", source[origin - 1 : origin]),
            origin,
        )
        return re.match(rb"\w+", source[origin:])[0].decode()

    def check(b):
        key = b["path"]
        row = rows[key]
        hir = sections[row["owner"]]
        base = offsets[row["file"]]
        c = b["contract"]
        params = hir.split(f"\n        {row['body_id']}: Body {{\n", 1)[1].split(
            "            value: Expr {", 1
        )[0]
        bindings = []
        for pat in re.findall(r"pat: Pat \{(.*?)default_binding_modes:", params, re.S):
            name = re.search(r"^ +([\w]+)#0,$", pat, re.M)[1]
            span = re.search(r"^ +span: (.*),$", pat, re.M)[1]
            file, lo, hi, *_ = raw.oracle.location(span, folder / "src", files)
            require(file == row["file"], key)
            (token,) = re.finditer(
                rb"\b" + name.encode() + rb"\b", source[base + lo : base + hi]
            )
            bindings.append(base + lo + token.start())
        require(bindings == list(c["bindings"]), (key, bindings, c["bindings"]))
        pos = 0
        terms = c["terms"]

        def read():
            nonlocal pos
            kind, arity, origin = terms[pos]
            pos += 1
            require(bool(origin) == (kind in (13, 14, 15, 25)), key)
            args = [read() for _ in range(arity)]
            inner = ", ".join(args)
            if kind in LEAVES:
                require(not arity, key)
                return LEAVES[kind]
            if kind in (13, 14):
                name = identifier(origin)
                require(
                    re.search(
                        rb"\b" + (b"struct" if kind == 13 else b"enum") + rb"\s+$",
                        source[:origin],
                    ),
                    name,
                )
                file = next(f for f in reversed(raw.FILES) if offsets[f] <= origin)
                prefix = "" if file == "lib.rs" else file[:-3] + "::"
                return prefix + name + (f"<{inner}>" if args else "")
            if kind == 18:
                return f"({inner})"
            if kind in LIBRARY:
                require(arity == (2 if kind == 22 else 1), key)
                return f"{LIBRARY[kind]}<{inner}>"
            if kind in (15, 25):
                name = identifier(origin)
                require(
                    base + row["start"] <= origin < base + row["end"]
                    and source[origin - 1 : origin] == b"<"
                    and arity == (kind == 25),
                    key,
                )
                return name + (": FnMut" + inner if kind == 25 else "/#0")
            require(arity == 1 and kind in (16, 17, 24), key)
            if kind == 24:
                return f"impl Iterator<Item = {inner}>"
            return "&'{erased} " + ("mut " if kind == 17 else "") + inner

        args = [read() for _ in bindings]
        output = read()
        signature = (
            output
            if row["kind"] == "Const"
            else "fn("
            + ", ".join(args)
            + ")"
            + (" -> " + output if output != "()" else "")
        )
        actual = re.search(
            r"body_type: (?:Fn|Const)\(\s+([^\n]+),", thir[row["def_id"]]
        )[1]
        if output.startswith("impl Iterator"):
            # Compare only the Item constraint of the pinned FromFn closure.
            match = re.fullmatch(
                r'(fn\(.*?\) -> )std::iter::FromFn<Closure\(.*?extern "RustCall" fn\(\(\)\) -> std::option::Option<([^<>]+)>, bound_vars: .*',
                actual,
            )
            require(
                match
                and signature == match[1] + "impl Iterator<Item = " + match[2] + ">",
                (key, signature, actual),
            )
        else:
            require(signature == actual, (key, signature, actual))
        bound = None
        require(hir.count("ident: FnMut#0,") == int(bool(c["bound"])), key)
        if c["bound"]:
            require(c["bound"] == pos and terms[pos][0] == 25, key)
            bound = read()
            # THIR erases predicates. Check the bound against the declaration
            # and the resolved FnMut argument paths retained in stock HIR.
            text = (
                source[base + row["start"] : base + row["end"]]
                .decode()
                .split("{", 1)[0]
            )
            local = re.sub(r"(?:\w+::)+", "", bound)
            require(
                re.sub(r"\s+", "", text).endswith(
                    "where" + local.replace(" ", "") + ","
                ),
                bound,
            )
            ids = re.findall(r"ident: (\w+)#0,", hir[hir.index("ident: FnMut#0,") :])
            require(ids[: ids.index("Output")] == re.findall(r"\w+", local)[1:], bound)
        require(pos == len(terms), key)
        if b["constructor"]:
            require(signature == "fn(TokenKind, usize) -> Token", signature)
            (decl,) = re.finditer(
                rb"(?m)^pub\s+struct\s+(Token)\s*\{\s*pub\s+(kind)\s*:\s*TokenKind\s*,\s*pub\s+(len)\s*:\s*usize\s*,?\s*\}",
                data[0],
            )

            # Recount the one-based token IDs in this declaration prefix.
            # Reject syntax outside the independent scanner's small grammar.
            def nominal_id(origin):
                prefix = re.sub(rb"//[^\n]*", b"", data[0][:origin])
                token = rb"::|\w+|[{}#\[\]();,:]"
                require(not re.sub(token, b"", prefix).strip(), key)
                return 64 + 1 + len(re.findall(token, prefix))

            require(
                terms[2][2] == decl.start(1)
                and b["result"] == nominal_id(terms[2][2])
                and b["input"] == b["ir"][0][3] == nominal_id(terms[0][2]),
                key,
            )
            nodes = b["graph"]
            root = nodes[b["root"]]
            (literal,) = root["children"]
            record = nodes[literal]
            require(
                root["binding"] == record["binding"] == terms[2][2]
                and root["type"] == record["type"] == b["result"],
                key,
            )
            for i in record["children"]:
                field = nodes[i]
                (child,) = field["children"]
                path = nodes[child]
                slot = field["value"]
                require(
                    field["kind"] == "FieldExpr"
                    and field["binding"] == decl.start(2 + slot)
                    and identifier(field["binding"])
                    == identifier(base + field["token"])
                    == ("kind", "len")[slot]
                    and path["binding"] == bindings[slot]
                    and identifier(path["binding"]) == identifier(base + path["token"])
                    and field["type"] == path["type"] == (b["input"], 8)[slot],
                    field,
                )
            require(
                sorted(nodes[i]["value"] for i in record["children"]) == [0, 1], key
            )
        return dict(signature=signature, stock=actual, bindings=bindings, bound=bound)

    for b in result["owners"]:
        if "contract" in b:
            audit[b["path"]] = check(b)
    require(
        audit.keys() == rows.keys() and len(audit) == result["declarations"],
        "declaration coverage",
    )
    raw.write(folder / "contracts.json", audit)
