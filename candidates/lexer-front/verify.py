"""Decode the independent device product and compare against stock HIR after compilation."""

import re
import struct
from collections import Counter

OP = "Invalid Block Lit Path Binary Unary Cast Call MethodCall Field If Ret Match Arm Wild Let Closure Tup Index AddrOf Assign Struct While Loop Break Continue Range Try Macro Pattern FieldExpr Array".split()
ERROR = "accepted parse signature unsupported unbound type incomplete capacity dependency".split()
HEADER = "root count reason at input result first offset nir word words symbol".split()
NODE = "op lo hi token child next type value binding".split()
R = struct.Struct("<12I")
N = struct.Struct("<9I")
SUMMARY = 23664 + 24 + 257 * 4
EXPRESSIONS = SUMMARY + 257 * R.size
MIR = EXPRESSIONS + 8192 * N.size
ELF = (MIR + 4096 * 24 + 7) & ~7
SIZE = ELF + 64 + 6 * 64 + (48 + 24) * 259 + 4096 * 24 + 16384 * 4


def decode(raw, folder, mode, *, trailer=0):
    data = raw.inputs(folder / "src")
    binary = (folder / (mode + ".bin")).read_bytes()
    raw.require(len(binary) == SIZE + trailer, len(binary))
    binary = binary[:SIZE]
    r = raw.decode(binary[:23664], data)
    error, count, mir, words, accepted, size = struct.unpack_from("<6I", binary, 23664)
    raw.require(
        not error
        and count <= 8192
        and mir <= 4096
        and words <= 16384
        and ELF + size <= SIZE,
        (error, count, mir, words),
    )
    r.update(
        nodes=count,
        instructions=mir,
        words=words,
        accepted=accepted,
        blocked=r["body_count"] - accepted,
    )
    if r["error"]:
        raw.require(not any(binary[23664:]), "artifact on source failure")
        return r
    obj = binary[ELF : ELF + size]
    raw.require(
        size and obj.startswith(b"\x7fELF") and not any(binary[ELF + size :]),
        "invalid ELF framing",
    )
    r["object"] = raw.sha(obj)
    (folder / "native.o").write_bytes(obj)
    totals = [0] * 4
    first = None
    for i, b in enumerate(r["owners"], 1):
        row = dict(zip(HEADER, R.unpack_from(binary, SUMMARY + i * R.size)))
        ok = not row["reason"]
        raw.require([row[k] for k in ("first", "offset", "word")] == totals[:3], row)
        totals = [v + row[k] for v, k in zip(totals, ("count", "nir", "words"))] + [
            totals[3] + ok
        ]
        raw.require(
            row["symbol"] == (totals[3] if ok else 0)
            and bool(row["words"]) == bool(row["nir"]) == ok,
            row,
        )
        row["status"] = ERROR[row["reason"]]
        base = sum(map(len, data[: raw.FILES.index(b["file"])]))
        if not ok and first is None:
            first = [b["path"], b["file"], row["at"] - base, row["status"]]
        entries = [None]
        for j in range(row["count"]):
            node = dict(
                zip(
                    NODE,
                    N.unpack_from(binary, EXPRESSIONS + (row["first"] + j) * N.size),
                )
            )
            for key in ("lo", "hi", "token"):
                node[key] -= base
            raw.require(
                b["start"] <= node["lo"] <= node["token"] < node["hi"] <= b["end"]
                and 0 < node["op"] < len(OP)
                and (not ok or node["type"] > 0),
                (b["path"], node),
            )
            node["kind"] = OP[node["op"]]
            entries.append(node)
        seen = set()

        def visit(j):
            raw.require(0 < j < len(entries) and j not in seen, (i, j))
            seen.add(j)
            x = entries[j]
            x["children"] = []
            k = x["child"]
            while k:
                visit(k)
                x["children"].append(k)
                k = entries[k]["next"]

        if row["root"]:
            visit(row["root"])
        raw.require(len(seen) == row["count"], (b["path"], len(seen), row["count"]))
        row["graph"] = entries
        row["ir"] = [
            struct.unpack_from("<6I", binary, MIR + 24 * k)
            for k in range(row["offset"], row["offset"] + row["nir"])
        ]
        b.update(row)
    raw.require(totals == [count, mir, words, accepted], totals)
    r.update(
        first_failure=first,
        parsed=sum(bool(b["root"]) for b in r["owners"]),
        status=dict(Counter(b["status"] for b in r["owners"])),
    )
    return r


# Keep the owner and body id together because closures live in the enclosing
# owner's table. Normalize the pattern-only and statement wrappers separately.
def stock_graph(raw, tree, owner, folder, files):
    key = owner["owner"]
    section = tree[key]
    start = section.index(f"\n        {owner['body_id']}: Body {{\n")
    section = section[start : section.index("\n        },", start)]
    section = section[section.index("            value: Expr {") :]
    nodes = []
    stack = []
    for line in section.splitlines():
        content = line.lstrip()
        n = len(line) - len(content)
        if re.search(r"(?:^|: )Expr \{$", content):
            v = dict(indent=n, children=[])
            if stack:
                stack[-1]["children"].append(v)
            stack.append(v)
            nodes.append(v)
        elif stack and n == stack[-1]["indent"] + 4:
            if content.startswith("kind: "):
                stack[-1]["kind"] = re.match(r"kind: (\w+)", content)[1]
            if content.startswith("span: "):
                file, lo, hi, _, _ = raw.oracle.location(
                    content[6:].rstrip(","), folder / "src", files
                )
                raw.require(file == owner["file"], (file, owner))
                stack[-1].update(lo=lo, hi=hi)
        elif stack and n == stack[-1]["indent"] and content.startswith("}"):
            stack.pop()
    raw.require(nodes and not stack, (owner["path"], len(stack)))
    return nodes[0]


def observed(b):
    nodes = b["graph"]
    patterns = []

    def visit(i):
        x = nodes[i]
        kids = x["children"]
        if x["kind"] == "Match":
            for arm in kids[1:]:
                for n in nodes[arm]["children"][:-1]:
                    patterns.append((nodes[n]["lo"], nodes[n]["hi"]))
            kids = [kids[0]] + [nodes[n]["children"][-1] for n in kids[1:]]
        elif x["kind"] == "Struct":
            # rustc HIR stores field expressions directly under the literal.
            kids = [nodes[n]["children"][0] for n in kids]
        elif x["kind"] == "Cast":
            kids = kids[:1]
        elif x["kind"] == "Let":
            return visit(kids[-1])
        return (x["kind"], x["lo"], x["hi"], [visit(k) for k in kids])

    return visit(b["root"]), patterns


def compare(raw, folder, r, stock, thir):
    hir = (folder / "oracle-hir.out").read_text()
    sections = {
        int(s.split(":")[1].split()[0]): s
        for s in re.split(r"(?=^DefId\()", hir, flags=re.M)
        if s.startswith("DefId(")
    }
    source = {b["path"]: b for b in stock}
    files = {}

    def compact(node):
        return (
            node["kind"],
            node["lo"],
            node["hi"],
            [compact(x) for x in node["children"]],
        )

    raw.require(bool(thir), "empty stock THIR")
    verified = {}
    for b in r["owners"]:
        if b["reason"]:
            continue
        key = b["path"]
        stock_root = stock_graph(raw, sections, source[key], folder, files)
        found, actual = observed(b)
        raw.require(found == compact(stock_root), (key, found, compact(stock_root)))
        # rustc groups alternatives in an enclosing Or pattern. Compare
        # the individual alternatives in lexical order, including duplicates.
        spans = []

        def flatten(x):
            spans.append(x[:3])
            for kid in x[3]:
                flatten(kid)

        flatten(found)
        verified[key] = dict(
            expressions=len(spans),
            patterns=len(actual),
            signature=[b["input"], b["result"]],
        )
        if actual:
            text = sections[source[key]["owner"]]
            pats = []
            for m in re.finditer(r"^( +)(?:pat: )?Pat \{\n", text, re.M):
                end = text.index("\n" + m[1] + "},", m.end())
                inner = text[m.end() : end]
                if not re.search(
                    r"^" + m[1] + r"    kind: (?:Expr|Wild|Path)\b", inner, re.M
                ):
                    continue
                span = re.search(r"^" + m[1] + r"    span: (.*),$", inner, re.M)[1]
                pats.append(raw.oracle.location(span, folder / "src", files)[1:3])
            raw.require(pats == actual, (key, pats, actual))
        if b.get("constructor"):
            # The aggregate verifier checks its full multi-argument signature.
            continue
        part = thir[source[key]["def_id"]]
        # A Copy receiver is represented by its discriminant after the
        # synthetic dereference. The private ABI never claims Rust layout.
        names = {2: "bool", 3: "char", 4: "u8", 5: "u32"}

        def typename(v):
            if v >= 64:
                return "Base" if b["file"] == "lib.rs" else "unescape::Mode"
            return names[v]

        result = typename(b["result"])
        if b["kind"] == "Const":
            expected_sig = result
        else:
            arg = typename(b["input"])
            prefix = ""
            if b["derive"] == "Clone":
                raw.require(b["input"] == b["result"] and b["input"] >= 64, key)
                arg = "&'{erased} " + arg
            if b["kind"] == "Closure":
                prefix = 'extern "RustCall" '
                parent = thir[source[key]["owner"]]
                pattern = (
                    r"kind: Call \{\s+ty: FnDef\(\s+DefId\([^\n]*::Iterator::position\),\s+Binder \{\s+value: \[\s+std::str::Bytes<'\{erased\}>,\s+Closure\(\s+DefId\(0:"
                    + str(source[key]["def_id"])
                    + r" ~"
                )
                raw.require(arg == "u8" and re.search(pattern, parent), key)
                verified[key]["closure_item"] = "Bytes::Item=u8"
            expected_sig = f"{prefix}fn({arg}) -> {result}"
        signature = re.search(r"body_type: (?:Fn|Const)\(\s+([^\n]+),", part)[1]
        raw.require(expected_sig == signature, (key, expected_sig, signature))
        verified[key]["stock_signature"] = signature
        expected = []
        for n in b["graph"][1:]:
            if n["kind"] == "Call" and n["value"]:
                expected.append(
                    (
                        "is_xid_start" if n["value"] == 1 else "is_xid_continue",
                        n["value"],
                        b["graph"][n["child"]]["binding"],
                    )
                )
        imports = re.findall(
            r"kind: Call \{\s+ty: FnDef\(\s+DefId\(\d+:\d+ ~ unicode_xid\[\w+\]::UnicodeXID::(\w+)\),\s+Binder \{\s+value: \[\s+(\w+),\s+\]",
            part,
        )
        raw.require(
            [(name, "char") for name, _, ty in expected if ty == 3] == imports
            and len(expected) == len(imports),
            (key, expected, imports),
        )
        verified[key]["substitutions"] = imports
    return verified
