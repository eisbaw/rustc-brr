"""Offline stock THIR and MIR oracles. No worker reads these files."""
from collections import Counter, defaultdict
import re


def check(ok, detail):
    if not ok:
        raise ValueError(detail)


def thir(folder, image):
    """Match stock expression scopes by both HIR IDs. Use stock FnDef identities."""
    sites = {n[:2]: j for j, n in enumerate(image.nodes)}
    bodies = {}
    stack = []
    lines = (folder / "stock-thir.out").read_text().splitlines()
    for pos, raw in enumerate(lines):
        line = raw.lstrip()
        if raw.startswith("DefId"):
            m = re.fullmatch(r"DefId\(0:(\d+) ~ rustc_lexer\[\w+\]::(.*)\):", raw)
            owner = int(m[1])
            check(owner not in bodies, owner)
            bodies[owner] = dict(path=m[2], calls={}, spans={})
        if not line:
            continue
        indent = len(raw) - len(line)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        if line == "Scope {":
            m = re.search(r"hir_id: HirId\(DefId\(0:(\d+) ~ .*?\)\.(\d+)\)", lines[pos+2])
            site = sites[int(m[1]), int(m[2])]
            stack.append((indent, site))
            bodies[owner]["spans"][site] = span(lines[pos-2])
        elif line == "Call {":
            site = stack[-1][1]
            m = re.search(r"ty: FnDef\(DefId\((\d+):(\d+) ~ ([^)]*)\)", lines[pos+1])
            calls = bodies[owner]["calls"]
            check(m and site not in calls, (owner, site))
            # Repeated calls in derives share spans and names. Retain the actual
            # formatter string and source binding for a second, independent join.
            words = []
            for arg in image.children(site)[1:]:
                n = image.nodes[arg]
                if image.text(n[7]) == "Lit":
                    words.append(image.text(n[8]))
                elif n[10] == 2:
                    words.append(image.text(image.nodes[n[12]][8]))
            calls[site] = dict(target=(int(m[1]), int(m[2])), path=m[3], span=span(lines[pos-2]),
                               signature=lines[pos+1].strip().removeprefix("ty: "),
                               operands=words, diverges=lines[pos-4].strip() == "ty: !")
    check(set(bodies) == {b[0] for b in image.bodies}, "THIR body set")
    return bodies


def span(line):
    m = re.search(r" (?:at |span: )(.+?:\d+:\d+: \d+:\d+)", line)
    return m[1] if m else None


def read_mir(path):
    """Retain pre- and post-drop effects and explicit normal and cleanup CFGs separately."""
    blocks = {}
    raw = path.read_text()
    debug = {reg: name for name, reg in re.findall(r"^ +debug (\w+) => (_\d+);", raw, re.M)}
    for m in re.finditer(r"^    bb(\d+)( \(cleanup\))?: \{\n(.*?)^    }", raw, re.M | re.S):
        lines = [x.strip() for x in m[3].splitlines() if not x.strip().startswith("//")]
        code = [x.partition(" //")[0].strip() for x in lines]
        term = code[-1]
        normal, unwind, cases = [], None, {}
        if " = " in term and " -> " in term:
            kind = "call"
            normal = [int(x) for x in re.findall(r"return: bb(\d+)", term)]
            target = re.search(r"(?:unwind:|->) bb(\d+)", term)
            if target:
                unwind = int(target[1])
            else:
                # With panic=unwind the drop-elaborated module can
                # propagate directly, without a dedicated resume block.
                check(term.endswith(("unwind continue];", "-> unwind continue;")), (path, term))
        elif term.startswith("switchInt("):
            kind = "switch"
            cases = {k: int(v) for k, v in re.findall(r"(\w+): bb(\d+)", term)}
            check("otherwise" in cases, term)
            normal = list(cases.values())
        elif term.startswith(("goto ", "falseEdge ", "falseUnwind ")):
            # Imaginary edges constrain borrow checking, not execution.
            kind = term.split()[0]
            normal = [int(re.search(r"bb(\d+)", term)[1])]
        else:
            kind = term.rstrip(";")
            check(kind in ("resume", "return", "unreachable"), (path, term))
        effects = {k: sum(x.count(word) for x in code) for k, word in
                   [("move", "move "), ("copy", "copy "), ("borrow", " = &"),
                    ("discriminant", "discriminant("), ("drop", "drop(")]}
        words = []
        if kind == "call":
            for statement in code[:-1]:
                literal = re.search(r' = const ("[^"]+");', statement)
                source = re.search(r' = &\(\*(_\d+)\);', statement)
                if literal:
                    words.append(f"Str({literal[1]}, Cooked)")
                if source and source[1] in debug:
                    words.append(debug[source[1]])
        places = []
        for line, statement in zip(lines, code, strict=True):
            for use, local in re.findall(r"\b(move|copy) (?:\(\*)?(_\d+)\b", statement):
                if local in debug:
                    if statement.startswith("switchInt") or " = Le(" in statement:
                        role = "pattern"
                    elif "{closure@" in statement:
                        role = "capture"
                    elif f"copy (*{local})" in statement:
                        role = "deref"
                    elif statement.startswith(local + " = "):
                        role = "update"
                    else:
                        role = "pattern" if re.match(r"_\d+ = copy _\d+;", statement) else "direct"
                    places.append((span(line), debug[local], use, role))
        blocks[int(m[1])] = dict(kind=kind, cleanup=bool(m[2]), normal=normal, unwind=unwind, words=words,
                                 places=places,
                                 cases=cases, span=span(lines[-1]), effects=effects, code=code)
    check(0 in blocks, path)
    for block in blocks.values():
        for dest in block["normal"]:
            check(dest in blocks, (path, dest))
        if block["unwind"] is not None:
            check(blocks[block["unwind"]]["cleanup"], (path, block))
    return blocks


def frontier(graph, starts, anchors):
    """First observable events on all normal execution paths from each origin."""
    todo, seen, found = list(starts), set(), set()
    while todo:
        pc = todo.pop()
        if pc in seen:
            continue
        seen.add(pc)
        if pc in anchors:
            found.add(anchors[pc])
        else:
            todo.extend(graph[pc])
    return sorted(found)


def summarize(blocks, ref):
    counts = Counter(blocks=len(blocks))
    positions = defaultdict(list)
    for site, call in ref["calls"].items():
        positions[call["span"]].append(site)
    calls = {}
    switches = []
    anchors = {}
    normal = {}
    for bb, b in blocks.items():
        normal[bb] = b["normal"]
        counts[b["kind"]] += 1
        counts["cleanup"] += int(b["cleanup"])
        counts.update(b["effects"])
        if b["kind"] == "call":
            candidates = positions[b["span"]]
            # A single '?' produces both Try::branch and FromResidual.
            # Disambiguate only when the printed callee selects a unique name.
            if len(candidates) > 1:
                target = b["code"][-1].split(" = ", 1)[1].split("(", 1)[0]
                names = {j: ref["calls"][j]["path"].split("::")[-1] for j in candidates}
                matched = [j for j, name in names.items()
                           if re.search(r"(?:^|::)" + re.escape(name) + r"(?=::<|$)", target)]
                if matched:
                    candidates = matched
            if len(candidates) > 1:
                strings = {w for w in b["words"] if w.startswith("Str(")}
                keys = strings or set(b["words"])
                matched = [j for j in candidates if set(ref["calls"][j]["operands"]) & keys]
                if matched:
                    candidates = matched
            cleanup = "continue" if b["unwind"] is None else blocks[b["unwind"]]["kind"]
            counts["unwind_continue"] += int(cleanup == "continue")
            calls[bb] = dict(sites=candidates, span=b["span"], text=b["code"][-1], cleanup=cleanup)
            if len(candidates) == 1 and ref["calls"][candidates[0]]["diverges"] and normal[bb]:
                # Built MIR can have a syntactic continuation after a call
                # returning !. The drop-elaborated dump removes this edge.
                calls[bb]["never_continuation"] = normal[bb]
                normal[bb] = []
                counts["never_continuations"] += 1
            anchors[bb] = "call " + str(sorted(candidates))
        if b["kind"] == "return":
            anchors[bb] = "return"
        if b["kind"] == "switch":
            switches.append(dict(bb=bb, span=b["span"], cases=b["cases"]))
    for bb, c in calls.items():
        c["successors"] = frontier(normal, normal[bb], anchors)
    for switch in switches:
        switch["outcomes"] = {k: frontier(normal, [pc], anchors) for k, pc in switch["cases"].items()}
    counts["ambiguous"] = sum(len(c["sites"]) != 1 for c in calls.values())
    counts["missing"] = sum(not c["sites"] for c in calls.values())
    check(not counts["ambiguous"] and sorted(c["sites"][0] for c in calls.values())
          == sorted(ref["calls"]), "stock THIR and MIR call sites are not bijective")
    places = [p for b in blocks.values() for p in b["places"]]
    return dict(counts=counts, calls=calls, switches=switches, entry=frontier(normal, [0], anchors),
                named=places, places=[p[:3] for p in places])


def collect(folder, image):
    bodies = thir(folder, image)
    dumps = folder / "dump"
    for phase in ("built", "ElaborateDrops"):
        paths = {p.name: p for p in dumps.glob(f"*.{phase}.after.mir")}
        for owner, ref in bodies.items():
            name = ref["path"].replace("::", "-")
            filename = f"rustc_lexer.{name}.{phase}.after.mir"
            if filename not in paths:
                check(ref["path"] == "cursor::EOF_CHAR" and not ref["calls"], filename)
                continue
            data = summarize(read_mir(paths.pop(filename)), ref)
            check(len(data["calls"]) == len(ref["calls"]), (owner, phase))
            ref[phase] = data
        check(not paths or phase == "ElaborateDrops" and len(paths) == 1, list(paths))
        for filename, path in paths.items():
            check(filename.endswith("unescape-scan_escape-promoted[0].ElaborateDrops.after.mir"), filename)
            parent, = [ref for ref in bodies.values() if ref["path"] == "unescape::scan_escape"]
            parent["promotion"] = summarize(read_mir(path), dict(calls={}))
    return bodies


def variants(folder):
    """Definition and constructor ordinals from the independent stock THIR ADTs."""
    result = {}
    for raw in (folder / "stock-thir.out").read_text().splitlines():
        if not raw.lstrip().startswith("variants: ["):
            continue
        for index, variant in enumerate(raw.split("VariantDef { def_id: ")[1:]):
            head = variant.split(", name: ")[0]
            for crate, definition in re.findall(r"DefId\((\d+):(\d+) ~ ", head):
                key = int(crate), int(definition)
                check(result.setdefault(key, index) == index, key)
    return result
