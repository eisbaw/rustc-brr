"""Check exported templates against separate rustc imports and downstream traces."""

from collections import Counter
from functools import lru_cache
import copy
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "borrowed-aggregates"))
import payload
from inputs import require, sha, write


def normalized(data):
    _, types, pool, bodies = data

    def params(values):
        return tuple(
            (kind, ty(value) if kind == 1 else value, aux)
            for kind, value, aux in values
        )

    @lru_cache(None)
    def ty(i):
        if not i:
            return None
        *shape, values = types[i]
        return *shape, params(values)

    result = {}
    for owner, row in bodies.items():
        labels = {pc: i for i, pc in enumerate(row["code"], 1)}
        labels[0] = 0
        code = []
        for x in row["code"].values():
            y = dict(x, ty=ty(x["ty"]), edges=tuple(labels[i] for i in x["edges"]))
            if "params" in x:
                y.update(params=params(x["params"]), callee=ty(x["callee"]))
            if x["op"] == 17:
                y["first"] = 0
                y["captures"] = [
                    (*c[:4], *map(ty, c[4:7]), c[7]) for c in x["captures"]
                ]
            if x["op"] == 35:
                y["a"] = pool[x["a"]].hex()
            code.append(y)
        result[owner] = dict(row, entry=labels[row["entry"]], code=code)
    return result


def imported(folder):
    bodies, mir, memory, uses, scalars = {}, {}, {}, [], {}
    for line in (folder / "import-graph.out").read_text().splitlines():
        label, key, tail = line.split(" ", 2)
        if label == "attrs":
            # The stock reader also reports parameter flags for native-only
            # methods. These rows have no MIR allocation or relocation.
            require(key.isdecimal() and (tail == "-" or all(
                v.isdecimal() and int(v) < 16 for v in tail.split(",")
            )), line)
        elif label == "scalar":
            scalars[int(key)] = tail
        elif label == "body":
            phase, args, locals_, blocks, name = tail.split(" ", 4)
            require(phase == "optimized" and int(key) not in bodies, line)
            bodies[int(key)] = (int(args), int(locals_), int(blocks), name)
        elif label == "root":
            phase, _, alloc = tail.split()
            require(phase == "optimized", line)
            uses.append((int(key), alloc))
        elif label == "memory":
            align, mut, data = tail.split()
            require(align == "1" and mut == "Not" and key not in memory, line)
            memory[key] = bytes.fromhex(data)
        elif label == "mir":
            phase, text = tail.split(" ", 1)
            require(phase == "optimized" and int(key) not in mir, key)
            mir[int(key)] = text
        else:
            raise RuntimeError(("unsupported relocation or record", line))
    require(bodies.keys() == mir.keys() and set(memory) == {k for _, k in uses}, folder)
    require(
        scalars == {9: "rustc_lexer::cursor::EOF_CHAR char Scalar(0x00000000)"}, scalars
    )
    return (
        bodies,
        mir,
        Counter(memory.values()),
        Counter((i, memory[k]) for i, k in uses),
    )


def check_graph(templates, strings, stock, clients):
    bodies, mir, memory, uses = stock
    require(set(templates) == set(bodies) | {9}, "body inventory")
    require(Counter(strings.values()) == memory, "allocation inventory")
    actual = Counter(
        (k, bytes.fromhex(x["a"]))
        for k, v in templates.items()
        for x in v["code"]
        if x["op"] == 35
    )
    require(actual == uses, "allocation uses")
    lit, ret = templates[9]["code"]
    require(
        templates[9]["kind"] == 5
        and lit["op"] == 8
        and lit["ty"][0] == 2
        and lit["a"] == 0
        and ret["op"] == 3
        and ret["a"] == lit["dst"],
        "EOF_CHAR",
    )

    # The stock closure MIR takes the environment as an implicit first argument.
    param = (15, 0, 0, 0, ())
    captures = {}
    for owner, row in templates.items():
        if owner == 9:
            continue
        require(
            bodies[owner][0] == row["arguments"] + (row["kind"] == 2), ("arity", owner)
        )
        for x in row["code"]:
            if x["op"] != 17:
                continue
            child = x["target"]
            env = x["ty"]
            c = templates[child]
            require(
                c["parent"] == c["root"] == owner
                and c["kind"] == 2
                and bodies[child][-1] == bodies[owner][-1] + "::{closure#0}",
                "closure parent",
            )
            require(
                env[:4] == (13, 0, 0, child) and child not in captures, "closure type"
            )
            ((cid, slot, base, use, root, place, stored, mutable),) = x["captures"]
            require(
                cid == child
                and slot == 0
                and base
                and root == place
                and env[-1][-1] == (1, (8, 0, 0, 0, ((1, stored, 0),)), 0),
                "closure slot",
            )
            if row["kind"] == 1:
                require(
                    env[-1][:-3] == ((1, param, 0),)
                    and use == 2
                    and not mutable
                    and root == (9, 1, 0, 0, ((2, 0, 0), (1, param, 0)))
                    and stored == (9, 1, 0, 0, ((2, 0, 0), (1, root, 0)))
                    and ".0: &mut &mut F)" in mir[child],
                    "adapter capture",
                )
            else:
                require(
                    len(env[-1]) == 3
                    and use == 4
                    and mutable
                    and stored
                    == root
                    == (9, 0, 0, 0, ((2, 0, 0), (1, (6, 0, 0, 0, ()), 0)))
                    and ".0: &str)" in mir[child],
                    "opaque capture",
                )
            captures[child] = env
    require(
        set(captures) == {k for k, v in templates.items() if v["kind"] == 2},
        "closure coverage",
    )
    paths = {}
    for owner, row in templates.items():
        for x in row["code"]:
            target = x["target"]
            if x["op"] != 1 or x["crate"] or templates.get(target, {}).get("kind") != 1:
                continue
            ty = x["callee"]
            require(
                ty[:4] == (12, 2, 0, target)
                and len(ty[-1]) == 1
                and x["count"] == bodies[target][0]
                and owner not in paths,
                "call target",
            )
            substitution = ty[-1][0][1]
            path = [target]
            arg = "F"
            if substitution != param:
                child = substitution[3]
                require(
                    substitution == captures[child]
                    and templates[child]["parent"] == owner,
                    "generic parent",
                )
                arg = "{closure@" + bodies[owner][-1] + "<F>::{closure#0}}"
                path.insert(0, child)
            require(
                bodies[target][-1] + "::<" + arg + ">(" in mir[owner],
                "stock substitution",
            )
            paths[owner] = path
    comparisons = {}
    for name, client in clients.items():
        for b in client["bindings"]:
            path = paths[b["target"]]
            require(
                path == sorted(b["stock_nodes"].values())
                and b["byte"] == (len(path) == 2),
                ("client substitution", name, b["parent"]),
            )
        comparisons[name] = len(client["bindings"])
    require(
        set(paths) == {x["target"] for c in clients.values() for x in c["bindings"]},
        "wrapper coverage",
    )
    return dict(
        optimized=len(bodies),
        scalar=1,
        allocations=memory.total(),
        uses=uses.total(),
        closures=sorted(captures),
        paths=paths,
        bindings=comparisons,
        instructions=sum(len(v["code"]) for v in templates.values()),
    )


def rejects(reason, fn, *args):
    try:
        fn(*args)
    except RuntimeError as err:
        require(str(err) == reason, (err, reason))
        return reason
    raise RuntimeError(("accepted", reason))


def analyze(root):
    report = json.loads((root / "results.json").read_text())
    directory = Path(report["instances"]["directory"]).name
    clients = json.loads((root / directory / "report.json").read_text())["clients"]
    stock = imported(root / "stock")
    empty = imported(root / "metadata")
    require(not empty[0], "standalone metadata contains MIR")
    result = {"standalone_bodies": 0, "original_publication_parity": False}
    baseline = None
    for policy in ("typed", "resolved"):
        folder = root / policy / "lexer"
        row = report[policy]
        data = (folder / "gpu.lix").read_bytes()
        require(
            sha(data) == row["cpu"]["packet"] == row["gpu"]["packet"]
            and data == (folder / "cpu.lix").read_bytes(),
            "packet mismatch",
        )
        parsed = payload.decode(data)
        require(sha(parsed[0]) == row["gpu"]["sha"], "object mismatch")
        templates = normalized(parsed)
        strings = parsed[2]
        check = check_graph(templates, strings, stock, clients)
        if baseline is not None:
            require(templates == baseline, "policy mismatch")
        baseline = templates
        require(imported(folder / "metadata") == empty, "standalone")
        erased = imported(folder / "link")
        require(
            set(erased[0]) == set(check["paths"]) and not erased[2], "erased comparison"
        )
        missing = sorted(set(stock[0]) - set(erased[0]))
        different = sorted(k for k, v in erased[1].items() if v != stock[1][k])
        bad = bytearray(data)
        bad[-137] ^= 1
        swap = copy.deepcopy(templates)
        swap[30]["parent"], swap[35]["parent"] = swap[35]["parent"], swap[30]["parent"]
        calls = [
            next(x for x in swap[k]["code"] if x["op"] == 1 and not x["crate"])
            for k in (28, 33)
        ]
        a, b = [x["callee"] for x in calls]
        negative = [
            rejects("damaged export", payload.decode, bad),
            rejects(
                "body inventory",
                check_graph,
                {k: v for k, v in templates.items() if k != 43},
                strings,
                stock,
                clients,
            ),
            rejects(
                "allocation inventory",
                check_graph,
                templates,
                dict(list(strings.items())[1:]),
                stock,
                clients,
            ),
            rejects("closure parent", check_graph, swap, strings, stock, clients),
        ]
        swap[30]["parent"], swap[35]["parent"] = swap[35]["parent"], swap[30]["parent"]
        calls[0]["callee"], calls[1]["callee"] = (*a[:-1], b[-1]), (*b[:-1], a[-1])
        negative.append(
            rejects("generic parent", check_graph, swap, strings, stock, clients)
        )
        result[policy] = dict(
            **check,
            erased_missing=missing,
            erased_text_differences=different,
            rejected=negative,
        )
    write(root / "analysis.json", result)
    return result


if __name__ == "__main__":
    print(analyze(Path(sys.argv[1])))
