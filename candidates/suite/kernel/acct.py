import sys,collections
tot={'ruff':(176.5,38.1,12.26),'uv':(261.8,67.2,20.87),'rust-analyzer':(134.9,24.1,7.84)}
for p,(U,S,F) in tot.items():
    R=[l.split() for l in open(p+'.log')]; R=[(r[0],r[1],*map(float,r[2:])) for r in R]
    u=sum(r[3] for r in R); s=sum(r[4] for r in R); f=sum(r[5] for r in R)/1e6
    print(f'== {p}: rustc {len(R)} processes: user {u:.1f} kernel {s:.1f} ({s/(u+s):.1%}), {f:.2f} M faults, {s/f:.2f} us kernel per fault; all others: user {U-u:.1f} kernel {S-s:.1f}, {F-f:.2f} M faults')
    print(f'   voluntary switches {sum(r[7] for r in R)/1e6:.2f} M, others {sum(r[8] for r in R)/1e6:.2f} M; written {sum(r[10] for r in R)*512/1e9:.2f} GB; sum of peak memory {sum(r[11] for r in R)/1e6:.1f} GB; faults*4k {f*4.096:.1f} GB')
    # regression kernel = a + b*faults + c*switches + d*written
    import itertools
    X=[[1,r[5]/1e3,r[7]/1e3,r[10]*512/1e6] for r in R]; y=[r[4]*1e3 for r in R]; n=4
    A=[[sum(x[i]*x[j] for x in X) for j in range(n)]+[sum(x[i]*t for x,t in zip(X,y))] for i in range(n)]
    for i in range(n):
        q=max(range(i,n),key=lambda k:abs(A[k][i])); A[i],A[q]=A[q],A[i]
        for k in range(n):
            if k!=i:
                z=A[k][i]/A[i][i]; A[k]=[a-z*b for a,b in zip(A[k],A[i])]
    b=[A[i][n]/A[i][i] for i in range(n)]; print('   fit: %.1f ms per process, %.2f us per fault, %.2f us per voluntary switch, %.2f ms per MB written'%tuple(b), '-> s:',' '.join('%.1f'%(b[i]*sum(x[i] for x in X)/1e3) for i in range(n)))
    k=collections.Counter(); g=collections.Counter()
    for r in R: c='small <0.3 s cpu' if r[3]+r[4]<.3 else 'medium <2 s' if r[3]+r[4]<2 else 'large'; k[c]+=r[4]; g[c]+=1
    print('   kernel by size:',{c:(g[c],round(v,1)) for c,v in k.items()})
    for r in sorted(R,key=lambda r:-r[4])[:6]: print('  ',r[0],r[1],f'user {r[3]:.2f} kernel {r[4]:.2f} faults {r[5]/1e3:.0f}k switches {r[7]/1e3:.0f}k rss {r[11]/1e3:.0f} MB')
    m=sorted(R,key=lambda r:r[3]+r[4])[:len(R)//2]; print('   smaller half: mean user %.3f kernel %.3f faults %.0f rss %.0f MB'%tuple(sum(r[i] for r in m)/len(m)/(1e3 if i==11 else 1) for i in (3,4,5,11)))
