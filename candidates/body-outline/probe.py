"""Run a body worker directly and summarize it. Usage: probe.py WORKER OBJECT FILE..."""
import collections, os, struct, subprocess, sys, time
worker, obj, *files = sys.argv[1:]
LEAST, STRICT = os.environ.get('LEAST', '9'), os.environ.get('STRICT', '1')
fd = os.memfd_create('result'); os.ftruncate(fd, 256 << 20)
r, w = os.pipe(); os.set_inheritable(fd, True); os.set_inheritable(w, True)
t = time.time()
p = subprocess.Popen([worker, str(fd), str(w), 'probe', LEAST, STRICT, *files], close_fds=False)
os.close(w); ok = os.read(r, 1); ready = time.time() - t; rc = p.wait(); done = time.time() - t
if not ok: sys.exit(f'worker failed: {rc}')
head = os.pread(fd, 72, 0)
magic, fns, tokens, statements, ops, size = struct.unpack_from('<IIIIIxxxxQ', head)
times = struct.unpack_from('<6f', head, 32); backend = head[56:72].split(b'\0')[0].decode()
reasons = 'Ok FileRejected Signature Duplicate Syntax Types Literal Unknown Borrow Unused Index Callee Order Overflow Capacity CarryRange Attributes Small'.split()
count = collections.Counter(); code = 0; bad = []
for i in range(fns):
    f, b, name, n, o, c, at, sz = struct.unpack('<8I', os.pread(fd, 32, 72 + 32 * i))
    count[reasons[b]] += 1; code += sz
    if b not in (0, 17): bad.append((files[f].split('/')[-1], open(files[f], 'rb').read()[name:name+n].decode(), reasons[b]))
at = (72 + 32 * 65536 + 4095) & ~4095
open(obj, 'wb').write(os.pread(fd, size, at))
print(backend, dict(count), f'tokens {tokens} statements {statements} ops {ops} code {code} object {size}')
print('ms: ' + ' '.join(f'{n} {x:.1f}' for n, x in zip('read init lex front back total'.split(), times)), f'| ready {ready*1000:.1f} exited {done*1000:.1f}')
for b in bad[:6]: print('  rejected', *b)
