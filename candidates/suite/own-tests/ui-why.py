"""ui-why.py base.ui.log NAME.ui.log N: tests that fail only in the second log of ui.py, grouped by the first error and the first line that differs. Prints the N largest groups."""
import json, re, sys, collections
def load(n):
    r = {}
    for l in open(n, errors='replace'):
        if l.startswith('{"'):
            e = json.loads(l)
            if e['type'] == 'test' and e['event'] == 'failed': r[e['name']] = e.get('stdout') or ''
    return r
a, b = load(sys.argv[1]), load(sys.argv[2]); print('control:', *a); new = {k: v for k, v in b.items() if k not in a}
c = collections.defaultdict(list)
for k, v in new.items():
    first = re.search(r'^error: (.*)', v, re.M); f = first[1] if first else '?'
    lines = [l[1:].strip() for l in v.split('\n') if re.match(r'^[+-](?![+-])', l)]
    if 'internal compiler error' in v: f = 'ICE ' + (re.search(r'(panicked at [^\n]*\n?[^\n]*|internal compiler error: [^\n]*)', v) or [''])[0]
    c[f[:110], re.sub(r'\d+', 'N', lines[0])[:90] if lines else ''].append(k)
for (f, l), ks in sorted(c.items(), key=lambda x: -len(x[1]))[:int(sys.argv[3])]: print(len(ks), '|', f, '|', l, '|', ks[0][11:])
print(len(new), 'new', len(c), 'kinds')
