"""Verify GPU-selected metadata changes before exercising an unseen generic client."""

import json
from pathlib import Path
import re
import runpy
import secrets
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "lexer-specialization"))
test = runpy.run_path(str(HERE.parent / "lexer-specialization/run.py"))
from inputs import STOCK, invoke, require, sha, write  # noqa: E402


def reaches_return(body, operation):
    # Independently follow the serialized block edges and copy locals. No
    # compiler query results or expected owner numbers enter this check.
    local = operation.dst
    pc = operation.normal
    seen = set()
    while pc and pc not in seen:
        seen.add(pc)
        ins = body.code[pc]
        if len(ins.args) != 1 or ins.args[0].local != local or ins.args[0].projection:
            return False
        if ins.op == 16:
            return True
        if ins.op != 1:
            return False
        local, pc = ins.dst, ins.normal
    return False


def expected(image, edits):
    # The existing verifier already reconstructs every specialized opcode
    # from the unspecialized control. Only the return usage nibble can change.
    for index, owner in enumerate(image.rows):
        body = image.bodies.get(owner)
        attrs = image.attributes.get(owner)
        if not body or not attrs or attrs[0] != 12:
            continue
        calls = [x for x in body.code.values() if x.op == 22]
        if (
            calls
            and all(image.offsets[id(x)] in edits for x in calls)
            and any(reaches_return(body, x) for x in calls)
        ):
            at = image.attribute_offset + 4 + 8 * index + 4
            require(image.raw[at] & 15 == 12, owner)
            edits[at] = image.raw[at] & ~8


def unseen(root, report, case):
    # Freeze all products before choosing the caller's source and type.
    dest = root / "comparison" / case
    outputs = {"stock": root / case / "librustc_lexer.rlib"}
    for policy in test["POLICIES"]:
        base = dest / policy / "gpu"
        for kind, suffix in (("metadata", "rmeta"), ("link", "rlib")):
            key = policy + "-" + kind
            outputs[key] = base / kind / ("librustc_lexer." + suffix)
            expected_hash = report[case][policy]["gpu"][kind][
                "metadata" if kind == "metadata" else "archive"
            ]
            require(sha(outputs[key].read_bytes()) == expected_hash, key)

    def hashes():
        return {key: sha(p.read_bytes()) for key, p in outputs.items()}

    frozen = hashes()
    folder = dest / "unseen"
    folder.mkdir()
    write(folder / "frozen.json", frozen)
    salt = secrets.randbits(32)
    variants = ["Octal", "Decimal", "Binary", "Hexadecimal"]
    values = variants + [
        secrets.choice(variants) for _ in range(1 + secrets.randbelow(16))
    ]
    source = folder / "probe.rs"
    source.write_text(
        """use rustc_lexer::Base::*;
#[inline(never)]
fn score<T: Ord, const N: usize>(v: [T; N], mut z: u64) -> u64 {
    for x in &v {
        for y in &v {
            z = z.wrapping_mul(31).wrapping_add(x.cmp(y) as i8 as u64);
        }
    }
    z
}
fn main() {
    let v = std::hint::black_box([VALUES]);
    let n = rustc_lexer::tokenize("a\\u{2029}b")
        .filter(|t| t.kind == rustc_lexer::TokenKind::Whitespace)
        .map(|t| t.len).sum::<usize>();
    println!("{} {}", score(v, SALT), n);
}
""".replace("SALT", str(salt)).replace("VALUES", ", ".join(values))
    )
    results = {}
    for key, lib in outputs.items():
        cmd = [
            STOCK,
            *test["lib"]["module"]["PROFILE"],
            source,
            "--extern",
            f"rustc_lexer={lib}",
            "-L",
            f"dependency={root}",
        ]
        if lib.suffix == ".rmeta":
            invoke(
                folder, key, [*cmd, "--emit=metadata", "-o", folder / (key + ".rmeta")]
            )
            require((folder / (key + ".rmeta")).is_file(), key)
        else:
            invoke(folder, key, [*cmd, "-Zprint-mono-items=yes", "-o", folder / key])
            items = (folder / (key + ".out")).read_text()
            require(
                re.search(
                    r"^MONO_ITEM fn (?:probe::)?score::<(?:rustc_lexer::)?Base, "
                    + str(len(values))
                    + r"(?:_usize)?> ",
                    items,
                    re.M,
                ),
                key,
            )
            invoke(folder, key + "-run", [folder / key])
            results[key] = (folder / (key + "-run.out")).read_text()
            require(results[key].strip() and results[key] == results["stock"], results)
    require(
        results["stock"].split()[-1] == ("3" if case == "original" else "0"), results
    )
    require(frozen == hashes(), "library drift")
    return dict(
        frozen=frozen,
        source=sha(source.read_bytes()),
        array_len=len(values),
        results=results,
    )


def main(candidate=HERE):
    root = test["main"](candidate, expected)
    report = json.loads((root / "results.json").read_text())
    rows = {}
    for case in test["CASES"]:
        rows[case] = dict(unseen=unseen(root, report, case))
        for policy in test["POLICIES"]:
            checks = report[case][policy]
            dev = checks["gpu"]
            require(
                dev["device"] == dev["imported"] == checks["cpu"]["device"],
                "import mismatch",
            )

            def mismatches(row):
                delta = row["link"]["payload_delta"]
                require(not delta["missing"] and not delta["unexpected"], delta)
                return {d["owner"]: d for d in delta["different"]}

            before, after = mismatches(checks["direct"]), mismatches(dev)
            require(len(before) == 14, "stock comparison changed")
            rows[case][policy] = dict(
                repaired=sorted(before.keys() - after.keys()),
                remaining=after,
                introduced=sorted(after.keys() - before.keys()),
                surplus=dev["surplus"],
            )
            print(
                case, policy, rows[case][policy]["repaired"], len(after), dev["surplus"]
            )
    write(root / "publication.json", rows)
    print(root / "publication.json")
    return root


if __name__ == "__main__":
    main()
