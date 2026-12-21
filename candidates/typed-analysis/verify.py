"""Decode only post-publication. Independently validate the liveness solution."""
import json
import struct


def inspect_cfg(folder, oracle, normalized):
    data = (folder / "input.qin").read_bytes()
    h = struct.unpack_from("<11I", data)
    strings = data[-h[7]:]
    def text(i):
        return strings[i:strings.index(0, i)].decode()

    def node(i):
        return struct.unpack_from("<16I", data, (11 + h[1]*5 + h[2]*5 + i*16)*4)

    cfg = list(struct.iter_unpack("<6I5Q", (folder / "gpu.facts.cfg").read_bytes()))
    oracle.check(len(cfg) == h[3], "wrong CFG size")
    stock = {}
    if (folder / "thir.out").exists():
        for m in oracle.SCOPE.finditer((folder / "thir.out").read_text()):
            stock[int(m[2]), int(m[3])] = m[1]
    matches = scopes = 0
    mismatches = []
    holes = []
    for i, (body, successor, other, ty, method, args, uses, kills, live, _, _) in enumerate(cfg):
        expected = uses | ((cfg[successor][8] | cfg[other][8]) & ~kills)
        oracle.check(live == expected, f"liveness mismatch at {i}")
        n = node(i)
        if text(n[6]) != "Expr":
            continue
        if not body:
            holes.append((i, text(n[7]), n[0], n[2], text(node(n[2])[6])))
            continue
        if n[:2] in stock:
            scopes += 1
            if normalized(text(ty)) == normalized(stock[n[:2]]):
                matches += 1
            else:
                mismatches.append((n[:2], text(ty), stock[n[:2]]))
    (folder / "differences.json").write_text(json.dumps(dict(holes=holes, types=mismatches), indent=2))
    print(folder.name, "missing", holes[:12], "matches", matches, scopes, len(stock), "diff", mismatches[:2])
    oracle.check(not holes and not mismatches and scopes == len(stock), f"check {folder}/differences.json")
    return dict(expressions_missing=len(holes), stock_scopes=len(stock), shared=scopes, normalized_matches=matches)
