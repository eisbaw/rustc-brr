"""fold.py < perf script : one line for each different stack: count, program, outermost ... innermost, separated by ';'"""
import sys,re,collections
c=collections.Counter(); st=[]; h=None; cut=re.compile(r'\+0x[0-9a-f]+$')
def put():
    if h is not None and st: c[h+';'+';'.join(reversed(st))]+=1
for l in sys.stdin:
    if l=='\n': put(); h=None; st=[]
    elif l[0] in '\t ' and h is not None:
        f,_,d=l.strip().split(' ',1)[-1].rpartition(' ('); st.append(cut.sub('',f).replace(';',',')+('@k' if 'kernel' in d else ''))
    else: h=l.split()[0] if l.split() else '?'
put()
for s,n in c.items(): print(n,s)
