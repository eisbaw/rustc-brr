"""Verify runtime provenance of the trusted GX10 compiler benchmark executable."""

import hashlib
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory


ALLOCATORS = ("alloc", "alloc_zeroed", "dealloc", "realloc")
BINDING = re.compile(
    r"binding file (.+?) \[0\] to (.+?) \[0\]: (?:normal|protected) symbol "
    r"[`']([^']+)'(?: \[([^\]]+)\])?"
)


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def identity(path):
    real = path.resolve(strict=True)
    return dict(
        path=str(real),
        bytes=real.stat().st_size,
        sha256=hashlib.sha256(real.read_bytes()).hexdigest(),
    )


def observe(exe, symbols, log, *, override=None):
    # No inherited loader settings, Cargo working directory or search paths.
    env = dict(LC_ALL="C", LD_DEBUG="libs,bindings", LD_BIND_NOW="1")
    if override is not None:
        env["LD_LIBRARY_PATH"] = str(override)
    with TemporaryDirectory(prefix="gx10-runtime-", dir="/tmp") as cwd:
        run = subprocess.run(
            [exe, "a"],
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=15,
        )
    lines = run.stderr.decode(errors="replace").splitlines()
    excerpt = [
        line
        for line in lines
        if "calling init:" in line or f"binding file {exe} " in line or "error" in line
    ]
    log.write_text("\n".join(excerpt) + "\n")
    require(
        run.returncode == 0 and run.stdout == b"2\n",
        ("runtime probe failed", log, run.returncode, run.stdout, lines[-5:]),
    )
    libraries, imports = {}, {}
    for line in excerpt:
        if "calling init:" in line:
            path = line.split("calling init:", 1)[1].strip()
            require(Path(path).is_absolute(), ("relative runtime path", path))
            libraries[path] = identity(Path(path))
        binding = BINDING.search(line)
        if binding and binding[1] == str(exe):
            provider, symbol, version = binding.group(2, 3, 4)
            detail = dict(provider=provider, version=version)
            require(
                imports.setdefault(symbol, detail) == detail,
                ("conflicting binding", symbol),
            )
    if not symbols:
        require(
            not any(Path(p).name.startswith("libstd-") for p in libraries),
            "unexpected shared std",
        )
        return dict(libraries=libraries, imports=imports, log=str(log))
    require(
        symbols <= imports.keys(),
        ("missing allocator bindings", log, symbols - imports.keys()),
    )
    providers = {imports[s]["provider"] for s in symbols}
    require(
        len(providers) == 1 and providers <= libraries.keys(),
        ("allocator provider mismatch", log, providers),
    )
    (provider,) = providers
    return dict(
        std=libraries[provider],
        loaded_as=provider,
        libraries=libraries,
        imports=imports,
        log=str(log),
        stdout=run.stdout.decode(),
    )


class WrongStd(RuntimeError):
    pass


def check_std(observation, expected):
    if observation["std"] != expected:
        raise WrongStd(("wrong std", observation["std"], expected))


def verify(
    exe: Path, std: Path, loader: Path, scratch: Path, allocators: dict[str, str]
) -> dict:
    exe = exe.resolve(strict=True)
    scratch = scratch.resolve()
    scratch.mkdir(parents=True, exist_ok=True)
    symbols = set(allocators.values())
    require(
        not allocators
        or len(allocators) == len(symbols) == 4
        and all(
            any(
                k.endswith("___rdl_" + op) and v.endswith("___rust_" + op)
                for k, v in allocators.items()
            )
            for op in ALLOCATORS
        ),
        ("unexpected allocator map", allocators),
    )
    headers = subprocess.check_output(
        ["readelf", "-lW", exe],
        text=True,
        timeout=10,
    )
    interpreters = re.findall(r"\[Requesting program interpreter: ([^\]]+)\]", headers)
    pinned_loader, pinned_std = identity(loader), identity(std)
    require(
        len(interpreters) == 1
        and Path(interpreters[0]).is_absolute()
        and identity(Path(interpreters[0])) == pinned_loader,
        ("ELF interpreter", interpreters),
    )
    result = observe(exe, symbols, scratch / "loader-clean.log")
    dyn = subprocess.check_output(
        ["readelf", "--dyn-syms", "-W", exe], text=True, timeout=10
    )
    strong = {
        parts[7].split("@")[0]
        for line in dyn.splitlines()
        if len(parts := line.split()) >= 8
        and parts[4] == "GLOBAL"
        and parts[6] == "UND"
    }
    require(
        strong
        and all(
            k in result["imports"]
            and result["imports"][k]["provider"] in result["libraries"]
            for k in strong
        ),
        ("strong imports", strong - result["imports"].keys()),
    )
    result["required"] = sorted(strong)
    require(
        pinned_loader in result["libraries"].values(), "missing loader in init trace"
    )
    result.update(
        interpreter=interpreters[0], loader=pinned_loader, allocators=allocators
    )
    if not allocators:
        return result
    check_std(result, pinned_std)
    with TemporaryDirectory(prefix="substitute-", dir=scratch) as directory:
        copy = Path(directory) / Path(result["loaded_as"]).name
        shutil.copyfile(std, copy)
        with copy.open("ab") as stream:
            stream.write(b"\0")
        altered = identity(copy)
        require(altered["sha256"] != pinned_std["sha256"], "unchanged substitute")
        wrong = observe(
            exe, symbols, scratch / "loader-substituted.log", override=copy.parent
        )
        require(
            wrong["std"] == altered,
            ("loader did not select the substitute", wrong["loaded_as"]),
        )
        try:
            check_std(wrong, pinned_std)
        except WrongStd:
            result["rejected"] = dict(reason="wrong std", std=altered, log=wrong["log"])
        else:
            raise RuntimeError("substituted std accepted")
    return result
