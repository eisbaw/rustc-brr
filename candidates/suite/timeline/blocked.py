"""blocked.py FILE.mm_profdata: how long threads wait for a query that another thread computes, by query. A waiting thread takes the place of one that could work.
Reads only what it needs, so it is much faster than timeline.py. Format: measureme 12 (file version 9)."""
import struct,sys,collections
b=open(sys.argv[1],'rb').read(); assert b[:4]==b'MMPD' and struct.unpack('<I',b[4:8])[0]==9
s=[bytearray(),bytearray(),bytearray()]; p=8
while p<len(b): t=b[p]; z,=struct.unpack('<I',b[p+1:p+5]); s[t]+=b[p+5:p+5+z]; p+=5+z
for x in (0,2):
    if bytes(s[x][:4]) in (b'MMES',b'MMSI'): s[x]=s[x][8:]
ev,data,ix=(bytes(x) for x in s); index=dict(struct.iter_unpack('<QQ',ix)); FIRST=100_000_003
def text(i,d=0):
    a=index.get(i) if i<=100_000_000 else i-FIRST
    if a is None or d>9: return '?'
    o=b''
    while data[a]!=0xFF:
        if data[a]==0xFE: o+=text(struct.unpack('<Q',data[a+1:a+9])[0],d+1).encode(); a+=9
        else:
            e=a
            while data[e]<0xFE: e+=1
            o+=data[a:e]; a=e
    return o.decode('utf8','replace')
kinds={}; W=collections.defaultdict(list); last=0
for k,e,t,a,c,u in struct.iter_unpack('<QQIIII',ev):
    n=kinds.get(k)
    if n is None: n=kinds[k]=text(k)
    if n=='QueryBlocked':
        st=a|(u&0xFFFF0000)<<16; en=c|(u&0xFFFF)<<32; W[text(e).split('\x1e')[0]].append((st,en,t))
print({k for k in kinds.values()}); tot=sum(en-st for v in W.values() for st,en,_ in v); print(f'waiting for queries: {tot/1e9:.2f} thread seconds')
for q,v in sorted(W.items(),key=lambda x:-sum(en-st for st,en,_ in x[1]))[:16]: print(f'{sum(en-st for st,en,_ in v)/1e6:8.1f} ms {len(v):6}x {len({t for *_,t in v})} threads, from {min(x[0] for x in v)/1e9:.2f} to {max(x[1] for x in v)/1e9:.2f}  {q}')
