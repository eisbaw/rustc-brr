"""window.py FILE FROM TO: what each thread does in a window of time (in seconds): how much of it has any activity, and which short ones, by time without what they contain."""
import struct,sys,collections,bisect
b=open(sys.argv[1],'rb').read(); A,B=float(sys.argv[2])*1e9,float(sys.argv[3])*1e9; ms=0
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

for t,l in T.items():
    l=sorted(l); own=collections.Counter(); cnt=collections.Counter(); stack=[]; cov=0; last=A
    def add(k,a,b):
        a,b=max(a,A),min(b,B)
        if b>a: own[k]+=b-a
    cur=l[0][0]
    for st,men,k,e in l+[(1<<62,-(1<<62),0,0)]:
        while stack and stack[-1][0]<=st:
            en,q=stack.pop(); add(q,cur,en); cur=max(cur,en)
        if stack: add(stack[-1][1],cur,st)
        cur=st; q=text(e).split('\x1e')[0] if e else '?'; stack.append((-men,q))
        if A<=st<B: cnt[q]+=1
    tot=sum(own.values())
    if tot: print(t,f'{tot/(B-A):.0%} busy:',', '.join(f'{k} {v/1e6:.0f} ms ({cnt[k]}x)' for k,v in own.most_common(5)))
