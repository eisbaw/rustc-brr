"""speed.py ROUNDS PROJECT,... SETUP... -o FILE: how fast are the programs that each setup has built? Runs the tasks of works.py in turns and notes time and processor time. SKIP leaves out tasks: a,b"""
import sys, os, re, json, time, random, resource, subprocess, tempfile, pathlib, types
import bench
works = types.ModuleType('works'); works.__file__ = str(pathlib.Path(__file__).with_name('works.py')); exec(open(works.__file__).read().split('for project in sys.argv')[0], works.__dict__)
a = sys.argv[1:]; out = a.pop(a.index('-o') + 1); a.remove('-o'); rounds, projects, setups = int(a[0]), a[1].split(','), a[2:]
env = {k: v for k, v in os.environ.items() if not k.startswith(('CARGO', 'RUST', 'UV_'))} | {'PATH': f'{bench.OFFICIAL}:' + os.environ['PATH'], 'CARGO_HOME': str(bench.B/'cargo-home')}
for n in range(rounds):
    for project in projects:
        for setup in random.sample(setups, len(setups)):
            x = bench.TARGETS/re.sub(r'\W+', '-', setup)/project/'debug'/bench.PROJECTS[project][1]
            with tempfile.TemporaryDirectory(prefix='speed') as d:
                for name, args, stdin in works.tasks(project, pathlib.Path(d)):
                    if name in os.environ.get('SKIP', '').split(','): continue
                    b, t = resource.getrusage(resource.RUSAGE_CHILDREN), time.time()
                    p = subprocess.run([x, *args], input=stdin, capture_output=True, text=True, errors='replace', cwd=d, env=env)
                    s, e = time.time() - t, resource.getrusage(resource.RUSAGE_CHILDREN)
                    r = {'project': project, 'task': name, 'setup': setup, 'round': n, 'exit': p.returncode, 'seconds': round(s, 4), 'cpu': round(e.ru_utime + e.ru_stime - b.ru_utime - b.ru_stime, 4)}
                    open(out, 'a').write(json.dumps(r) + '\n'); print(r, flush=True)
