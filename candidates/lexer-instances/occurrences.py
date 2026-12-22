"""Join LRM1 string occurrences to decoded MIR locations and stock enum arms."""

from collections import Counter
import json
import re

from instances import check


def roots(folder):
    # validate.imported has checked promotion, alignment and allocation closure.
    memory, uses = {}, {}
    for line in (folder / "import-graph.out").read_text().splitlines():
        if line.startswith("memory "):
            _, alloc, _, _, data = line.split()
            memory[alloc] = bytes.fromhex(data)
        if line.startswith("root "):
            _, owner, _, location, alloc = line.split()
            key = int(owner), location
            check(key not in uses, ("ambiguous literal location", key))
            uses[key] = alloc
    return {key: memory[alloc] for key, alloc in uses.items()}


def imported_site(body, pc):
    # intern.rs Builder::bb swaps entry with PC 1. Each op 4 emits exactly
    # one assignment, the first statement of its imported basic block.
    block = 0 if pc == body.entry else body.entry - 1 if pc == 1 else pc - 1
    return f"bb{block}[0]"


def variant_paths(body, stock_mir, locations):
    """Match formatter arms by discriminant, independent of either block order."""
    switches = re.findall(r"switchInt\([^\n]*?\) -> \[(.*?)\];", json.loads(stock_mir))
    (switch,) = switches
    targets = re.findall(r"(\d+): bb(\d+)", switch)
    stock = {int(tag): block for tag, block in targets}
    by_block = {loc.split("[")[0]: loc for loc in locations}
    check(
        len(stock) == len(targets) == len(by_block) == len(locations),
        "ambiguous stock arms",
    )
    paths = {}
    for test in body.code.values():
        if test.op != 14:
            continue
        crate, _, ordinal = test.imm
        tag = ordinal - 1
        check(not crate and tag in stock, ("unknown discriminant", tag))
        pc = test.normal
        seen = set()
        while body.code[pc].op != 4:
            step = body.code[pc]
            check(
                pc not in seen and step.normal and not step.other,
                ("ambiguous formatter arm", tag),
            )
            seen.add(pc)
            pc = step.normal
        check(pc not in paths, ("shared formatter literal", pc))
        paths[pc] = (by_block["bb" + stock.pop(tag)], tag)
    check(not stock, ("missing discriminants", stock))
    return paths


def require_sites(expected, observed):
    check(expected == observed, "imported literal location changed")


def exchange_control(expected, observed):
    """Exchange two decoded roots. Keep both owner and content counts intact."""
    first, second = next(
        (a, b)
        for a in observed
        for b in observed
        if a[0] == b[0] and observed[a] != observed[b]
    )
    changed = observed.copy()
    changed[first], changed[second] = observed[second], observed[first]

    def counts(values):
        return Counter((owner, data) for (owner, _), data in values.items())

    check(counts(changed) == counts(observed), "allocation exchange changed counts")
    try:
        require_sites(expected, changed)
    except ValueError:
        return first, second
    raise ValueError("accepted within-owner allocation exchange")


def compare_sites(reader, q, reference, emitted, stock_mir):
    stock = roots(reference)
    observed = roots(emitted)
    expected, sites, result = {}, set(), []
    for owner, body in reader.bodies.items():
        literals = {pc: x for pc, x in body.code.items() if x.op == 4}
        if not literals:
            continue
        locations = [loc for i, loc in stock if i == owner]
        check(len(locations) == len(literals), ("stock occurrence count", owner))
        if len(literals) == 1:
            paths = {next(iter(literals)): (locations[0], None)}
        else:
            paths = variant_paths(body, stock_mir[owner], locations)
        for pc, x in literals.items():
            (data,) = x.imm
            node = q.nodes[x.site]
            check(
                node[0] == owner
                and x.site not in sites
                and q.text(node[8]) == 'Str("' + data.decode() + '", Cooked)',
                ("source literal", owner, x.site),
            )
            sites.add(x.site)
            loc = imported_site(body, pc)
            expected[owner, loc] = data
            origin, tag = paths[pc]
            check(
                stock.pop((owner, origin)) == data,
                ("stock literal", owner, origin, tag),
            )
            result.append(
                dict(
                    owner=owner,
                    site=x.site,
                    pc=pc,
                    imported=loc,
                    stock=origin,
                    discriminant=tag,
                    text=data.decode(),
                )
            )
    check(not stock, "unmapped stock literals")
    require_sites(expected, observed)
    return dict(
        sites=sorted(result, key=lambda x: x["site"]),
        rejected_imported_exchange=exchange_control(expected, observed),
    )
