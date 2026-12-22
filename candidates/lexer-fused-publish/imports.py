"""Use the pinned stock compiler to inspect the timed fused archives."""

import json
import os
from pathlib import Path
import runpy
import shutil
import tempfile

HERE = Path(__file__).resolve().parent
suite = runpy.run_path(str(HERE / "run.py"))
test = suite["test"]
consumers = test["consumers"]
from inputs import STOCK, control, invoke, require, sha, write  # noqa: E402

RUNS = control.ROOT / "runs"
FUSED = RUNS / "lexer-fused-publish-kaqtgy54"
PREVIOUS = RUNS / "lexer-warp-publish-4ww9yt3f"
PREVIOUS_IMPORTS = {
    "original": (
        "b62d68aa4f969cbe5a326e2574297439d1e02e4bea76c26d382f2112ee51450f",
        "9dba2454ffe2c07dd7d51911bda5d6dfb8d93cc6c6b5f9755258ec38640ae1c2",
    ),
    "edited": (
        "9ca9ccd087ea4a3eed3b4a94b1c0decd3dab977df25ce69dd1ac51877a100564",
        "f50e34994b1ce20e1f6a29eafa9e658505ae8bda857cd5d62a96d9a1743ac856",
    ),
}


def pinned(path, digest):
    require(sha(path.read_bytes()) == digest, path)
    return path


def inspect(root, folder, artifact):
    host = control.SYSROOT.parent
    dirs = [
        host / "stage0-sysroot/lib/rustlib/aarch64-unknown-linux-gnu/lib",
        host / "stage1/lib",
        host / "ci-llvm/lib",
    ]
    env = {
        "LD_LIBRARY_PATH": os.pathsep.join(
            [*map(str, dirs), os.environ.get("LD_LIBRARY_PATH", "")]
        )
    }
    invoke(
        folder,
        "import-graph",
        [
            root / "inspect",
            "--sysroot",
            control.SYSROOT,
            "--crate-type=lib",
            root / "empty.rs",
            "--extern",
            f"rustc_lexer={artifact}",
            "-L",
            f"dependency={root}",
        ],
        extra=env,
    )
    output = folder / "import-graph.out"
    payloads = test["attrs"]["payloads"](output, "attrs ")
    owners = test["exports"]["owners"](output)
    # Also validate the scalar's exact value and the allocation graph.
    bodies, _, memory, uses = consumers.imported(folder)
    return dict(
        owners=owners,
        payloads=payloads,
        bodies=len(bodies),
        allocations=sum(memory.values()),
        uses=sum(uses.values()),
    )


def delta(stock, candidate):
    left, right = stock["payloads"], candidate["payloads"]
    require(left.keys() == right.keys() and len(left) == 66, "attribute inventory")
    require(
        stock["owners"] == candidate["owners"], "definition, argument or CTFE drift"
    )
    return [
        dict(owner=i, expected=left[i], actual=right[i])
        for i in sorted(left)
        if left[i] != right[i]
    ]


def key_changes(root, case, mode, client, old, new):
    # Equal stock-to-candidate deltas can hide simultaneous changes to a
    # common instantiation. Read both pairs of complete mono-item listings.
    filename = client + "-verbose.out"
    changes = {}
    for role, before, after in (
        ("stock", PREVIOUS / case, root / case / "stock"),
        (
            "actual",
            PREVIOUS / "comparison" / case / "resolved/gpu/link",
            root / case / mode,
        ),
    ):

        def keys(folder, spec):
            path = pinned(folder / filename, spec["outputs_sha256"][role][filename])
            return consumers.instances["mono"](path)

        prior = keys(before, old)
        current = keys(after, new)
        changes[role] = dict(
            prior=len(prior),
            current=len(current),
            added=sorted(current - prior),
            missing=sorted(prior - current),
        )
    return changes


def analyze(root, case, report, previous):
    results = {}
    keys = {}
    graphs = {}
    for mode in ("stock", "cpu", "warp"):
        src = FUSED / case / f"9-{mode}"
        row = report[case]["rows"][9][mode]
        folder = root / case / mode
        folder.mkdir(parents=True)
        item = results[mode] = {}
        for kind, suffix in (("metadata", "rmeta"), ("archive", "rlib")):
            dest = folder if kind == "archive" else folder / "metadata"
            dest.mkdir(exist_ok=True)
            path = pinned(src / ("librustc_lexer." + suffix), row[kind])
            copy = dest / path.name
            shutil.copyfile(path, copy)
            item[kind] = inspect(root, dest, pinned(copy, row[kind]))
            item[kind]["sha"] = row[kind]
            if mode != "stock":
                item[kind]["differences"] = delta(results["stock"][kind], item[kind])
        # Both outputs came from one --emit=metadata,link request. The
        # adjacent rmeta is the full combined payload, unlike --emit=metadata.
        require(
            item["archive"]["payloads"] == item["metadata"]["payloads"]
            and item["archive"]["owners"] == item["metadata"]["owners"]
            and item["archive"]["bodies"] == 35,
            (case, mode, "combined pair"),
        )
        prior = (
            PREVIOUS / case
            if mode == "stock"
            else PREVIOUS / "comparison" / case / "resolved/gpu/link"
        )
        pinned(prior / "import-graph.out", PREVIOUS_IMPORTS[case][int(mode != "stock")])
        item["unfused_memory"] = consumers.compare_allocations(prior, folder)
        item["paired_memory"] = consumers.compare_allocations(
            folder, folder / "metadata"
        )
        shutil.copyfile(HERE.parent / "lexer-library/client.rs", folder / "novel.rs")
        if mode != "stock":
            item.update(consumers.compare_allocations(root / case / "stock", folder))
        for client in test["CLIENTS"]:
            if mode == "stock":
                keys[client] = consumers.concrete(root, folder, client)
                graphs[client] = test["LLVM"](folder / (client + ".ll"))
                continue
            spec = consumers.verify(root, keys[client], folder, client)
            old = previous[case]["resolved"]["gpu"]["clients"][client][
                "specializations"
            ]
            calls = test["clients"]["compare"](
                folder, client, spec, graphs[client], old, test["LLVM"]
            )
            item[client] = dict(keys=spec, calls=calls)
        write(root / "progress.json", results)
    for mode in ("cpu", "warp"):
        row = results[mode]
        require(
            row["metadata"]["differences"] == row["archive"]["differences"],
            "combined metadata and archive disagree",
        )
        attrs = previous[case]["resolved"]["gpu"]["link"]["payload_delta"]["different"]
        row["same_usage_delta"] = row["archive"]["differences"] == [
            {k: v for k, v in entry.items() if k != "path"} for entry in attrs
        ]
        for client in test["CLIENTS"]:
            keys_now = row[client]["keys"]
            old = previous[case]["resolved"]["gpu"]["clients"][client][
                "specializations"
            ]
            changes = key_changes(root, case, mode, client, old, keys_now)
            row[client]["key_changes"] = changes
            row[client]["same_keys"] = (
                all(not (v["added"] or v["missing"]) for v in changes.values())
                and keys_now["parents"] == old["parents"]
            )
            row[client]["same_lexer_edges"] = all(
                keys_now[k] == old[k] for k in ("actual_edges", "stock_edges")
            )
        print(
            case,
            mode,
            "attr",
            len(row["archive"]["differences"]),
            row["same_usage_delta"],
            [
                (
                    c,
                    len(row[c]["keys"]["added"]),
                    row[c]["same_keys"],
                    row[c]["same_lexer_edges"],
                )
                for c in test["CLIENTS"]
            ],
        )
    return results


def main():
    current = control.preflight()
    identity = json.loads(
        pinned(
            FUSED / "identity.json",
            "6922092334f1f51f5511a9af49c21467914ee073c6fe5037dc0bb02985dd3f8f",
        ).read_text()
    )
    report = json.loads(
        pinned(
            FUSED / "results.json",
            "17c9dc0c2ded3592517f062de3a7d248cc259c6c1e81af57d57363ecb3e30c28",
        ).read_text()
    )
    previous = json.loads(
        pinned(
            PREVIOUS / "results.json",
            "d4572fc359350673cf64e22aa4b764776f0642be735596d7b5068a500af7d892",
        ).read_text()
    )
    require(
        current["rustc_sha256"] == identity["rustc_sha256"] == sha(STOCK.read_bytes()),
        "stock drift",
    )
    root = Path(tempfile.mkdtemp(prefix="lexer-imports-", dir=RUNS))
    print(root, flush=True)
    write(root / "identity.json", current)
    for path, digest in (
        (
            PREVIOUS / "inspect",
            "f8c3d9ad3297b7717e8bcec3fbebe0595bc15e4bdd0f29207e0f2fae502ab645",
        ),
        (
            PREVIOUS / "empty.rs",
            "dc948e3673b1bd51e92ba898cf3333e89725831ba570ecf4fc97207382d4a95b",
        ),
        (FUSED / suite["XID"], suite["XID_SHA"]),
    ):
        shutil.copy2(pinned(path, digest), root / path.name)
    results = {case: analyze(root, case, report, previous) for case in test["CASES"]}
    write(root / "results.json", results)
    print(root / "results.json")


if __name__ == "__main__":
    main()
