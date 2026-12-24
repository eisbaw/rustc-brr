"""no_wait.py PROJECT,... SETUP ROUNDS OUT: what would a full build gain if no Rust crate had to wait for the scripts that compile C libraries?
Upper bound: the libraries are there from an earlier build (as overrides of the scripts), and the same scripts run next to the build, under one job server. The time ends when both have ended."""
import json, os, pathlib, random, re, shutil, subprocess, sys, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent/"suite")); import bench
LIBS = ["tikv-jemalloc-sys", "aws-lc-sys", "zstd-sys"]; E = bench.B/"tmp/emu"
def prepare(t):
    """Copies the libraries out of an existing build of T, and writes the overrides."""
    d = E/t.p; shutil.rmtree(d, ignore_errors=True); d.mkdir(parents=True); text = ""; found = []
    for n in LIBS:
        for run in (t.target/"debug/build"/n).glob("*/run/stdout"):
            old = run.parent.parent/"out"; new = d/n; shutil.copytree(old, new, symlinks=True); found.append(n); lists = {}; plain = {}
            m = next(p for p in t.inputs()[2:] if p.name.startswith(n)); links = re.search(r"^links = \"(.*)\"", (m/"Cargo.toml").read_text(), re.M)[1]
            for l in run.read_text().replace(str(old), str(new)).splitlines():
                x = re.match(r"cargo::?(?:metadata=)?([^=]+)=(.*)", l)
                if not x or x[1].startswith(("rerun", "warning", "rustc-check-cfg")): continue
                if x[1] in ("rustc-link-lib", "rustc-link-search", "rustc-cfg", "rustc-link-arg"): lists.setdefault(x[1], []).append(x[2])
                elif x[1] == "rustc-env": k, v = x[2].split("=", 1); plain["rustc-env." + k] = v
                else: plain[x[1]] = x[2]
            text += f"[target.aarch64-unknown-linux-gnu.{links}]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in lists.items()) + "".join(f"{k} = {json.dumps(v)}\n" for k, v in plain.items())
    (d/"config.toml").write_text(text); return d/"config.toml", found
def run(t, emulated, config, libs):
    t.restore(); c = E/t.p/"scripts"; [shutil.rmtree(x, ignore_errors=True) for x in (t.target, c)]; bench.warm(*t.inputs(), E/t.p); os.sync()
    if not emulated: return t.cargo("build", t.target)
    q = " ".join(t.args); line = t.env.get("BENCH_CARGO", "cargo") + " build --offline -q " + q
    (E/t.p/"Makefile").write_text(f"all: a b\na:\n\t+CARGO_TARGET_DIR={t.target} {line} --config {config} -p {t.package} --bin {t.program}\nb:\n\t+CARGO_TARGET_DIR={c} {line} " + " ".join("-p " + n for n in libs) + "\n")
    p = bench.stalled(); u = bench.cpu(); s = time.time(); r = subprocess.run(["make", "-j20", "-s", "-f", str(E/t.p/"Makefile")], cwd=t.dir, env=t.env, capture_output=True, text=True); w = time.time() - s
    assert r.returncode == 0, r.stderr[-3000:]; t.cpu = bench.cpu() - u; t.stalls = [round(y - x, 2) for x, y in zip(p, bench.stalled())]; t.proven(); return w
import ctypes; assert ctypes.CDLL(None).prctl(41, 1, 0, 0, 0) == 0  # no huge pages: they cost more than they give while the memory is fragmented
T = {}; G = bench.Gpu()
for p in sys.argv[1].split(","): t = bench.Tree(p, sys.argv[2]); (t.target/"debug/build").exists() or t.do("clean"); T[p] = (t, *prepare(t)); print(p, T[p][2], flush=True)
for i in range(int(sys.argv[3])):
    for p, (t, config, libs) in T.items():
        for e in random.sample([False, True], 2):
            for k in range(4):
                G.wait("idle"); s0 = time.time(); w = run(t, e, config, libs); load = G.mean(time.time() - w, time.time()); slow = G.latency()
                if G.state(50 if load is None else load, slow) == "idle": break
                print("  repeated: GPU", load, "%, memory", slow, "ns,", f"{w:.2f} s", flush=True)
            print(p, "emulated" if e else "normal", f"{w:.2f} s, GPU {load:.0f} %, {t.cpu:.0f} s of processor time, waits {t.stalls}", flush=True); open(sys.argv[4], "a").write(json.dumps({"project": p, "emulated": e, "seconds": w, "cpu": t.cpu, "stalls": t.stalls}) + "\n")
