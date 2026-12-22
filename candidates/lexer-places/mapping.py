"""Offline stock-to-native location comparison."""

from collections import Counter
import json
from pathlib import Path
import runpy
import sys
import origins, events, locations, places, verify
from dataclasses import replace

switches = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "lexer-loans/switches.py")
)
from inputs import write, require
from image import Image


def mutate(f, proof, values, negative):
    if "field" not in negative:
        for pc, e in f.es.items():
            if e.x.op != 13:
                continue
            bad = e.path[-1]._replace(index=e.path[-1].index ^ 1)
            f.es[pc] = replace(e, path=(*e.path[:-1], bad))
            try:
                places.paths(f)
            except RuntimeError as err:
                require("field mismatch" in str(err), err)
                negative["field"] = [f.name, pc, e.path[-1], bad]
            else:
                raise ValueError("accepted wrong field")
            finally:
                f.es[pc] = e
            break
    if "deref" not in negative:
        for k, l in f.ls.items():
            e = f.es[l.pc]
            if l.cause or [s.kind for s in e.path] != [2, 1]:
                continue
            f.es[l.pc] = replace(e, path=e.path[1:])
            try:
                places.validate(f, proof)
            except RuntimeError as err:
                require("ordered projection mismatch" in str(err), err)
                negative["deref"] = [f.name, l.pc, e.path]
            else:
                raise ValueError("accepted missing receiver dereference")
            finally:
                f.es[l.pc] = e
            break
    if "swapped" not in negative:
        by = origins.group({k: l.site for k, l in f.ls.items() if l.cause == 1})
        for site, keys in by.items():
            if len(keys) != 2:
                continue
            i, j = keys
            a, b = f.ls[i], f.ls[j]
            require(a.mode == b.mode and a.pc == b.pc and a.slot != b.slot, (a, b))
            f.ls[i], f.ls[j] = a._replace(base=b.base), b._replace(base=a.base)
            try:
                f.identities()
            except RuntimeError as err:
                require("closure@" in str(err), err)
                negative["swapped"] = [f.name, a, b]
            else:
                raise ValueError("accepted swapped capture loans")
            finally:
                f.ls[i], f.ls[j] = a, b
            break
    if "missing kill" not in negative:
        for pt, site in f.calls.items():
            pc = 3 * site + 2
            if not values[pc]:
                continue
            exit_pc = f.es[pc].x.unwind
            # Keep the call's loans live through cleanup by omitting the
            # edge kill. No source, inventory or successor is changed.
            require(not values[exit_pc], f.name)
            corrupted = dict(values)
            corrupted[exit_pc] = values[pc]
            _, _, trial = locations.analyze(f, proof, corrupted)
            require(trial["native_only"], "undetected missing kill")
            negative["missing kill"] = [
                f.name,
                pc,
                exit_pc,
                sorted(values[pc]),
                trial["native_only"],
            ]
            break
    if "lifetime" not in negative:
        for pc, e in f.es.items():
            if e.x.op != 4 or not values[pc] or pc in f.starts.values():
                continue
            corrupted = values.copy()
            corrupted[pc] = set()
            _, _, trial = locations.analyze(f, proof, corrupted)
            if trial["native_only"]:
                negative["lifetime"] = [
                    f.name,
                    pc,
                    sorted(values[pc]),
                    trial["native_only"],
                ]
                break


def check(root, *, output=None):
    report = {}
    for case in json.loads((root / "measurements.json").read_text()):
        d = root / case
        if not (d / "nll").is_dir():
            continue
        q = Image(d / "typed/input.qin")
        tables = {}
        for policy in ("typed", "resolved"):
            a, b = [events.table(d / policy / (m + ".o.lpl")) for m in ("cpu", "gpu")]
            events.compare(a, b)
            tables[policy] = b
        events.compare(tables["typed"], tables["resolved"], True)
        rows = report[case] = dict(owners={}, totals=Counter())
        bodies = tables["typed"]
        if case == "original":
            refs = origins.stock.thir(d, q)
            require(set(refs) == set(bodies), case)
            thir = (d / "stock-thir.out").read_text()
            tags = switches["constructors"](thir)
            variants = origins.stock.variants(d)
            negative = rows["rejected"] = {}
        else:
            (owner,) = [
                f[0] for f in q.bodies if q.text(q.nodes[f[3]][8]) == "unescape_char"
            ]
            refs = {owner: dict(path="unescape::unescape_char")}
        for owner, ref in refs.items():
            body = bodies[owner]
            if body[0].const:
                require(ref["path"] == "cursor::EOF_CHAR" and not body[2], body[0])
                chain = [e.x for e in body[1].values()]
                require(
                    [x.op for x in chain] == [4, 8, 4, 3]
                    and chain[1].extra == 2
                    and chain[1].a == 0
                    and "Char('\\0')" in thir.split("\nDefId(", 1)[0],
                    chain,
                )
                rows["constant"] = chain
                continue
            frame = origins.Frame(d, q, ref, body)
            proof, keys = frame.identities()
            values, misses = frame.checkpoints(proof)
            require(not misses, (frame.name, misses[:4]))
            totals = Counter(
                stock=len(frame.lines),
                native=len(frame.es),
                loans=len(keys),
                calls=len(frame.calls),
                repeated=len(keys) - len({v[:2] for v in keys.values()}),
            )
            result = rows["owners"][frame.name] = dict(
                totals=totals,
                identities=[
                    (i, frame.issued[i], frame.ls[k], keys[i], reason)
                    for k, (i, reason) in proof.items()
                ],
            )
            result["places"] = places.validate(frame, proof)
            counts, regions, trails = locations.analyze(frame, proof, values)
            result.update(regions=regions, trails=trails)
            totals.update(counts)
            totals.update({k: len(v) for k, v in trails.items()})
            if case == "original":
                code = {pc: e.x for pc, e in frame.es.items()}
                ref["nll"] = origins.stock.summarize(frame.blocks, ref)
                totals.update(verify.values(q, code, ref, variants, phases=["nll"]))
                totals.update(verify.reconcile_places(q, code, ref, "nll"))
                model = switches["Decisions"](
                    q, code, ref, variants, "nll", frame.blocks, tags
                )
                sw = result["switches"] = model.report(frame.b.entry)
                for item in sw["stock"].values():
                    require(item["swap"]["detected"] and not item["unpaired"], item)
                    totals.update(switches=1, outcomes=len(item["targets"]))
                for item in sw["native"].values():
                    require(
                        not item["unpaired"]
                        or item.get("proof", {}).get("guard_redirect_rejected"),
                        item,
                    )
                mutate(frame, proof, values, negative)
            rows["totals"].update(totals)
        if case == "original":
            require(
                set(negative)
                == {"field", "deref", "swapped", "lifetime", "missing kill"},
                negative,
            )
            expect = dict(
                stock=6054,
                checked_points=6054,
                paired=1477,
                native_rows=11399,
                excluded=17,
                split=4,
                bindings=306,
                native=11395,
                calls=417,
                loans=310,
                repeated=77,
                assignments=16,
                switches=220,
                outcomes=623,
            )
            require(
                all(rows["totals"][k] == v for k, v in expect.items()), rows["totals"]
            )
        print(case, rows["totals"], flush=True)
        write(output or root / "aligned.json", report)
        require(
            not any(
                rows["totals"][k]
                for k in (
                    "native_missing",
                    "stock_missing",
                    "native_only",
                    "stock_only",
                )
            ),
            case,
        )
    require(len(report) == 11, "incomplete edit matrix")


if __name__ == "__main__":
    check(Path(sys.argv[1]))
