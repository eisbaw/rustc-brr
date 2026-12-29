import sys,re,collections
A=collections.Counter(); R=collections.Counter(); cur=None
for l in open(sys.argv[1]):
    m=re.match(r'([0-9a-f]+)-([0-9a-f]+) (\S+) \S+ \S+ \S+\s*(.*)',l)
    if m:
        s=int(m[2],16)-int(m[1],16); p=m[4]
        cur='driver library, written (relocations, data)' if 'rustc_driver' in p and 'w' in m[3] or 'rustc_driver' in p and m[3].startswith('r--p') else 'driver library, code' if 'rustc_driver' in p else 'other libraries and files: '+(re.sub(r'.*\.(\w+)$',r'.\1',p.split('/')[-1])[:12]) if p.startswith('/') else p if p else 'stacks or small' if s<=16<<20 and False else 'anonymous'
        big=s
    elif l.startswith('Anonymous:'): A[cur]+=int(l.split()[1])
    elif l.startswith('Rss:'): R[cur]+=int(l.split()[1])
print(sys.argv[1],f'rss {sum(R.values())/1024:.0f} MB, own pages {sum(A.values())/1024:.1f} MB'); [print(f'   {R[k]/1024:7.1f} MB in memory, {A[k]/1024:7.1f} MB own  {k}') for k in sorted(R,key=lambda k:-A[k]-R[k]/1e3)[:9]]
