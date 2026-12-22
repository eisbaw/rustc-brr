"""Reconcile per-context provider invocations and cache hits with the emitted bodies."""

from collections import Counter
import json
import re


def check(ok, err):
    if not ok:
        raise ValueError(err)


def read(folder, fused):
    rec = json.loads((folder / "rustc_lexer.json").read_text())
    starts = rec["native"]["starts"]
    tags = ["session"] if fused else ["project", "encode"]
    check([s["tag"] for s in starts] == tags, starts)
    check(len(set(s["pid"] for s in starts)) == len(tags), starts)
    calls, hits = Counter(), Counter()
    contexts = []
    for call in starts:
        tag = call["tag"]
        path = folder / ("project.err" if tag == "project" else "encode.err")
        log = path.read_text()
        expected = ["enter"]
        if tag != "encode":
            expected.append("project")
        if fused:
            expected.append("native")
        if tag != "project":
            expected.extend(["install", "metadata"])
        expected.append("finish")
        events = re.findall(r"^GPU SESSION event=(\w+) pid=(\d+) ns=(\d+)$", log, re.M)
        check(
            [ev for ev, _, _ in events] == expected
            and {int(pid) for _, pid, _ in events} == {call["pid"]},
            (path, events),
        )
        times = [int(t) for _, _, t in events]
        check(times == sorted(times) and times[-1] <= call["elapsed_ns"], events)
        seen = set()
        current = Counter()
        exported = set()
        for line in log.splitlines():
            if not line.startswith("GPU QUERY "):
                continue
            fields = dict(f.split("=") for f in line.split()[2:])
            phase, name, key = fields["phase"], fields["name"], int(fields["key"], 16)
            p, h = int(fields["providers"]), int(fields["hits"])
            item = (phase, name, key)
            check(
                phase in expected[:-1]
                and item not in seen
                and p >= 0
                and h >= 0
                and p + h,
                line,
            )
            seen.add(item)
            current[name, key] += p
            calls[name, key] += p
            hits[name] += h
            if key < 2**32 and phase in ("enter", "project", "native"):
                check(
                    name
                    in (
                        "hir_owner",
                        "hir_module_items",
                        "hir_crate_items",
                        "lower_to_hir",
                        "index_ast",
                        "resolutions",
                        "resolver_for_lowering_raw",
                    ),
                    line,
                )
            if name == "optimized_mir" and key < 2**32:
                check(phase == "metadata", line)
                if p:
                    exported.add(key)
            check(
                name not in ("typeck_root", "mir_built", "mir_borrowck", "thir_body"),
                line,
            )
        check(max(current.values()) == 1, (path, current.most_common(3)))
        if tag != "project":
            owners = list(
                map(
                    int, re.findall(r"^GPU LRM1 owner=(\d+) .* validated=1 ", log, re.M)
                )
            )
            check(
                len(owners) == len(exported) == 35 and set(owners) == exported,
                (path, owners, exported),
            )
        contexts.append(
            dict(
                pid=call["pid"],
                events_ns=dict(zip(expected, times)),
                exported=sorted(exported),
            )
        )
    return calls, dict(
        contexts=contexts, providers=calls.total(), hits=hits.total(), hits_by_name=hits
    )


def compare(old, new):
    a, before = read(old, False)
    b, after = read(new, True)
    check(+b == Counter({k: 1 for k, v in a.items() if v}), "provider key drift")
    saved = Counter()
    for (name, _), n in (a - b).items():
        saved[name] += n
    check(
        saved["resolver_for_lowering_raw"] == 1
        and saved["lower_to_hir"] > 0
        and saved["hir_owner"] > 0,
        saved,
    )
    return dict(control=before, session=after, eliminated=saved)
