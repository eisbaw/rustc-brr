"""timeline.py FILE.mm_profdata [MS [EVENT]]: what the main thread of rustc does, in order: activities of at least MS ms, indented, and time in them that no smaller activity explains.
With EVENT: only the thread with this activity. Format: measureme 12 (file version 9)."""
import struct,sys,collections,bisect
b=open(sys.argv[1],'rb').read(); ms=float(sys.argv[2]) if len(sys.argv)>2 else 5; who=sys.argv[3] if len(sys.argv)>3 else 'resolve_crate'
assert b[:4]==b'MMPD' and struct.unpack('<I',b[4:8])[0]==9
s=[bytearray(),bytearray(),bytearray()]; p=8
while p<len(b): t=b[p]; z,=struct.unpack('<I',b[p+1:p+5]); s[t]+=b[p+5:p+5+z]; p+=5+z
for x in (0,2):  # addresses of strings count the header of their stream
    if bytes(s[x][:4]) in (b'MMES',b'MMSI'): s[x]=s[x][8:]
ev,data,ix=(bytes(x) for x in s)
index=dict(struct.iter_unpack('<QQ',ix)); FIRST=100_000_003
def text(i,d=0):
    if i<=100_000_000: a=index.get(i)
    else: a=i-FIRST
    if a is None or d>9: return '?'
    o=b''; 
    while data[a]!=0xFF:
        if data[a]==0xFE: o+=text(struct.unpack('<Q',data[a+1:a+9])[0],d+1).encode(); a+=9
        else:
            e=a
            while data[e]<0xFE: e+=1
            o+=data[a:e]; a=e
    return o.decode('utf8','replace')
T=collections.defaultdict(list); names={}
def name(i):
    if i not in names: names[i]=text(i).split('\x1e')[0]
    return names[i]
for k,e,t,a,c,u in struct.iter_unpack('<QQIIII',ev):
    st=a|(u&0xFFFF0000)<<16; en=c|(u&0xFFFF)<<32
    if en>=0xFFFF_FFFF_FFFE: continue
    T[t].append((st,-en,name(k),e))
th=[t for t,l in T.items() if any(en-st>1e6 and text(e).split('\x1e')[0]==who for st,men,k,e in l for en in [-men])]
assert th,'no thread has '+who
for t in th:
    l=sorted(T[t]); print(f'thread {t}, {len(l)} activities'); stack=[]; out=[]
    class N: pass
    root=N(); root.s=l[0][0]; root.e=max(-x[1] for x in l); root.n='thread'; root.c=[]; stack=[root]
    for st,men,k,e in l:
        while stack[-1].e<=st and len(stack)>1: stack.pop()
        n=N(); n.s=st; n.e=min(-men,stack[-1].e); n.n=(k,e); n.c=[]; stack[-1].c.append(n); stack.append(n)
    def show(n,d):
        small=collections.Counter(); cnt=collections.Counter(); at=n.s; gap=0; self_=0
        def flush(to):
            if small or self_:
                tot=sum(small.values())+self_
                if tot>=ms*1e6: print(f"{(to-tot)/1e9:7.3f} {tot/1e6:7.1f} {'  '*d}. "+', '.join([f'own time {self_/1e6:.1f}']*(self_>0)+[f'{k} {v/1e6:.1f} ({cnt[k]}x)' for k,v in small.most_common(4)]))
        for c in n.c:
            self_+=c.s-at; at=c.e
            if c.e-c.s>=ms*1e6:
                flush(c.s); small.clear(); cnt.clear(); self_=0
                print(f"{c.s/1e9:7.3f} {(c.e-c.s)/1e6:7.1f} {'  '*d}{text(c.n[1]).replace(chr(30),' ')[:70]}"); show(c,d+1)
            else: q=text(c.n[1]).split('\x1e')[0]; small[q]+=c.e-c.s; cnt[q]+=1
        self_+=n.e-at; flush(n.e)
    show(root,0)
