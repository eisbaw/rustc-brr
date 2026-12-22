"""Fresh-reference edits and crossed replies during an actual Cargo build."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import socket
import tempfile
import threading

from inputs import require


def journey(root, report, leaf, pools, w):
    lib = report["config"]["lib"]
    original = lib.read_bytes()
    source = leaf.read_bytes()
    rows = report["edits"] = {}

    def group(tag, changed, **kwargs):
        run = rows[tag] = {}
        if tag in ("leaf", "library", "breaking", "repair"):
            reference = rows[tag + "-reference"] = w.invoke(
                root, report, "stock", "reference-" + tag, **kwargs
            )
        for mode in w.modes:
            target = "edit-prime-" + mode
            run[mode] = w.invoke(
                root,
                report,
                mode,
                "edit-" + tag + "-" + mode,
                pools.get(mode),
                target=target,
                changed=changed,
                **kwargs,
            )
            if tag in ("leaf", "library", "repair"):
                require(
                    all(
                        run[mode]["products"][k]["output"]
                        == reference["products"][k]["output"]
                        for k in w.names
                    ),
                    tag,
                )
        return run

    seed = group("prime", w.units)
    w.compare(seed)
    n = w.cargo.corpus.edit(leaf.parents[2], "compiler", "leaf")
    edited = group("leaf", {"compiler"}, leaf=n)
    w.cargo.delivery.tokens.replace(
        lib, "if input.is_empty() {", "if input.len() <= 1 {"
    )
    deps = w.consumers | {"rustc_lexer"}
    changed = group("library", deps, leaf=n, edited=True)
    lib.write_bytes(original)
    leaf.write_bytes(source)
    w.cargo.delivery.tokens.replace(lib, "pub fn tokenize(", "pub(crate) fn tokenize(")
    breaking = group("breaking", deps, private=True)
    lib.write_bytes(original)
    fixed = group("repair", deps)
    w.compare(fixed)
    noop = group("noop", set())
    for m in w.modes:
        require(
            seed[m]["metadata"] == fixed[m]["metadata"] != breaking[m]["metadata"], m
        )
        require(seed[m]["archive"] == edited[m]["archive"] != changed[m]["archive"], m)
        if m in w.native:
            require(seed[m]["text"] == breaking[m]["text"] == fixed[m]["text"], m)
            require(
                seed[m]["programs"]["compiler"]["pid"]
                != edited[m]["programs"]["compiler"]["pid"],
                m,
            )
        for k in w.names:
            a, b, c = [r[m]["products"][k] for r in (seed, edited, changed)]
            require(
                (a["binary"] != b["binary"]) == (k == "compiler")
                and c["output"] != b["output"],
                (m, k),
            )
            require(a == fixed[m]["products"][k] == noop[m]["products"][k], (m, k))
    w.write(root / "progress.json", report)


def crossed(root, report, w):
    # Exchange real payloads after service compilation, preserving each
    # client's header. The compiler must check the request hash itself.
    frame = w.p.FRAME
    swaps = []
    gate = threading.Barrier(2)
    lock = threading.Lock()

    @contextmanager
    def intercept(server):
        def read(f):
            header = f.read(frame.size)
            fields = frame.unpack(header)
            data = f.read(fields[1])
            require(len(data) == fields[1] and not f.read(1), "frame")
            return header, fields, data

        def handle(s):
            with s, s.makefile("rb") as f, socket.socket(socket.AF_UNIX) as upstream:
                s.settimeout(35)
                header, fields, data = read(f)
                upstream.settimeout(35)
                upstream.connect(server.env["GPU_WHOLE_SOCKET"])
                upstream.sendall(header + data)
                upstream.shutdown(socket.SHUT_WR)
                with upstream.makefile("rb") as stream:
                    response, meta, payload = read(stream)
                require(meta[2] == fields[2], "response identity")
                with lock:
                    i = len(swaps)
                    if i < 2:
                        swaps.append((meta[2], payload))
                if i < 2:
                    gate.wait(25)
                    payload = swaps[1 - i][1]
                    response = frame.pack(meta[0], len(payload), *meta[2:])
                s.sendall(response + payload)

        with (
            tempfile.TemporaryDirectory() as tmp,
            socket.socket(socket.AF_UNIX) as listener,
            ThreadPoolExecutor(max_workers=8) as pool,
        ):
            path = str(Path(tmp) / "proxy")
            listener.bind(path)
            listener.listen(16)
            listener.settimeout(0.1)
            done = threading.Event()
            jobs = []

            def run():
                while not done.is_set():
                    try:
                        client, _ = listener.accept()
                    except TimeoutError:
                        continue
                    jobs.append(pool.submit(handle, client))

            thread = threading.Thread(target=run)
            thread.start()
            try:
                yield path
            finally:
                done.set()
                thread.join(5)
                for job in jobs:
                    job.result()

    tag = "crossed-gpu"
    with w.driver.session(
        root, report, w.p, "bad-replies", "gpu", w.names, interceptor=intercept
    ) as state:
        bad = w.invoke(root, report, "gpu", tag, state, negative=True)
        require(
            len(swaps) == 2
            and {n for n, _ in swaps}
            == {bad["programs"][k]["physical"]["nonce"] for k in bad["failed"]},
            tag,
        )
        fixed = w.invoke(
            root,
            report,
            "gpu",
            "recovered-gpu",
            state,
            target=tag,
            changed=set(bad["failed"]),
        )
        require(fixed["products"] == report["edits"]["prime"]["gpu"]["products"], tag)
        report["crossed"] = dict(
            rejected=bad, recovered=fixed, nonces=[n for n, _ in swaps]
        )
