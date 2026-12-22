"""Reconcile the selected dependency with both lexer entry packets."""

import re
from hashlib import sha256
from pathlib import Path


def first_import(h):
    return (
        11
        + 5 * h[1]
        + 5 * h[2]
        + 16 * h[3]
        + 7 * h[4]
        + 3 * (h[5] + h[6])
        + 4 * h[8]
        + 5 * h[3]
        + h[9]
    )


def identity(packet, policy):
    """Read the common QIN4/5 import table, keyed by trait method definition."""
    if packet[:4] != {"typed": b"QIN5", "resolved": b"QIN4"}[policy]:
        raise ValueError("expected lexer projection")
    h = memoryview(packet).cast("I")
    first = first_import(h)
    pool = 4 * (first + 7 * h[10] + (12 * h[3] if packet[3] == ord("5") else 0))
    strings = packet[pool : pool + h[7]]
    if h[10] != 2 or len(strings) != h[7]:
        raise ValueError("expected two Unicode imports")

    def text(index):
        return strings[index : strings.index(0, index)].decode()

    (crate,) = [
        h[i : i + 5]
        for i in range(11, 11 + 5 * h[1], 5)
        if text(h[i + 3]) == "unicode_xid"
    ]
    number, lo, hi, _, svh = crate
    exports = {}
    for i in range(first, first + 14, 7):
        source, method, receiver, result, impl, body, symbol = h[i : i + 7]
        if (source, impl, receiver, result) != (
            number,
            number,
            2,
            1,
        ) or method in exports:
            raise ValueError("invalid char to bool import")
        exports[method] = dict(body=body, symbol=text(symbol))
    return dict(stable_id=lo + (hi << 32), svh=text(svh), exports=exports)


def verify(packet, meta, crate_info, selected, scope, policy):
    actual = identity(packet, policy)
    ((hash_hex, stable),) = re.findall(
        r"^hash ([a-f0-9]{32}) stable_crate_id StableCrateId\((\d+)\)", crate_info, re.M
    )
    lo, hi = int(hash_hex[16:], 16), int(hash_hex[:16], 16)
    # The pinned API4 declaration builder emits trait methods 4/5 and
    # their impl methods 8/9 in source order. The crate ID and symbol
    # namespace come from this compilation.
    expected = {
        4 + i: dict(body=8 + i, symbol=f"g32{scope}_char_bool_is_xid_{name}")
        for i, name in enumerate(("start", "continue"))
    }
    if not (
        actual["stable_id"] == int(stable) == int(scope[:16], 16)
        and actual["svh"] == f"Svh {{ hash: Fingerprint({lo}, {hi}) }}"
        and actual["exports"] == expected
        and {v["symbol"] for v in expected.values()} == set(selected)
    ):
        raise ValueError("stale Unicode projection")
    return dict(
        actual,
        metadata=sha256(meta.read_bytes()).hexdigest(),
        packet=sha256(packet).hexdigest(),
    )


def project(folder, row, control, compiler, env):
    import subprocess

    dispatch = row["dispatch"]["rustc_lexer"]
    args = dispatch["command"][1:]
    (meta,) = [Path(v.split("=", 1)[1]) for v in args if v.startswith("unicode_xid=")]
    crate_info = control.output(control.RUSTC, "-Zls=root", meta)
    (folder / "crate-info").write_text(crate_info)
    (folder / "selected.rmeta").write_bytes(meta.read_bytes())
    args[args.index("--out-dir") + 1] = str(folder)
    args[args.index("--emit=dep-info,metadata,link")] = "--emit=metadata"
    results = {}
    for policy, selectors in (
        ("typed", dict(RUSTC_GPU_QUERY_JOINT="1", RUSTC_GPU_QUERY_FAST="1")),
        ("resolved", dict(RUSTC_GPU_QUERY_DECLS="1", RUSTC_GPU_QUERY_CANONICAL="1")),
    ):
        path = folder / (policy + ".qin")
        settings = dict(
            env,
            RUSTC_GPU_QUERY_INPUT=str(path),
            RUSTC_GPU_QUERY_IMPORT="unicode_xid",
            RUSTC_GPU_SOURCE_ABI=control.PIN[:9],
            **selectors,
        )
        subprocess.run(
            [compiler, *args, "--sysroot", control.SYSROOT],
            cwd=dispatch["cwd"],
            env=settings,
            check=True,
        )
        packet = path.read_bytes()
        scope = row["dependency"]["unicode_xid"]["scope"]
        r = results[policy] = verify(
            packet, meta, crate_info, row["xid_refs"], scope, policy
        )
        if r["metadata"] != row["archives"]["unicode_xid"]["rmeta"]:
            raise ValueError("substituted Unicode metadata")
        swapped = memoryview(bytearray(packet)).cast("I")
        i = first_import(swapped) + 6
        swapped[i], swapped[i + 7] = swapped[i + 7], swapped[i]
        stale = re.sub(
            r"^hash ([a-f0-9])",
            lambda m: "hash " + ("0" if m[1] != "0" else "1"),
            crate_info,
            count=1,
            flags=re.M,
        )
        for bad, info in [(packet, stale), (swapped.tobytes(), crate_info)]:
            try:
                verify(bad, meta, info, row["xid_refs"], scope, policy)
            except ValueError as err:
                if str(err) != "stale Unicode projection":
                    raise
            else:
                raise ValueError("accepted stale Unicode metadata or swapped symbol")
    return results
