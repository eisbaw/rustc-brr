"""Reproduce the two escaping representation assumptions and publication faults."""
import json
from pathlib import Path
import tempfile

from run import (BUILD, FORK, TOKEN, Image, build, configuration, control, finish, journey, require,
                 same_client, setup, sha, tokens, trace, write)

MUTATIONS = {
    "lifetime": ("cursor", "fn new(input: &'a str)", "fn new(input: &str)"),
    "outlives": ("cursor", "fn chars(&self) -> Chars<'a>", "fn chars(&self) -> Chars<'static>"),
    "receiver": ("cursor", "fn bump(&mut self)", "fn bump(&'a mut self)"),
    "cursor-order": ("cursor", "initial_len: usize,\n    chars: Chars<'a>,",
                     "chars: Chars<'a>,\n    initial_len: usize,"),
    "token-order": ("lib", "pub kind: TokenKind,\n    pub len: usize,",
                    "pub len: usize,\n    pub kind: TokenKind,"),
    "constructor": ("lib", "Token { kind, len }", "Token { len, kind }"),
    "kind-order": ("lib", "    Star,\n    Slash,", "    Slash,\n    Star,"),
    "duplicate": ("lib", "impl Token {", "mod sibling {pub struct Token;}\nimpl Token {"),
    "signature": ("lib", "fn first_token(input: &str)", "fn first_token(input: &str, _:u32)"),
    "call-capacity": ("lib", "Cursor::new(input).advance_token()",
                      "is_whitespace('x');\n" * 65 + "Cursor::new(input).advance_token()"),
    "pc-capacity": ("lib", "Cursor::new(input).advance_token()",
                    "let _ = 1u32;\n" * 400 + "Cursor::new(input).advance_token()"),
}

REJECTED_OWNER = {
    "lifetime": 12, "outlives": 17, "receiver": 18, "cursor-order": 5, "token-order": 54,
    "constructor": 60, "kind-order": 149, "duplicate": 60, "signature": 62,
}


def reject(root, config, case, location):
    row = build(root, config, "gpu", case, changed={"unicode_xid"}, error=location, fault=case)
    folder = root / "attempts" / case
    receipt = json.loads((folder / "receipt.json").read_text())
    require(not receipt["published"] and not (folder / "output.o").exists(), case)
    if row["requests"]:
        worker = json.loads((folder / "worker.out").read_text())
        require(worker["error"] and not worker["output_bytes"], worker)
        if case.endswith("-capacity"):
            q = Image(folder / "input.qin")
            owner, = [o for o in q.owners if q.text(q.nodes[o[2]][8]) == "first_token"]
            extent = owner[3] * 3 + 3 + len(q.adjustments)
            require(worker["error"] == 90 and worker["owner"] == owner[0] and
                    (extent >= 4096) == (case == "pc-capacity"), (worker, extent))
            row["packed_slots"] = extent
        else:
            require(worker["error"] == 95 and worker["owner"] == REJECTED_OWNER[case],
                    (case, worker))
        row["worker"] = worker
    return row


def main():
    info = control.preflight()
    info["candidate"] = control.verified_candidate(FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="audit-delivery-", dir=control.ROOT / "runs"))
    print(root, flush=True)
    lib = setup(root)
    config = configuration(root, lib)
    folder = root / "single"
    folder.mkdir()
    info.update(workers=tokens.native.lowering.compile_workers(folder, TOKEN / "worker.cu"),
                baseline=config, command=BUILD)
    write(root / "identity.json", info)
    report = {}
    seeds = report["original"] = {m: build(root, config, m, "original-" + m,
                                           probe=m == "gpu", measure=True)
                                  for m in ("stock", "cpu", "gpu")}
    for row in seeds.values():
        same_client(row, seeds["stock"])
    require(seeds["cpu"]["normalized"] == seeds["gpu"]["normalized"], "original")
    report["trace"] = trace(root, seeds["gpu"])
    # No-op checks precede any source changes. The journey leaves a
    # repaired public entry and the slash edit. Restore the original
    # sentinel for isolated declaration probes in new targets.
    cursor = lib.with_name("cursor.rs")
    baseline = cursor.read_bytes()
    journey(root, config, report, seeds)
    cursor.write_bytes(baseline)
    # The intentionally wrong dependency digest must prevent dispatch.
    bad = dict(config, dep=dict(config["dep"], hash="0" * 64))
    report["dependency"] = reject(root, bad, "dependency", "unexpected unicode-xid dependency")
    for case, (unit, before, after) in MUTATIONS.items():
        path = lib.with_name(unit + ".rs")
        original = path.read_bytes()
        try:
            tokens.replace(path, before, after)
            if case == "signature":
                tokens.replace(lib, "let token = first_token(input);", "let token = first_token(input,1);")
            if case in ("lifetime", "outlives", "receiver"):
                message = "E0621" if case == "lifetime" else "lifetime may not live long enough"
                build(root, config, "stock", case + "-stock", changed={"unicode_xid"}, error=message)
            row = report[case] = reject(root, config, case, "worker failed")
            row["source"] = sha(path.read_bytes())
        finally:
            path.write_bytes(original)
    finish(root, report)


if __name__ == "__main__":
    main()
