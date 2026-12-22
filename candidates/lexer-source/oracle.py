"""Independent stock rustc comparator for the lexer. Never feed this data to a worker."""

import os
import re
import subprocess
from pathlib import Path


DEF = r"DefId\(0:(\d+) ~ (rustc_lexer\[\w+\])::([^\n]+?)\)"
BODY_REF = re.compile(
    r"BodyId \{\n +hir_id: HirId\(DefId\(0:(\d+) ~ [^\n]+\)\.(\d+)\),"
)
CLOSURE = re.compile(
    r"^( +)kind: Closure\(\n(.*?)^\1\),\n\1span: ([^\n]+),$", re.M | re.S
)


def single(pattern, section):
    matches = re.findall(pattern, section, re.M)
    if len(matches) != 1:
        raise ValueError(
            f"Expected one {pattern!r} in {section[:150]!r}, found {len(matches)}"
        )
    return matches[0]


def location(span, source_dir, files):
    """Translate rustc's one-based character columns to half-open UTF-8 byte ranges."""
    path, line, col, last, limit, ctxt = single(
        r"^(.+):(\d+):(\d+): (\d+):(\d+) \(#(\d+)\)$", span
    )
    path = Path(path).resolve()
    if path.parent != source_dir:
        raise ValueError(f"Unexpected lexer source {path} in {span}")
    if path not in files:
        raw = path.read_bytes()
        lines = raw.decode("utf-8-sig").split("\n")
        offsets = [3 if raw.startswith(b"\xef\xbb\xbf") else 0]
        for text in lines[:-1]:
            offsets.append(offsets[-1] + len(text.encode()) + 1)
        files[path] = raw, lines, offsets
    raw, lines, offsets = files[path]

    def offset(row, column):
        i, j = int(row) - 1, int(column) - 1
        if not (0 <= i < len(lines) and 0 <= j <= len(lines[i])):
            raise ValueError(f"Invalid coordinate in {span}")
        return offsets[i] + len(lines[i][:j].encode())

    start, end = offset(line, col), offset(last, limit)
    if start >= end or end > len(raw):
        raise ValueError(f"Invalid body range in {span}")
    return path.name, start, end, int(ctxt), raw[start:end]


def parse(tree: str, source: Path) -> list[dict]:
    """Join each HIR BodyId to its owner or closure, checking exact coverage."""
    files, rows = {}, []
    directory = source.resolve().parent
    for section in re.split(r"(?=^DefId\()", tree, flags=re.M):
        declaration, _, bodies = section.partition("\n    bodies: {")
        keys = re.findall(r"^        (\d+): Body \{$", bodies, re.M)
        if not keys:
            continue
        owner = single("^" + DEF + r" => OwnerNodes \{$", declaration)
        node = single(r"^        node: (Item|ImplItem)\(", declaration)
        kind = single(r"^                kind: (Fn|Const)\b", declaration)
        if node == "ImplItem":
            kind = "AssocFn"
        span = single(r"^                span: (.+),$", declaration)
        definitions = [(owner, kind, span, declaration)]
        for match in CLOSURE.finditer(bodies):
            inner = match[2]
            closure = single("def_id: " + DEF + ",", inner)
            definitions.append((closure, "Closure", match[3], inner))
        for (index, crate, path), kind, span, block in definitions:
            refs = BODY_REF.findall(block)
            if len(refs) != 1 or refs[0][0] != owner[0] or refs[0][1] not in keys:
                raise ValueError(f"Unmatched body for {path}: {refs} vs {keys}")
            key = refs[0][1]
            keys.remove(key)
            file, start, end, context, text = location(span, directory, files)
            # Built-in derives anchor their methods on the derive trait token.
            derive = text.decode() if context and kind == "AssocFn" else None
            rows.append(
                dict(
                    kind=kind,
                    file=file,
                    start=start,
                    end=end,
                    path=path,
                    name=path.rsplit("::", 1)[-1],
                    def_id=int(index),
                    full_path=f"{crate}::{path}",
                    owner=int(owner[0]),
                    body_id=int(key),
                    generated=bool(context),
                    derive=derive,
                )
            )
        if keys:
            raise ValueError(f"Unaccounted HIR bodies in {owner}: {keys}")
    if (
        not rows
        or len(rows) != tree.count("BodyId {")
        or len({row["def_id"] for row in rows}) != len(rows)
        or len({row["path"] for row in rows}) != len(rows)
    ):
        raise ValueError(f"Missing or duplicate stock HIR bodies ({len(rows)} rows)")
    return sorted(rows, key=lambda row: row["def_id"])


def inventory(rustc: Path, source: Path, xid_rlib: Path, folder: Path) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    command = [
        rustc,
        "--crate-name=rustc_lexer",
        "--crate-type=rlib",
        "--edition=2018",
        "-O",
        "--cap-lints=allow",
        source.resolve(),
        "--extern",
        f"unicode_xid={xid_rlib.resolve()}",
        "-Zunpretty=hir-tree",
    ]
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("GPU_", "RUSTC_GPU_"))
    }
    out, err = folder / "oracle-hir.out", folder / "oracle-hir.err"
    with out.open("wb") as stdout, err.open("wb") as stderr:
        result = subprocess.run(
            command, env=dict(env, RUSTC_BOOTSTRAP="1"), stdout=stdout, stderr=stderr
        )
    if result.returncode:
        raise RuntimeError(
            f"Stock rustc HIR failed ({result.returncode}), see {err}\n"
            + err.read_text(errors="replace")[-1200:]
        )
    return parse(out.read_text(), source)
