"""TASK-085. Determine whether looking up display paths dominates QIN4 preparation."""
from pathlib import Path
import os
import random
from statistics import median
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "resolved-declarations"))
import run as base
from image import Image
from run import invoke, require, write


def verify(old, new, typed):
    for key in ("owners", "nodes", "args", "operands", "bodies", "edges", "traits", "decls", "imports", "crates"):
        require(getattr(old, key) == getattr(new, key), f"{key} changed")
    # String pool offsets may differ from the first canonical spelling onwards.
    require([(*f[:2], old.text(f[2]), old.text(f[3])) for f in old.files] ==
            [(*f[:2], new.text(f[2]), new.text(f[3])) for f in new.files], "source identity")
    changes = []
    for a, b in zip(old.candidates, new.candidates, strict=True):
        require(a[:4] == b[:4] and a[8] == b[8] and old.text(a[4]) == new.text(b[4]),
                f"method identity {a[:4]}")
        for i in (5, 6, 7):
            if old.text(a[i]) != new.text(b[i]):
                changes.append((a[:2], i, old.text(a[i]), new.text(b[i])))
    # DefIds and names are invariant. The QIN3 control prints visible names.
    calls = base.compare(old, typed)["calls"]
    return dict(calls=calls, candidates=len(new.candidates), text_changes=changes)


def experiment(root, fork):
    print(root, flush=True)
    os.sched_setaffinity(0, {6})
    xid = base.query.unicode_source("unicode-xid", "0.2.6")
    dep = base.dependency(root, "fork", fork, xid)
    lexer = base.query.unicode_source("rustc_lexer", "0.1.0")
    args = [fork, "--crate-name=rustc_lexer", "--crate-type=lib", "--edition=2018", "--cap-lints=allow",
            "-O", lexer, "--extern", f"unicode_xid={dep}", "--emit=metadata", "-o", root / "forbidden"]
    modes = ["visible", "canonical"]

    def capture(d, mode, trace=False):
        d.mkdir()
        path = d / "input.qin"
        env = dict(RUSTC_GPU_QUERY_INPUT=path, RUSTC_GPU_QUERY_IMPORT="unicode_xid")
        env["RUSTC_GPU_QUERY_TYPED" if mode == "typed" else "RUSTC_GPU_QUERY_DECLS"] = "1"
        if mode == "canonical":
            env["RUSTC_GPU_QUERY_CANONICAL"] = "1"
        flags = [f"-Zself-profile={d}", "-Zself-profile-events=query-provider,query-keys"] if trace else []
        msg, us = invoke(d, "fork", [*args, *flags], **env)
        require(not (root / "forbidden").exists(), "unexpected metadata")
        return dict(prepare_us=int(msg.split("prepare_us=")[1].split()[0]), wall_us=us,
                    sha256=base.sha(path), bytes=path.stat().st_size)

    capture(root / "typed", "typed")
    diagnostic = {}
    for mode in modes:
        d = root / mode
        diagnostic[mode] = capture(d, mode, True)
        diagnostic[mode]["providers"] = base.check_providers(d)
    checked = verify(*(Image(root / m / "input.qin") for m in [*modes, "typed"]))
    rng, pairs = random.Random(810), []
    for i in range(6):
        row = {}
        for mode in rng.sample(modes, 2):
            d = root / f"{i}-{mode}"
            row[mode] = capture(d, mode)
            require(row[mode]["sha256"] == diagnostic[mode]["sha256"], "timed projection changed")
            (d / "input.qin").unlink()
        pairs.append(row)
    medians = {mode: {key: median(r[mode][key] for r in pairs[1:])
                      for key in ("wall_us", "prepare_us")} for mode in modes}
    gain = median(1 - r["canonical"]["prepare_us"] / r["visible"]["prepare_us"] for r in pairs[1:])
    counts = {m: diagnostic[m]["providers"]["queries"].get("visible_parent_map", 0) for m in modes}
    write(root / "results.json", dict(core=6, diagnostic=diagnostic, medians=medians, pairs=pairs,
                                      preparation_reduction=gain, visible_parent_map=counts, **checked))
    print(medians, gain, counts, len(checked["text_changes"]))


if __name__ == "__main__":
    info = base.control.preflight()
    info["candidate"] = base.control.verified_candidate(base.FORK, info["fork"])
    root = Path(tempfile.mkdtemp(prefix="paths-", dir=base.control.ROOT / "runs"))
    write(root / "identity.json", info)
    experiment(root, base.FORK)
