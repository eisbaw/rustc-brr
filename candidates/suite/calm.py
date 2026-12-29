"""calm.py FILE BASE NEW... : as pairs.py, but only runs that waited less than half a second for the disk; medians of each setup, not of pairs. And how many runs waited, with how long"""
import json,sys,collections,statistics as st
f,*S=sys.argv[1:]; R=collections.defaultdict(list)
for l in open(f):
    r=json.loads(l); R[r['project'],r['scenario'],r['setup'].split('+',1)[-1]].append((r['seconds'],r['stalls'][0],r['cpu']))
for p,c in dict.fromkeys((k[0],k[1]) for k in R):
    b=None
    for s in S:
        x=R.get((p,c,s))
        if not x: continue
        q=sorted(a for a,w,_ in x if w<.5); m=st.median(q) if q else float('nan'); b=b or m
        print(f"{p:14}{c:6}{s:12} calm {len(q):2} of {len(x):2}: {m:6.2f} s ({m/b:.3f})  all: {st.median(a for a,_,_ in x):6.2f}  mean wait for the disk {st.mean(w for _,w,_ in x):.2f} s  cpu {st.median(u for *_,u in x):.0f}")
