"""Cross-check a Hyp JSON export, asset bytes, task graph and research links."""

from collections import Counter
import graphlib
import hashlib
import json
from pathlib import Path
import re
import sys


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def audit(export):
    records = [o["record"] for o in json.loads(export.read_bytes())["objects"]]
    require(records, "empty Hyp export")
    objects = {o["id"]: o for o in records}
    require(len(objects) == len(records), "duplicate Hyp ID")
    files = 0
    size = 0
    for row in records:
        if row["kind"] == "data":
            digest = row["sha256"]
            require(re.fullmatch("[a-f0-9]{64}", digest), row["id"])
            path = Path("hyp/assets") / digest
            with path.open("rb") as stream:
                require(
                    path.stat().st_size == row["size"]
                    and hashlib.file_digest(stream, "sha256").hexdigest() == digest,
                    path,
                )
            files += 1
            size += row["size"]
        if row["kind"] == "assessment":
            require(objects[row["hypothesis"]]["kind"] == "hypothesis", row["id"])
            for key in row["evidence"]:
                require(objects[key]["kind"] == "evidence", key)
        if row["kind"] == "evidence":
            for key in row.get("data", []):
                require(objects.get(key, {}).get("kind") == "data", (row["id"], key))
    deps, status = {}, {}
    tasks = list(Path("backlog/tasks").glob("task-*.md"))
    for path in tasks:
        header = path.read_text().split("---", 2)[1]
        key = re.search(r"^id: (TASK-[\d.]+)$", header, re.M)[1]
        require(key not in deps, key)
        status[key] = re.search(r"^status: (.+)$", header, re.M)[1]
        block = re.search(r"^dependencies:(?: \[\]|((?:\n  - [^\n]+)+))$", header, re.M)
        require(block, path)
        deps[key] = set(re.findall(r"  - (TASK-[\d.]+)$", block[1] or "", re.M))
        require(len(deps[key]) == (block[1] or "").count("  - "), key)
    require(deps and files, "empty audit")
    for key in graphlib.TopologicalSorter(deps).static_order():
        require(key in deps, ("missing task", key))
        if status[key] == "Done":
            require(
                all(status[x] == "Done" for x in deps[key]), ("unmet prerequisite", key)
            )

    docs = [*Path(".").glob("*.md"), *Path("candidates").glob("*/*.md")]
    for path in docs + tasks:
        text = path.read_text()
        for ref in set(re.findall(r"\b[HEFDAPGRXL]-[a-f0-9]{8}\b", text)):
            require(sum(k.startswith(ref) for k in objects) == 1, (ref, path))
        if path in docs:
            for ref in re.findall(r"\]\(([^)#]+)", text):
                if not ref.startswith(("http:", "https:", "mailto:")):
                    require((path.parent / ref).exists(), (path, ref))
    return dict(
        records=len(objects),
        data=files,
        bytes=size,
        documents=len(docs),
        tasks=len(deps),
        status=Counter(status.values()),
    )


if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1])), indent=2))
