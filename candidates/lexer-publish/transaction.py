"""Publish a verified metadata/archive pair as one directory in an isolated target.

Exercise the projected publication boundary only. The stock Cargo layout and
the host encoder remain unchanged. No guarantee about power loss or fsync.
"""

import json
import os
from pathlib import Path
import re
import runpy
import signal
import sys
import tempfile

HERE = Path(__file__).resolve().parent
suite = runpy.run_path(str(HERE / "run.py"))
test = suite["test"]
from inputs import FORK, STOCK, control, invoke, require, sha, write  # noqa: E402


def read(path):
    return json.loads(path.read_text())


def pair(folder):
    return {
        key: sha((folder / ("librustc_lexer." + ext)).read_bytes())
        for key, ext in (("metadata", "rmeta"), ("archive", "rlib"))
    }


def attempt(root, case, policy, folder, expected, stale_hash, fault):
    target = folder / "published"
    require(not target.exists(), target)
    obj = root / case / policy / "gpu.o"
    with tempfile.TemporaryDirectory(prefix=".private-", dir=folder) as temp:
        stage = Path(temp) / "stage"
        pid = os.fork()
        if pid == 0:
            try:
                test["exports"]["publication"](
                    root,
                    stage,
                    case,
                    policy,
                    FORK,
                    obj,
                    "metadata,link",
                    direct_unwind="specialize",
                    attributes=True,
                )
                if fault == "stale":
                    other = "original" if case == "edited" else "edited"
                    old = (
                        root
                        / "comparison"
                        / other
                        / policy
                        / "gpu/link/librustc_lexer.rmeta"
                    )
                    (stage / old.name).write_bytes(old.read_bytes())
                if pair(stage) != expected:
                    os._exit(42)
                if fault == "interrupt":
                    # The complete private generation exists. Withhold the
                    # single visibility transition so the parent can cancel.
                    signal.raise_signal(signal.SIGSTOP)
                stage.rename(target)
                os._exit(0)
            except BaseException:
                import traceback

                traceback.print_exc()
                os._exit(1)
        _, status = os.waitpid(pid, os.WUNTRACED)
        stopped = os.WIFSTOPPED(status)
        stop_signal = os.WSTOPSIG(status) if stopped else None
        if stopped:
            os.kill(pid, signal.SIGKILL)
            _, status = os.waitpid(pid, 0)
        code = os.waitstatus_to_exitcode(status)
        require(
            stop_signal == (signal.SIGSTOP if fault == "interrupt" else None)
            and code == {"interrupt": -signal.SIGKILL, "stale": 42, "retry": 0}[fault],
            (fault, status),
        )
        require(target.exists() == (fault == "retry"), (fault, target))
        observed = pair(stage if fault != "retry" else target)
        require(
            observed["archive"] == expected["archive"]
            and observed["metadata"]
            == (stale_hash if fault == "stale" else expected["metadata"]),
            observed,
        )
        return dict(status=code, visible=target.exists(), observed=observed)


def main(name):
    require(re.fullmatch("lexer-publish-[a-z0-9_]{8}", name), name)
    root = control.ROOT / "runs" / name
    identity = read(root / "identity.json")
    current = control.preflight()
    require(
        control.verified_candidate(FORK, current["fork"]) == identity["candidate"]
        and current["rustc_sha256"] == identity["rustc_sha256"],
        "compiler drift",
    )
    report = read(root / "results.json")
    checks = read(root / "publication.json")
    dest = Path(tempfile.mkdtemp(prefix="transaction-", dir=root))
    print(dest, flush=True)
    rows = {}
    for case in test["CASES"]:
        for policy in test["POLICIES"]:
            label = case + "-" + policy
            folder = dest / label
            folder.mkdir()
            r = report[case][policy]
            obj = root / case / policy / "gpu.o"
            require(sha(obj.read_bytes()) == r["workers"]["gpu"]["sha"], obj)
            expected = {k: r["gpu"]["link"][k] for k in ("metadata", "archive")}
            other = "original" if case == "edited" else "edited"
            stale_hash = report[other][policy]["gpu"]["link"]["metadata"]
            require(stale_hash != expected["metadata"], "ineffective metadata edit")
            row = rows[label] = {
                fault: attempt(root, case, policy, folder, expected, stale_hash, fault)
                for fault in ("interrupt", "stale", "retry")
            }
            caller = root / "comparison" / case / "unseen/probe.rs"
            require(
                sha(caller.read_bytes()) == checks[case]["unseen"]["source"], caller
            )
            lib = folder / "published/librustc_lexer.rlib"
            invoke(
                folder,
                "caller",
                [
                    STOCK,
                    *test["lib"]["module"]["PROFILE"],
                    caller,
                    "--extern",
                    f"rustc_lexer={lib}",
                    "-L",
                    f"dependency={root}",
                    "-o",
                    folder / "caller",
                ],
            )
            invoke(folder, "check", [folder / "caller"])
            row["result"] = (folder / "check.out").read_text()
            require(
                row["result"] == checks[case]["unseen"]["results"]["stock"]
                and pair(folder / "published") == expected,
                label,
            )
            print(label, row["result"].strip(), flush=True)
    write(dest / "results.json", dict(source=name, identity=current, attempts=rows))
    print(dest / "results.json")


if __name__ == "__main__":
    main(sys.argv[1])
