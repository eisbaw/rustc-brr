#!/usr/bin/env python3
"""Replay archived lexer evidence offline. No compiler invocation or estimates."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
driver = runpy.run_path(str(HERE.parent/"lexer-resolved/run.py"))
Image = driver["Image"]
stock, verify = driver["lower"].stock, driver["lower"].verify
from stock import check
import native
import instances


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def same_input(left, right, *, typed):
    a, b = Image(left), Image(right)
    fields = "magic nodes bodies edges operands traits args owners decls".split()
    if typed:
        fields += "types parameters sites adjustments bindings patterns captures projections fields".split()
    for field in fields:
        check(getattr(a, field) == getattr(b, field), ("input", left, right, field))
    # Human-readable type/path spellings differ between renderer versions.
    # Compare numeric types, candidates and selected method identities.
    check([x[:5]+x[8:] for x in a.candidates] == [x[:5]+x[8:] for x in b.candidates], "candidate IDs")
    check([x[4:6] for x in a.typed] == [x[4:6] for x in b.typed], "typed targets")
    check([(x,y,Path(a.text(z)).name,a.text(h)) for x,y,z,h in a.files]
          == [(x,y,Path(b.text(z)).name,b.text(h)) for x,y,z,h in b.files], "source fingerprints")
    for node in a.nodes:
        for index in (6, 7, 8):
            check(a.text(node[index]) == b.text(node[index]), ("node spelling", node))


def mir(m, r, result, q, lir, refs):
    # Recompute comparisons from the dumps, including every call successor,
    # entry frontier and both outcomes of unambiguously aligned bool switches.
    comparison = verify.compare(lir, q, refs, stock.variants(m))
    totals = comparison["summary"]
    check(totals["issues"] == 0 and totals["lowered"] == len(refs), totals)
    check(lir.payload == verify.Module(r/"typed.lir").payload, "resolved typed control differs")
    comparison = json.loads(json.dumps(comparison))
    for folder in (m, r):
        original = read(folder/"lowering.json")
        for field in ("summary", "owners"):
            check(comparison[field] == original[field], ("archived comparison", folder, field))
    phases, owners = {}, {}
    for phase in verify.PHASES:
        check(totals[phase+"_differences"] == 0, (phase, totals))
        counts, checked = Counter(), Counter()
        for owner, ref in refs.items():
            entry = owners.setdefault(owner, dict(path=ref["path"]))
            if phase not in ref:
                check(ref["path"] == "cursor::EOF_CHAR", ref["path"])
                continue
            data = ref[phase]
            row = comparison["owners"][str(owner)][phase]
            conditions = Counter(ref["spans"].get(x.a) for x in lir.ops
                                 if x.body == owner and x.op == verify.BRANCH)
            switch_spans = Counter(x["span"] for x in data["switches"])
            paired = [x["bb"] for x in data["switches"]
                      if conditions[x["span"]] == switch_spans[x["span"]] == 1
                      and set(x["cases"]) == {"0", "otherwise"}]
            check(len(paired) == row["checked"].get("true", 0), ("ambiguous switch", owner))
            counts.update(data["counts"])
            checked.update(row["checked"])
            entry[phase] = dict(counts=data["counts"], checked=row["checked"],
                                unpaired_switches=[x["bb"] for x in data["switches"] if x["bb"] not in paired],
                                calls=[dict(site=call["sites"][0], target=ref["calls"][call["sites"][0]]["target"],
                                            successors=call["successors"], cleanup=call["cleanup"])
                                       for call in data["calls"].values()])
        for control in result:
            check(dict(counts) == control["inventory"]["phases"][phase], (phase, counts))
        check(counts["call"] == checked["call"] and not counts["drop"], (counts, checked))
        phases[phase] = dict(counts=counts, frontiers=checked,
                             switches_without_individual_outcomes=counts["switch"]-checked["true"])
    check(sum("promotion" in ref for ref in refs.values()) == 1, "promotion count")
    return dict(lir=totals, phases=phases, owners=owners,
                promotion=next(ref["promotion"]["counts"] for ref in refs.values() if "promotion" in ref))


def closures(folder, q, lir, refs):
    rows = {}
    for op in lir.ops:
        if op.op == 17:
            check(op.target not in rows, ("closure", op.target))
            rows[op.target] = dict(parent=op.body, site=op.site, path=refs[op.target]["path"],
                                   captures=[], reads=[])
    for key, slot, base, mode, root, place, stored, _, length, mut, path, cause in q.captures:
        check(length == 0, "projected capture")
        rows[key]["captures"].append(dict(slot=slot, binding=base, name=q.text(q.nodes[base][8]),
                                           mode={1:"shared", 2:"mutable", 4:"move"}[mode],
                                           root=root, place=place, stored=stored, mutable=mut, cause=cause))
    for op in lir.ops:
        if op.op == 18:
            rows[op.body]["reads"].append(dict(site=op.site, binding=op.a, slot=op.b))
    # Stock debug places spell out precisely which field of the closure
    # contains each binding. Borrowed slots include an extra dereference.
    for row in rows.values():
        expected = []
        for capture in row["captures"]:
            raw = q.text(q.typed[capture["binding"]][0])
            base = raw.replace("&'{erased} ", "&").replace("'{erased}", "'_").replace("/#0", "")
            mode = capture["mode"]
            ty = {"move":"", "shared":"&", "mutable":"&mut "}[mode] + base
            capture["storage"] = ty
            expected.append((capture["name"], mode != "move", capture["slot"], ty))
        for phase in verify.PHASES:
            path = folder/"dump"/("rustc_lexer."+row["path"].replace("::","-")+"."+phase+".after.mir")
            observed = []
            for name, place in re.findall(r"^ +debug (\w+) => ([^;]+);", path.read_text(), re.M):
                if "_1" not in place:
                    continue
                slot, ty = re.search(r"_1\)?\.(\d+): ([^)]+)", place).groups()
                observed.append((name, place.startswith("(*("), int(slot), ty))
            check(observed == expected, ("closure storage", path, observed, expected))
    return rows


def replay(args):
    m, r = (p/"original/lexer" for p in (args.module, args.resolved))
    archives = [read(p/"results.json")["original"] for p in (args.module, args.resolved)]
    quality = read(args.quality/"results.json")
    q, lir = Image(m/"QIN5.qin"), verify.Module(m/"typed.lir")
    refs = stock.collect(m, q)
    check("-Cpanic=unwind" in read(m/"stock-mir.json")["cmd"], "requires unwind stock MIR")
    phases = mir(m, r, archives, q, lir, refs)
    facts = read(r/"facts-gpu.out")
    inference = driver["infer"].infer_check.compare(r, facts, refs)
    check(inference == archives[1]["compare-gpu"], "inference report")
    check(digest(m/"gpu.o") == digest(r/"gpu.o") == digest(r/"facts-gpu.o"), "ELF mismatch")
    names = {int(k):v[0] for k,v in archives[0]["instances"].items()}
    check(set(refs)-set(names) == {9, 231, 269} and set(names) <= set(refs), "private definitions")
    methods = instances.methods(m, refs, driver["derive"]["GENERATED"])
    expected, deferred = native.projected(refs, lir, q, methods)
    check(len(deferred) == 1 and deferred[0][:2] == (63, 65), deferred)
    hooks = [key for key, ref in refs.items() for call in ref["calls"].values()
             if call["path"].endswith("::FnMut::call_mut")]
    module = native.compare(m, names, expected, [], hooks, set())
    check({v[0]:v[2] for v in archives[0]["instances"].values()} == module["sizes"], "names")
    reports = {}
    for mode, control, filename in [("typed", m, "QIN5.qin"), ("resolved", r, "QIN4.qin")]:
        d = args.quality/mode/"lexer"
        same_input(control/filename, d/filename, typed=mode=="typed")
        wrappers, generic = instances.exports(read(d/"link/inventory.json"), refs)
        elf = native.compare(d, names, expected, generic, hooks, wrappers)
        clients = instances.compare(args.quality/"stock", d, quality[mode], refs, methods, generic)
        check(read(d/"gpu.out")["bodies"] == facts["bodies"] == read(m/"gpu.out")["bodies"], "body plan")
        reports[mode] = dict(native=elf, clients=clients, exports=wrappers, erased=generic,
                             sha256=digest(d/"gpu.o"))
    check(reports["typed"]["native"] == reports["resolved"]["native"], "native graphs differ")
    check(digest(args.quality/"typed/lexer/gpu.bin") == digest(args.quality/"resolved/lexer/gpu.bin"),
          "published text differs")
    check(reports["typed"]["clients"] == reports["resolved"]["clients"], "instance comparison differs")
    return dict(mir=phases, inferred=inference, closures=closures(m,q,lir,refs), private=names,
                dependencies=expected, deferred=deferred, module=module, quality=reports)


def summary(data):
    profile = data["quality"]["resolved"]
    clients = profile["clients"]
    phases = data["mir"]["phases"]
    return dict(
        checks="matched within projection",
        exact_mono_parity=all(not clients[k]["stock_only"] and not clients[k]["accelerated_only"]
                              for k in ("multi", "novel")),
        inferred=data["inferred"],
        stock_mir={p:dict(blocks=v["counts"]["blocks"], drops=v["counts"]["drop"],
                          frontiers=v["frontiers"], unpaired_switches=v["switches_without_individual_outcomes"])
                   for p,v in phases.items()},
        local_edges=Counter(x[2] for x in data["dependencies"]),
        rust_exports=len(profile["exports"]),
        statically_reachable_private=profile["native"]["private_reachable"],
        downstream_mono={k:dict(stock=v["stock_rows"], accelerated=v["accelerated_rows"],
                                common=v["shared_rows"], accelerated_lexer=len(v["accelerated_lexer"]),
                                stock_lexer=sum(row["multiplicity"] for row in v["stock_lexer"].values()))
                         for k,v in clients.items() if k != "mir_opt_0"},
        cargo_mir_opt_0_wrappers=sum(r["multiplicity"] for r in clients["mir_opt_0"].values()),
        limits=["Stock mono lists omit some enclosing substitutions and caller edges.",
                "The callback ABI shares code across generic instances.",
                "Static address edges and trap probes do not establish exhaustive dynamic reach.",
                "Normalized MIR frontiers exclude some switch outcomes and compiler temporary storage.",
                "The lexer has no drop terminators. Nontrivial drop glue remains untested."])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key, tag in dict(quality="twizhl9u", module="3fqri36w", resolved="p5dqrs5g").items():
        parser.add_argument("--"+key, type=Path, default=Path("runs")/f"lexer-{key}-{tag}")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    data = replay(args)
    data["summary"] = summary(data)
    if args.out:
        args.out.write_text(json.dumps(data, indent=2)+"\n")
    print(json.dumps(data["summary"], indent=2))


if __name__ == "__main__":
    main()
