"""Rebind Cargo's artifact list to the fresh tree retained after each trial."""

from pathlib import Path
import hashlib
import json
import sys


def require(ok, why):
    if not ok:
        raise ValueError(why)


def products(folder):
    events = [
        json.loads(line) for line in (folder / "cargo.jsonl").read_bytes().splitlines()
    ]
    require(events[-1] == dict(reason="build-finished", success=True), folder)
    artifacts = [m for m in events if m["reason"] == "compiler-artifact"]
    require(
        len(artifacts) == 28
        and all(not m["fresh"] and m["filenames"] for m in artifacts),
        folder,
    )
    result = {}
    for m in artifacts:
        for path in m["filenames"]:
            p = Path(path)
            require(
                p.is_absolute()
                and ".." not in p.parts
                and p.parts.count("target") == 1,
                p,
            )
            key = Path(*p.parts[p.parts.index("target") :])
            require(
                key.parts[:2] == ("target", "release") and str(key) not in result, key
            )
            actual = folder / key
            require(
                actual.is_file()
                and not actual.is_symlink()
                and actual.resolve().is_relative_to((folder / "target").resolve()),
                actual,
            )
            result[str(key)] = hashlib.sha256(actual.read_bytes()).hexdigest()
    require(len(result) == 44, (folder, len(result)))
    return result


def compare(root):
    ref = products(root / "-1-stock")
    labels = [
        f"{i}-{mode}" for i in range(6) for mode in ("stock", "cpu", "hir", "gpu")
    ]
    for label in ["-1-audit", *labels]:
        obs = products(root / label)
        require(
            obs == ref,
            (label, [k for k in set(ref) | set(obs) if ref.get(k) != obs.get(k)]),
        )
    print("26 clean builds matched all", len(ref), "Cargo artifact files")
    return ref


if __name__ == "__main__":
    compare(Path(sys.argv[1]))
