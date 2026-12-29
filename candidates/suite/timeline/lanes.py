"""lanes.py FILE.mm_profdata [MS]: for each MS ms of a compilation, how many threads do something, and what: activities by their own time, in threads. Waiting is counted apart.
Shows where a compiler does not use the cores of the machine. Format: measureme 12 (file version 9)."""
import struct,sys,collections,bisect
b=open(sys.argv[1],'rb').read(); STEP=float(sys.argv[2])*1e6 if len(sys.argv)>2 else 50e6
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
def label(i): return (names.get(('l',i)) or names.setdefault(('l',i),text(i).replace('\x1e',' ')))
for k,e,t,a,c,u in struct.iter_unpack('<QQIIII',ev):
    st=a|(u&0xFFFF0000)<<16; en=c|(u&0xFFFF)<<32
    if en>=0xFFFF_FFFF_FFFE: continue
    T[t].append((st,-en,name(k),e))
B=collections.defaultdict(collections.Counter); end=0
def add(n,a,b):
    while a<b:
        i=int(a//STEP); z=min(b,(i+1)*STEP); B[i][n]+=z-a; a=z
for t,l in T.items():
    l.sort(); st=[]  # (end, name, own time from)
    for s0,m,k,e in l:
        e0=-m; end=max(end,e0)
        while st and st[-1][0]<=s0:
            x=st.pop(); add(x[1],x[2],x[0])
            if st: st[-1][2]=x[0]
        if st: add(st[-1][1],st[-1][2],s0); e0=min(e0,st[-1][0])
        q=text(e).split('\x1e')[0]
        st.append([e0,'WAIT' if 'Blocked' in k or 'blocked' in k else q,s0])
    while st:
        x=st.pop(); add(x[1],x[2],x[0])
        if st: st[-1][2]=x[0]
print(f'{len(T)} threads, {end/1e9:.2f} s')
for i in range(int(end//STEP)+1):
    c=B[i]; w=c.pop('WAIT',0); tot=sum(c.values())
    print(f"{i*STEP/1e9:6.2f} {tot/STEP:5.1f} wait {w/STEP:4.1f} | "+', '.join(f'{k[:46]} {v/STEP:.1f}' for k,v in c.most_common(5) if v/STEP>=0.15))
