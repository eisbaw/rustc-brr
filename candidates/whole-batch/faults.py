"""Isolation probes and synchronized submission of actual Cargo captures."""
from array import array
from concurrent.futures import ThreadPoolExecutor
import json
import socket
import struct
import subprocess
import threading

from resident import CLIENT, Service, graph, check, require, sha
from check_instances import duplicate_roots
import tracing


def send(data, server, flags=None, failed=False):
    env = dict(check.env_for(server.path), **server.env, **(flags or {}))
    proc = subprocess.run([CLIENT], env=env, input=data, capture_output=True, timeout=60)
    if failed:
        require(proc.returncode and not proc.stdout, "accepted malformed request")
    else:
        require(proc.returncode==0,proc.stderr)
    return proc.stdout


def request(source):
    raw = b"demo" + source
    count = (len(raw)+3)//4
    return struct.pack("<4s5I",b"SRC1",6+count,len(source),4,0,0)+raw.ljust(4*count,b"\0")


def bad_nonce(root, data):
    sock = root/"fake"
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(sock))
        listener.listen()
        listener.settimeout(10)
        with subprocess.Popen([CLIENT], stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE,env=dict(check.env_for(root),
                              GPU_WHOLE_SOCKET=str(sock))) as p:
            p.stdin.write(data)
            p.stdin.close()
            peer,_ = listener.accept()
            with peer:
                header=bytearray(peer.recv(96,socket.MSG_WAITALL))
                peer.recv(len(data),socket.MSG_WAITALL)
                header[72] ^= 1
                peer.sendall(header)
            require(p.wait(timeout=10)!=0 and not p.stdout.read() and
                    b"identity mismatch" in p.stderr.read(),"forged nonce accepted")
    sock.unlink()


def oversized_switch(data):
    """Grow one real GPU7 switch beyond the fragment with full-width constants."""
    w = array("I", data)
    pc = next(i for d in range(6, 6 + 12*w[2], 12) if w[d] == 1
              for i in range(w[d+4], w[d+4]+20*w[d+5], 20) if w[i] == 34)
    w[pc+2], w[pc+4] = 32, len(w)
    for i in range(32):
        w.extend([0x50607080+i, 0x10203940, w[pc+3]])
    w[1] = len(w)
    return w.tobytes()


def wide_arguments(root):
    """Capture a real six-[u64;16] prologue that exhausts the fragment budget."""
    root.mkdir()
    src = root / "lib.rs"
    parameters = ",".join(f"_a{i}:[u64;16]" for i in range(6))
    src.write_text(f"pub fn f({parameters}){{}}")
    env = check.env_for(root, "indirect", check.capture(root))
    env.update(RUSTC_GPU_INSTANCES="1", RUSTC_GPU_WIDE="indirect")
    check.run(root, [check.RUSTC, "-O", "--edition=2021", "--crate-name=indirect",
              "-Cembed-bitcode=no", "--crate-type=lib", "--out-dir", root, src],
              env=env, reject="native fragment capacity")
    require(not list(root.glob("*.rlib")) and not (root/"reply").exists(),
            "partial publication from oversized prologue")
    return (root/"request").read_bytes()


def exercise(root, captures):
    root.mkdir()
    raw = request(b"pub fn run(n:u64)->u64 {n + 9}")
    bad_nonce(root,raw)
    invalid = request(b"pub fn run(n:u64)->u64 {unknown + n}")
    stale = bytearray(raw)
    stale[8] ^= 32
    options = dict(GPU_STACK_ONLY="1",GPU_TYPED_NO_OPT="1",GPU_SERIAL_PLAN="1")
    requests = [raw,invalid] + [(captures/n/"request").read_bytes() for n in graph.SELECTED]
    controls = [subprocess.check_output([check.WORKER],input=d,env=check.env_for(root))
                for d in requests]
    require(controls[1][:4]==b"HIR!", "missing device diagnostic")
    altered = subprocess.check_output([check.WORKER],input=requests[-1],
                                      env=dict(check.env_for(root),**options))
    require(altered != controls[-1],"flags had no effect")
    duplicate = duplicate_roots(root / "duplicate")
    too_wide = oversized_switch(requests[-1])
    indirect = wide_arguments(root / "indirect")
    result={}
    for name in ("poison","restart","memcheck","racecheck","synccheck"):
        sanitizer = name if name.endswith("check") else None
        with Service(root/name,slots=1 if name=="poison" else 2,poison=True,
                     sanitizer=sanitizer,warm=True) as server:
            # Cancel mid-submission. The service must free the slot and service later peers.
            with socket.socket(socket.AF_UNIX) as peer:
                peer.settimeout(10)
                peer.connect(server.env["GPU_WHOLE_SOCKET"])
                peer.sendall(struct.pack("<68sIQQII", server.version.encode(), len(raw), 1, 0,
                                         0, 0) + raw[:-4])
            send(duplicate, server, failed=True)
            with ThreadPoolExecutor(4) as pool:
                # Fail two real GPU7 requests alongside healthy clients.
                for malformed in (too_wide, indirect):
                    gate = threading.Barrier(2)
                    def simultaneous(data, failed):
                        gate.wait(timeout=10)
                        return send(data, server, failed=failed)
                    bad = pool.submit(simultaneous, malformed, True)
                    peer = pool.submit(simultaneous, requests[-1], False)
                    bad.result()
                    require(peer.result() == controls[-1], "capacity exhausted peer")
                tasks = [pool.submit(send,d,server) for d in requests]
                bad = pool.submit(send,stale,server,failed=True)
                bad.result()
                for task,expected in zip(tasks,controls):
                    require(task.result()==expected,"reply mixup")
            require(send(requests[-1],server,options)==altered,"worker options ignored")
            require(send(requests[-1],server)==controls[-1],"worker options leaked")
            require(send(raw,server)==controls[0],"stale result")
        log = (server.path/"stderr").read_text()
        require(len(server.rows()) == 9 and "source framing" in log and
                "incomplete resident request" in log and log.count("native fragment capacity") == 2 and
                "instance specialization rejected symbol=1 code=8" in log,
                "incorrect rejection accounting")
        result[name]=server.rows()
        if sanitizer:
            log = (server.path/"sanitizer.log").read_text()
            marker = "RACECHECK SUMMARY: 0 hazards" if name=="racecheck" else "ERROR SUMMARY: 0 errors"
            require(marker in log, log[-1000:])
    return result


def pair_burst(root, work):
    """Simultaneously submit both real inputs. No barrier in the compiler."""
    root.mkdir()
    recorder = root/"capture"
    recorder.write_text(f"""#!{__import__('sys').executable}
from pathlib import Path
import subprocess,sys
data=sys.stdin.buffer.read()
root=Path(__file__).parent
(root/str(len(data))).write_bytes(data)
result=subprocess.check_output([{str(check.WORKER)!r}],input=data)
sys.stdout.buffer.write(result)
""")
    recorder.chmod(0o700)
    env = graph.env(root/"target","disabled")
    env.update(RUSTC_GPU_WHOLE="unicode_ident,adler2",RUSTC_GPU_BACKEND=str(recorder),
               RUSTC_GPU_TYPED="1",RUSTC_GPU_OPTIMIZE="1",
               RUSTFLAGS="-Zinline-mir=yes -Zinline-mir-hint-threshold=1000 -Zinline-mir-threshold=120")
    graph.baseline.invoke(graph.corpus.build_command("driver","release"),work,env,root/"cargo")
    requests = [p.read_bytes() for p in root.iterdir() if p.name.isdigit()]
    require(len(requests)==2 and len({sha(d) for d in requests})==2,"missing registry input")
    controls = [subprocess.check_output([check.WORKER],input=d,env=check.env_for(root))
                for d in requests]
    require({graph.fingerprint(d[:-16]) for d in controls} ==
            {r.split("object=")[1].split()[0] for r in (root/"cargo.stderr").read_text().splitlines()
             if r.startswith("GPU receipt ")},"replay mismatch")
    result={}
    for mode in ("serial","live"):
        with Service(root/mode,mode=mode,trace=True,warm=True) as server:
            barrier = threading.Barrier(2)
            def run(i):
                for _ in range(12):
                    barrier.wait(timeout=30)
                    require(send(requests[i],server)==controls[i],"unstable burst")
            import time
            start = time.monotonic_ns()
            with ThreadPoolExecutor(2) as pool:
                list(pool.map(run,range(2)))
            duration = time.monotonic_ns()-start
        result[mode] = dict(trace=tracing.inspect(server,duration),rows=server.rows(),wall_ns=duration)
    return result
