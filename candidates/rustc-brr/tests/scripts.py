#!/usr/bin/env python3
"""scripts.py CARGO RUSTC: the job slots of build scripts (-Zscript-slots). Threads that wait in line, as those of rustc do, take each free slot of a jobserver, while a script only looks for one now and then, as the crate cc does.
The script has to get slots nevertheless, never more than 8 and its own one. Those that it does not use have to go back while it runs, and in the end all of them have to be back, also after a script that fails or keeps its slots.
With -Zcritical-path, a script that took at least a second in an earlier build, and that the rest of the build waits for, has its slots from the start, even if there is none at the moment."""
import array, fcntl, os, pathlib, shutil, subprocess, sys, tempfile, termios, threading, time
CARGO, RUSTC = (str(pathlib.Path(a).resolve()) for a in sys.argv[1:3]); FLAG = os.environ.get('SLOTS_FLAG', '-Zscript-slots').split(); bad = checks = 0
SCRIPT = '''use std::{env, fs, io::{Read, Write}, os::unix::fs::OpenOptionsExt, process::{exit, Command}, thread::sleep, time::Duration};
fn main() {
    let flags = env::var("CARGO_MAKEFLAGS").unwrap(); let auth = flags.split(' ').find_map(|f| f.strip_prefix("--jobserver-auth=")).unwrap();
    let (r, w) = match auth.strip_prefix("fifo:") { Some(p) => (p.to_string(), p.to_string()), None => { let (r, w) = auth.split_once(',').unwrap(); (format!("/proc/self/fd/{r}"), format!("/proc/self/fd/{w}")) } };
    let (mut r, mut w) = (fs::File::options().read(true).custom_flags(0o4000).open(r).unwrap(), fs::File::options().write(true).open(w).unwrap()); let mut got = 0; let mut b = [0];
    let kind = fs::read_to_string("kind").unwrap();
    match kind.trim() {
        // like cc: looks every 0.05 s, and gives the slot back after 0.02 s
        // ends at once
        "short" => for _ in 0..20 { sleep(Duration::from_millis(5)); if r.read(&mut b).is_ok() { got += 1; } },
        "looks" => for _ in 0..40 { sleep(Duration::from_millis(50)); if r.read(&mut b).is_ok() { got += 1; sleep(Duration::from_millis(20)); w.write_all(&b).unwrap() } },
        // gets one slot, and fails after about 6 ms
        "quick" => { while r.read(&mut b).is_err() { sleep(Duration::from_millis(1)) } let t = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().subsec_micros() as u64 % 5000; sleep(Duration::from_micros(4000 + t)); fs::write("got", "1").unwrap(); exit(1) }
        // asks for no slot
        "idle" => { fs::write("pause", "").unwrap(); sleep(Duration::from_millis(1200)) }
        // takes all that it can get within a second, and gives back all or nothing
        k => { for _ in 0..200 { sleep(Duration::from_millis(5)); if r.read(&mut b).is_ok() { got += 1 } } if k != "keeps" { w.write_all(&vec![b'|'; got]).unwrap() } }
    }
    if kind.trim() == "pauses" { fs::write("pause", "").unwrap(); sleep(Duration::from_millis(1000)); while r.read(&mut b).is_ok() { got += 1; sleep(Duration::from_millis(50)) } }
    if kind.trim() == "make" { let mut m = Command::new("make").args(["-f", "jobs.mk"]).env("MAKEFLAGS", &flags).spawn().unwrap(); if !m.wait().unwrap().success() { exit(3) } }
    fs::write("got", got.to_string()).unwrap(); if kind.trim() == "fails" { exit(1) }
}'''
with tempfile.TemporaryDirectory(dir=os.environ.get('TESTDIR')) as tmp:
    p = pathlib.Path(tmp)/'p'; (p/'src').mkdir(parents=True); (p/'src/lib.rs').write_text(''); (p/'build.rs').write_text(SCRIPT); (p/'Cargo.toml').write_text('[package]\nname = "p"\nversion = "0.1.0"\nedition = "2021"\n[workspace]\n')
    (p/'jobs.mk').write_text('all: ' + ' '.join(f'j{i}' for i in range(12)) + '\nj%:\n\t@echo + >> running; sleep 0.1; echo - >> running\n')
    env = {k: v for k, v in os.environ.items() if k not in ('MAKEFLAGS', 'CARGO_MAKEFLAGS', 'RUSTC_WRAPPER')}; env |= {'RUSTC': RUSTC, 'RUSTC_BOOTSTRAP': '1'}
    pause = []
    def build(kind, slots, line=0, flag=FLAG, args=(), at_once=False, rest=.005):
        """Builds with a jobserver of so many slots, of which so many threads take each one that is free, for REST seconds. AT_ONCE: a long script gets its slots at once, although this jobserver comes from outside. Gives the slots that the script got, those that are there afterwards, and if the build was all right."""
        if kind != 'quick': shutil.rmtree(p/'target', ignore_errors=True)  # a script that failed runs again anyway
        (p/'got').unlink(missing_ok=True); (p/'running').unlink(missing_ok=True); (p/'pause').unlink(missing_ok=True); pause.clear(); (p/'kind').write_text(kind); r, w = os.pipe(); os.write(w, b'|' * slots); stop = threading.Event()
        def take():
            while not stop.is_set(): b = os.read(r, 1); time.sleep(rest); os.write(w, b)
        def look():
            """How many slots are there 0.7 s after the script has begun its pause"""
            while not stop.is_set() and not (p/'pause').exists(): time.sleep(.01)
            time.sleep(.7); n = array.array('i', [0]); fcntl.ioctl(r, termios.FIONREAD, n); pause.append(n[0])
        t = [threading.Thread(target=take) for _ in range(line)] + [threading.Thread(target=look)] * (kind in ('pauses', 'idle')); [x.start() for x in t]
        c = subprocess.run([CARGO, *flag, 'build', '--offline', *args], cwd=p, env={**env, **({} if args else {'CARGO_MAKEFLAGS': f'-j --jobserver-fds={r},{w} --jobserver-auth={r},{w}'}), **({'__CARGO_TEST_SLOTS_AT_ONCE': '1'} if at_once else {})}, pass_fds=(r, w), capture_output=True, text=True)
        stop.set(); [x.join() for x in t]; time.sleep(.3); fcntl.fcntl(r, fcntl.F_SETFL, os.O_NONBLOCK); left = 0
        try:
            while os.read(r, 1): left += 1
        except BlockingIOError: pass
        os.close(r); os.close(w); got = p/'got'
        if not got.exists(): sys.exit(f'the script has not run: {c.stderr[-1500:]}')
        return int(got.read_text()), left, c.returncode == 0
    def check(name, good, *seen):
        global bad, checks; checks += 1
        if not good: bad += 1; print(f'WRONG {name}:', *seen)
    got, left, ok = build('looks', 3, line=12); check('a script that only looks gets slots', got >= 20 and left == 3 and ok, got, left, ok)
    got, left, ok = build('looks', 3); check('nobody else wants slots', got == 40 and left == 3 and ok, got, left, ok)
    got, left, ok = build('takes', 30); check('no more than 8 and its own', 2 <= got <= 9 and left == 30 and ok, got, left, ok)
    got, left, ok = build('takes', 4); check('all that there are', got == 5 and left == 4 and ok, got, left, ok)
    got, left, ok = build('takes', 0); check('a jobserver without free slots', got == 1 and left == 0 and ok, got, left, ok)
    got, left, ok = build('keeps', 30); check('a script that keeps its slots', got <= 9 and left == 30 and ok, got, left, ok)
    got, left, ok = build('fails', 30); check('a script that fails', got <= 9 and left == 30 and not ok, got, left, ok)
    got, left, ok = build('make', 30); now = most = 0
    for l in (p/'running').read_text().split(): now += 1 if l == '+' else -1; most = max(most, now)
    check('make', 3 <= most <= 10 and now == 0 and left == 30 and ok, most, now, left, ok)
    got, left, ok = build('pauses', 30); check('unused slots go back while the script runs, and come again', pause[0] >= 29 and got >= 12 and left == 30 and ok, pause, got, left, ok)
    # The same with times from an earlier build, in a home directory of its own
    home = pathlib.Path(tmp)/'home'; home.mkdir(); env['CARGO_HOME'] = str(home); LONGEST = [*FLAG, '-Zcritical-path']
    got, left, ok = build('takes', 0, flag=LONGEST, at_once=True); check('nothing is known about the script', got == 1 and left == 0 and ok, got, left, ok)
    got, left, ok = build('takes', 0, flag=LONGEST, at_once=True); check('a long script has its slots at once', got == min(8, os.cpu_count()) and left == 0 and ok, got, left, ok)
    got, left, ok = build('takes', 30, flag=LONGEST, at_once=True); check('they are paid back', got in (min(8, os.cpu_count()), 9) and left == 30 and ok, got, left, ok)
    got, left, ok = build('takes', 3, line=12, flag=LONGEST, at_once=True); check('they are paid back while others wait in line', got >= min(8, os.cpu_count()) and left == 3 and ok, got, left, ok)
    got, left, ok = build('fails', 30, flag=LONGEST, at_once=True); check('a long script that fails', got in (min(8, os.cpu_count()), 9) and left == 30 and not ok, got, left, ok)
    got, left, ok = build('keeps', 30, flag=LONGEST, at_once=True); check('a long script that keeps its slots', got in (min(8, os.cpu_count()), 9) and left == 30 and ok, got, left, ok)
    build('idle', 30, flag=LONGEST, at_once=True); got, left, ok = build('idle', 30, flag=LONGEST, at_once=True); check('a long script that uses no slots', pause[0] >= 29 and left == 30 and ok, pause, left, ok)
    build('pauses', 30, flag=LONGEST, at_once=True); got, left, ok = build('pauses', 30, flag=LONGEST, at_once=True); check('unused slots of a long script go back', pause[0] >= 29 and got >= 12 and left == 30 and ok, pause, got, left, ok)
    got, left, ok = build('takes', 0, flag=LONGEST); check('a long script below make', got == 1 and left == 0 and ok, got, left, ok)
    got, left, ok = build('takes', 0, at_once=True); check('without -Zcritical-path', got == 1 and left == 0 and ok, got, left, ok)
    (home/'.unit-times').unlink(); build('short', 0, flag=LONGEST, at_once=True); got, left, ok = build('short', 0, flag=LONGEST, at_once=True); check('a script that does not take long', got == 1 and left == 0 and ok, got, left, ok)
    lost = sum(build('quick', 2, line=4, rest=.0005)[1] != 2 for _ in range(200)); check('200 scripts that fail while Cargo waits in line for a slot: none is lost', not lost, lost)
    got, left, ok = build('takes', 0, args=('-j1',)); check('-j1', got == 0 and ok, got, ok)
print(f'{checks} checks, {bad} wrong'); sys.exit(bad > 0)
