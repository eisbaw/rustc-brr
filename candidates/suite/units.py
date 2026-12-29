"""units.py GRAPH.json CRATE...: compilers of a full build, and how many units become dirty after an edit in CRATE (it and all that depend on it)"""
import json,sys
g=json.load(open(sys.argv[1])); u=g['units']; comp=[i for i,x in enumerate(u) if x['mode']!='run-custom-build']
rev={}
for i,x in enumerate(u):
    for d in x['dependencies']: rev.setdefault(d['index'],set()).add(i)
print(f'full build: {len(comp)} compilers, {len(u)-len(comp)} build scripts run')
for c in sys.argv[2:]:
    s=[i for i,x in enumerate(u) if x['target']['name'].replace('-','_')==c.replace('-','_') and 'custom-build' not in x['target']['kind']]; seen=set(s)
    while s:
        for j in rev.get(s.pop(),()):
            if j not in seen: seen.add(j); s.append(j)
    print(f'edit in {c}: {sum(1 for i in seen if u[i]["mode"]!="run-custom-build")} dirty')
