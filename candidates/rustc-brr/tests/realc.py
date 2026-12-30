#!/usr/bin/env python3
"""realc.py OUT: real C libraries, built by their own build scripts through brr: jemalloc (configure and make), aws-lc, zstd, ring and blake3. A program that uses each has to
run, with and without our front end for the C compiler. Needs their sources in CARGO_HOME (nothing is downloaded), and says at the end which of them it has not found.
     (env: LIMIT, seconds until a build counts as hanging, 600)"""
import os, pathlib, subprocess, sys, tempfile, time
OUT = pathlib.Path(sys.argv[1]).resolve(); bad = checks = 0; missing = []; LIMIT = int(os.environ.get('LIMIT', 600))
CRATES = {  # name: version, a line of Rust that uses it, what that prints
    'tikv-jemalloc-sys': ('0.7', 'unsafe { let p = tikv_jemalloc_sys::malloc(100); *(p as *mut u8) = 7; print!("{} ", *(p as *mut u8) as usize + tikv_jemalloc_sys::malloc_usable_size(p)); tikv_jemalloc_sys::free(p) }', '119 '),
    'zstd-sys': ('2', 'unsafe { let (a, mut b) = ([5u8; 1000], [0u8; 2000]); let n = zstd_sys::ZSTD_compress(b.as_mut_ptr().cast(), 2000, a.as_ptr().cast(), 1000, 3); let mut c = [0u8; 1000]; print!("{} ", zstd_sys::ZSTD_decompress(c.as_mut_ptr().cast(), 1000, b.as_ptr().cast(), n)); assert!(a == c && n < 100) }', '1000 '),
    'ring': ('0.17', 'print!("{:02x} ", ring::digest::digest(&ring::digest::SHA256, b"abc").as_ref()[0]);', 'ba '),
    'blake3': ('1.8', 'print!("{} ", &blake3::hash(b"abc").to_hex()[..4]);', '6437 '),
    'aws-lc-sys': ('0.47', 'unsafe { let mut o = [0u8; 32]; aws_lc_sys::SHA256(b"abc".as_ptr(), 3, o.as_mut_ptr()); print!("{:02x} ", o[31]) }', 'ad ')}
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    for name, (version, line, wanted) in CRATES.items():
        p = pathlib.Path(tmp)/name; (p/'src').mkdir(parents=True); (p/'src/main.rs').write_text(f'fn main() {{ {line} }}\n')
        (p/'Cargo.toml').write_text(f'[package]\nname = "p"\nversion = "0.1.0"\nedition = "2024"\n[dependencies]\n{name} = "{version}"\n[workspace]\n')
        for front in (True, False):
            env = {k: v for k, v in os.environ.items() if not k.startswith(('CC', 'CXX', 'HOST_C', 'BRR_', 'CARGO_PROFILE'))} | ({} if front else {'BRR_CC_DIR': ''}); t = time.time()
            c = subprocess.Popen([OUT/'brr', 'run', '--offline', '-q', '--target-dir', p/f'target{front}'], cwd=p, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
            try: said, errors = c.communicate(timeout=LIMIT)
            except subprocess.TimeoutExpired: os.killpg(c.pid, 9); c.wait(); said, errors = '', f'it hangs: no end after {LIMIT} s'
            if 'perhaps a crate was updated' in errors or 'no matching package' in errors or 'without the offline flag' in errors: missing.append(f'{name} {version}'); break
            checks += 1
            if c.returncode or said != wanted: bad += 1; print(f'WRONG {name}{"" if front else ", front end off"}: exit {c.returncode}, {said!r} and not {wanted!r}\n{errors[-900:]}')
            else: print(f'ok    {name}{"" if front else ", front end off"}: {time.time() - t:.1f} s')
print(f'{checks} checks, {bad} wrong' + (f'; sources not found: {", ".join(missing)}' if missing else '')); sys.exit(bad > 0)
