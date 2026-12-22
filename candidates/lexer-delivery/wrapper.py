#!/usr/bin/env python3
"""RUSTC_WRAPPER for the pinned typed and resolved lexer experiments."""
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import time

CLOCK = time.monotonic_ns
SWAPS = ("stale-native", "stale-metadata", "stale-embedded")
# From rustc_lexer 0.1.0, Token through Base inclusive. The ordinal decoder
# assumes this exact layout and no executable declarations in that span.
DECLARATIONS = "f0659c5d686db8d37d2a30b9d4bbe1ffe9491eebce62231f9df3f9ab82f9154d"


def require(ok, why):
    if not ok:
        raise RuntimeError(why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def adapter_source(source, entry, callback=None):
    declarations = source[source.index("pub struct Token {"):source.index("impl Token {")]
    require(sha(declarations.encode()) == DECLARATIONS, "unexpected Rust token declarations")
    home = Path(__file__).resolve().parent
    if callback:
        signature = "fn tokenize(mut input: &str) -> impl Iterator<Item = Token> + '_ {"
        template = (home.parent / "iterator-cargo/adapter.rs").read_text().replace("GPU_NEXT", callback)
    else:
        signature = "fn first_token(input: &str) -> Token {"
        template = (home / "adapter.rs").read_text()
    visibility, = re.findall(r"^(pub(?:\(crate\))?) " + re.escape(signature) + "$", source, re.MULTILINE)
    return (declarations + (home / "decode.rs").read_text()
            + template.replace("GPU_ENTRY", entry).replace("VISIBILITY", visibility))


class CommandFailed(RuntimeError):
    """Keep the original compiler diagnostics available to the Cargo client."""
    def __init__(self, tag, proc, folder):
        super().__init__(f"{tag} failed ({proc.returncode}) in {folder}")
        self.diagnostics = proc.stderr


def command(folder, receipt, tag, argv, extra=None, *, driver=None):
    """Retain the precise invocation and time even for a rejected request."""
    cmd = list(map(str, argv))
    receipt["commands"][tag] = cmd
    if extra:
        receipt["env"][tag] = extra
    begin = CLOCK()
    if driver is not None:
        proc = driver.invoke(folder, receipt, tag, cmd, extra)
    else:
        proc = subprocess.run(cmd, env={**os.environ, **(extra or {})}, capture_output=True,
                              close_fds=False, timeout=60)
    end = CLOCK()
    receipt[tag + "_ns"] = end - begin
    if tag == "worker":
        receipt.update(worker_begin_ns=begin, worker_end_ns=end)
    (folder / (tag + ".err")).write_bytes(proc.stderr)
    (folder / (tag + ".out")).write_bytes(proc.stdout)
    if proc.returncode:
        failure = CommandFailed(tag, proc, folder)
        if tag == "worker" and proc.returncode == 1 and proc.stdout:
            terminal = json.loads(proc.stdout)
            code = terminal["error"]
            label = "E0499" if code == 499 else f"error {code}"
            failure.diagnostics += (f"native compiler {label} at owner {terminal['owner']}, "
                                    f"site {terminal['at']}\n").encode()
        if driver is None:
            sys.stderr.buffer.write(failure.diagnostics)
        raise failure
    return proc


def projection_env(config, qin):
    env = dict(RUSTC_GPU_QUERY_INPUT=str(qin), RUSTC_GPU_QUERY_IMPORT="unicode_xid",
               RUSTC_GPU_SOURCE_ABI=config["pin"])
    if "declarations" in config:
        trailer = bytes.fromhex(config["declarations"])
        require(config.get("iterator") and len(trailer) == 32 and trailer.startswith(b"ICD1"),
                "invalid iterator declarations")
        env.update(RUSTC_GPU_QUERY_DECLS="1", RUSTC_GPU_QUERY_CANONICAL="1")
    else:
        env.update(RUSTC_GPU_QUERY_JOINT="1", RUSTC_GPU_QUERY_FAST="1")
    return env


def project(folder, config, args, receipt):
    # Keep Cargo's input, dependency flags and target profile. The guarded
    # exporter must stop before any metadata or object is produced.
    projection = folder / "projection"
    projection.mkdir()
    flags = list(args)
    flags[flags.index("--out-dir") + 1] = projection
    emit, = [a for a in args if a.startswith("--emit=")]
    require(set(emit[7:].split(",")) == {"dep-info", "metadata", "link"}, emit)
    flags[flags.index(emit)] = "--emit=metadata"
    driver = config.get("driver")
    qin = driver.image if driver is not None else folder / "input.qin"
    require(not qin.exists(), f"existing projection {qin}")
    extra = projection_env(config, qin)
    fault = config.get("fault")
    if fault in ("host", "mir", "loan", "thir", "mono"):
        extra["RUSTC_GPU_QUERY_FAULT"] = fault
    command(folder, receipt, "pack", [config["fork"], *flags, "--sysroot", config["sysroot"]], extra, driver=driver)
    require("RUSTC_GPU_QUERY_FAULT" not in extra, "provider fault did not reject request")
    require(not any(projection.iterdir()), "unexpected host output from guarded fork")
    image = qin.read_bytes()
    if "declarations" in config:
        require(image.startswith(b"QIN4"), "missing resolved QIN4")
        receipt["declarations"] = config["declarations"]
        trailer = bytes.fromhex(config["declarations"])
        with qin.open("ab") as f:
            f.write(trailer)
        image += trailer
    else:
        require(image.startswith(b"QIN5"), "missing QIN5")
    receipt["image_sha256"] = sha(image)
    return qin


def compile_native(folder, config, qin, receipt):
    low, high, svh = config["xid"]
    nonce = secrets.token_hex(16)
    entry = ("gpu_tokenize_" if config.get("iterator") else "gpu_first_token_") + nonce
    if config.get("iterator"):
        receipt["callback"] = "gpu_iterator_next_" + nonce
    count = 29 if config.get("iterator") else 27
    obj = folder / "output.o"
    receipt.update(nonce=nonce, entry=entry, member=obj.name)
    proc = command(folder, receipt, "worker", [config["worker"], qin, obj, 1],
                   dict(LEXER_NONCE=nonce, LEXER_XID_LOW=str(low),
                        LEXER_XID_HIGH=str(high), LEXER_XID_SVH=svh), driver=config.get("driver"))
    result = json.loads(proc.stdout)
    require(result["error"] == 0 and result["upload_bytes"] == qin.stat().st_size
            and result["output_bytes"] == obj.stat().st_size and len(result["samples_us"]) == 1
            and len(set(result["bodies"])) == count, result)
    if config.get("fault") == "crossed":
        shutil.copyfile(Path(config["stale"]) / obj.name, obj)
    native = obj.read_bytes()
    require(native.startswith(b"\x7fELF\x02\x01") and native[16:20] == b"\x01\0\xb7\0",
            "expected AArch64 relocatable ELF")
    symbols = command(folder, receipt, "worker-symbols", ["nm", "-g", obj]).stdout.decode().splitlines()
    exports = [line.split()[-1] for line in symbols if " T " in line]
    require(entry in exports and receipt.get("callback", entry) in exports
            and len(set(exports)) == len(exports) == count, ("wrong native response", symbols))
    require(config.get("fault") != "crossed", "response substitution went undetected")
    receipt["native_sha256"] = sha(native)
    return obj, native


def bind_archive(folder, config, receipt, obj, native, rlib, rmeta):
    """Challenge the same staged bytes we validate before publishing to Cargo."""
    metadata = rmeta.read_bytes()
    receipt["metadata_sha256"] = sha(metadata)
    require(receipt["entry"].encode() in metadata, "missing native entry in Rust metadata")
    if "callback" in receipt:
        require(receipt["callback"].encode() in metadata, "missing iterator callback in Rust metadata")
    if config.get("fault") == "stale-native":
        obj = Path(config["stale"]) / obj.name
    if config.get("fault") == "stale-metadata":
        old, = (Path(config["stale"]) / "stage").glob("lib*.rmeta")
        shutil.copyfile(old, rmeta)
    members = [obj]
    if config.get("fault") == "stale-embedded":
        old, = (Path(config["stale"]) / "stage").glob("lib*.rlib")
        previous = command(folder, receipt, "previous", ["ar", "p", old, "lib.rmeta"])
        replacement = folder / "lib.rmeta"
        replacement.write_bytes(previous.stdout)
        members.append(replacement)
    command(folder, receipt, "archive", ["ar", "rcs", rlib, *members])
    member = command(folder, receipt, "extract", ["ar", "p", rlib, obj.name]).stdout
    require(member == native, "stale-native archive member differs from worker reply")
    require(rmeta.read_bytes() == metadata, "stale-metadata differs from adapter output")
    # The pinned encoder packages the exact rmeta payload in an ELF section.
    # Verify the member a consumer of the archive will actually read.
    command(folder, receipt, "embedded", ["ar", "p", rlib, "lib.rmeta"])
    payload = folder / "embedded.rmeta"
    command(folder, receipt, "section", ["objcopy", "--dump-section", f".rmeta={payload}",
                                         folder / "embedded.out", folder / "checked.o"])
    require(payload.read_bytes() == metadata, "stale-embedded metadata differs from adapter output")
    require(config.get("fault") not in SWAPS,
            "stale control did not change artifact")


def deliver(folder, config, args, receipt):
    lib = Path(config["lib"])
    src, = [arg for arg in args if arg.endswith(".rs")]
    require(Path(src).resolve() == lib.resolve(), f"unexpected lexer input {src}")
    dep, = [Path(arg.split("=", 1)[1]).with_suffix(".rmeta")
            for arg in args if arg.startswith("unicode_xid=")]
    require(dep.name == config["dep"]["file"] and sha(dep.read_bytes()) == config["dep"]["hash"],
            f"unexpected unicode-xid dependency {dep}")
    sources = [lib, lib.with_name("cursor.rs"), lib.with_name("unescape.rs")]
    original = {p: p.read_bytes() for p in sources}
    qin = project(folder, config, args, receipt)
    obj, native = compile_native(folder, config, qin, receipt)
    adapter = folder / "adapter.rs"
    adapter.write_text(adapter_source(original[lib].decode(), receipt["entry"], receipt.get("callback")))
    stage = folder / "stage"
    stage.mkdir()
    flags = list(args)
    flags[flags.index(src)] = adapter
    out = Path(args[args.index("--out-dir") + 1])
    flags[flags.index("--out-dir") + 1] = stage
    encoded = command(folder, receipt, "encode", [config["stock"], *flags], driver=config.get("driver"))
    rmeta, = stage.glob("lib*.rmeta")
    rlib, = stage.glob("lib*.rlib")
    deps, = stage.glob("*.d")
    bind_archive(folder, config, receipt, obj, native, rlib, rmeta)
    require(all(p.read_bytes() == data for p, data in original.items()), "source changed during build")
    # Cargo tracks the original non-test modules across edits. The generated
    # adapter belongs to this attempt and must never become a source input.
    files = [str(p).replace(" ", "\\ ") for p in sources]
    targets = [out / p.name for p in (deps, rlib, rmeta)]
    deps.write_text("".join(f"{p}: {' '.join(files)}\n\n" for p in targets)
                    + "".join(f"{p}:\n" for p in files))
    receipt.update(rlib=str(out / rlib.name), rmeta=str(out / rmeta.name),
                   archive_sha256=sha(rlib.read_bytes()))
    for path in (rlib, rmeta, deps):
        shutil.copyfile(path, out / path.name)
    receipt["published_ns"] = CLOCK()
    # Delay Cargo's artifact notifications until all checked files exist.
    return encoded.stderr.replace(os.fsencode(stage), os.fsencode(out))


def main(stock, *args):
    begin = CLOCK()
    folder = Path(os.environ["DELIVERY_ATTEMPT"])
    config = json.loads((folder / "config.json").read_text())
    require(stock == config["stock"], f"unexpected compiler {stock}")
    if "--crate-name" not in args or "--out-dir" not in args:
        os.execv(stock, [stock, *args])
    name = args[args.index("--crate-name") + 1]
    with (folder / f"{name}.dispatch").open("x") as log:
        json.dump(dict(cwd=os.getcwd(), command=[stock, *args], begin_ns=begin), log)
    if name != "rustc_lexer":
        os.execv(stock, [stock, *args])
    receipt = dict(commands={}, env={}, published=False)
    try:
        sys.stderr.buffer.write(deliver(folder, config, args, receipt))
        receipt["published"] = True
    finally:
        receipt["total_ns"] = CLOCK() - begin
        (folder / "receipt.json").write_text(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main(*sys.argv[1:])
