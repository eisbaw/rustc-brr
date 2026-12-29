# pairs.py FILE BASE NEW...: medians of the ratios within a round, for time and processor time
import json,sys,statistics as st,collections
R=[json.loads(l) for l in open(sys.argv[1])]; base,*new=sys.argv[2:]
D=collections.defaultdict(dict)
for r in R: D[(r['project'],r['scenario'],r['round'])][r['setup'].replace('rustc-brr+','')]=r
P=list(dict.fromkeys((r['project'],r['scenario']) for r in R))
for p,s in P:
    for n in new:
        q=[(d[n],d[base]) for (a,b,_),d in D.items() if (a,b)==(p,s) and n in d and base in d]
        if not q: continue
        w=[a['seconds']/b['seconds'] for a,b in q]; c=[a['cpu']/b['cpu'] for a,b in q if a.get('cpu') and b.get('cpu')]
        print(f"{p:14}{s:6}{n:10} n={len(q)} time {st.median(w):.3f} ({min(w):.3f}-{max(w):.3f}, faster in {sum(x<1 for x in w)})  cpu {st.median(c):.3f} ({min(c):.3f}-{max(c):.3f}, less in {sum(x<1 for x in c)})  {base}: {st.median(b['seconds'] for _,b in q):.2f} s, {st.median(b['cpu'] for _,b in q):.0f} s cpu")
