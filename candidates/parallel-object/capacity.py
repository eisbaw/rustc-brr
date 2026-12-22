"""TASK-085. Import reuse at full capacity and refusal immediately beyond it."""
import re

from run import (POLICIES, SCHEDULES, benchmark, compile_inputs, control, dependencies,
                 invoke, require, setup, sha, write)

# Pin the promised acceptance boundary independently of the worker.
LIMIT = 256
METHODS = ("is_xid_continue", "is_xid_start")
CHARS = (0x61, 0x30, 0x5F, 0xE9, 0x4E2D, 0x1F980, 0x301, 0x10FFFF)


def call(folder, tag, obj, deps, names):
    """Call every exported definition from pristine Rust through its actual link name."""
    invoke(folder, tag + "-symbols", ["nm", "--defined-only", obj])
    symbols = re.findall(r" T (\S+)", (folder / (tag + "-symbols.out")).read_text())
    require(len(symbols) == len(names), (tag, len(symbols)))
    declarations = []
    for name in names:
        symbol, = [s for s in symbols if s.endswith(name)]
        declarations.append(f'#[link_name="{symbol}"] fn {name}(c:char)->bool;')
    src = folder / (tag + ".rs")
    src.write_text(f"""
extern "Rust" {{ {" ".join(declarations)} }}
fn main() {{
    let fns: [unsafe extern "Rust" fn(char) -> bool; {len(names)}] = [{",".join(names)}];
    for f in fns {{
        for n in {list(CHARS)} {{
            let c = char::from_u32(n).unwrap();
            println!("{{}}", unsafe {{ f(c) }});
        }}
    }}
}}
""")
    lib = deps["stock" if tag == "stock" else "fork"]["path"]
    exe = folder / ("caller-" + tag)
    invoke(folder, tag + "-link", [control.RUSTC, src, "-O", "-Cpanic=abort",
                                    f"-Clink-arg={obj}", f"-Clink-arg={lib}", "-o", exe])
    invoke(folder, tag + "-call", [exe])
    output = (folder / (tag + "-call.out")).read_bytes()
    lines = output.splitlines()
    require(len(lines) == len(names) * len(CHARS) and lines[:len(CHARS)] != lines[len(CHARS):2 * len(CHARS)]
            and output == (folder / "stock-call.out").read_bytes(), f"incorrect Unicode results for {tag}")
    return sha(output)


def check_imports(folder, policy, deps, names):
    tag = policy + "-parallel"
    obj = folder / (tag + ".o")
    invoke(folder, tag + "-reloc", ["readelf", "-rW", obj])
    imports = [s.split()[-1] for s in (folder / (tag + ".out")).read_text().splitlines()
               if s.startswith("external ")]
    linked = re.findall(r"R_AARCH64_CALL26\s+\w+\s+(\S+)", (folder / (tag + "-reloc.out")).read_text())
    require(len(imports) == len(METHODS) and all(sym.endswith(method)
            for sym, method in zip(reversed(imports), METHODS)), imports)
    require(linked == imports[::-1] * (len(names) // 2), (len(linked), linked[:4], imports))
    return dict(imports=imports, calls=len(linked), execution=call(folder, tag, obj, deps, names))


def reject(folder, policy, mode):
    out = folder / f"{policy}-{mode}.o"
    invoke(folder, out.stem, [folder.parent / policy, mode, folder / f"{policy}.qin", out], expected=2)
    require(not out.exists() and (folder / (out.stem + ".err")).read_text() == "bad query input framing\n"
            and not (folder / (out.stem + ".out")).stat().st_size, f"admitted excess in {out.stem}")


def main():
    root = setup()
    deps = dependencies(root)
    report = dict(deps=deps)
    for count in (LIMIT, LIMIT + 1):
        folder = root / str(count)
        folder.mkdir()
        source = folder / "lib.rs"
        names = [f"probe_{i:03d}" for i in range(count)]
        source.write_text("".join(
            f"pub fn {name}(c:char)->bool{{unicode_xid::UnicodeXID::{METHODS[i % 2]}(c)}}\n"
            for i, name in enumerate(names)))
        row = report[count] = compile_inputs(folder, source, count, deps, imports=True)
        if count == LIMIT:
            row["stock"] = call(folder, "stock", folder / "stock.o", deps, names)
        for policy in POLICIES:
            result = row[policy]
            for mode in SCHEDULES:
                if count > LIMIT:
                    reject(folder, policy, mode)
                    result[mode] = "refused before setup"
                else:
                    proof, result[mode] = benchmark(folder, policy, mode, 0, count)
                    require(proof == result.setdefault("proof", proof), (mode, policy))
            if count == LIMIT:
                result.update(check_imports(folder, policy, deps, names))
            print(count, policy, result.get("execution", "refused before setup"), flush=True)
            write(root / "capacity.json", report)


if __name__ == "__main__":
    main()
