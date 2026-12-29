"""in2.py FOLDED.zst STAGE [N]: inside one stage: inclusive (each function once a sample, only the part from the outermost function of the stage inwards) and own time, in percent of the whole build"""
import sys,collections; sys.argv0=sys.argv; import whole2 as w
p,ST=sys.argv[1:3]; top=int(sys.argv[3]) if len(sys.argv)>3 else 40
N=0; T=0; I=collections.Counter(); O=collections.Counter()
for n,s in w.load(p):
    N+=n
    if not (s[0] in('rustc','ctrl-c') or s[0].startswith(('opt cgu','rustc')) or any('rustc_' in x for x in s[1:6])): continue
    if w.stage(s[1:])!=ST: continue
    T+=n; O[s[-1]]+=n
    i=next((i for i,x in enumerate(s) if w.cls(x)==ST),0)
    for x in set(s[i:]): I[x]+=n
print(p,ST,f'{T/N:.2%}'); print('-- inclusive')
for x,v in I.most_common(top): print(f'{v/N:6.2%} {x[:150]}')
print('-- own')
for x,v in O.most_common(top//2): print(f'{v/N:6.2%} {x[:150]}')
