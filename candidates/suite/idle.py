#!/usr/bin/env python3
"""idle.py PROJECT BRR [ROUNDS]: when are cores idle in a full build, and what runs then? Every 0.1 s: busy cores of the machine, and the cores that each process of the build uses, by crate or program.
Prints a line for each half second, and which processes were running alone or nearly so, weighted by the capacity that lay idle. One build as an example, the sums over ROUNDS."""
import sys,os,subprocess,pathlib,shutil,collections,time,re
B=pathlib.Path.home()/'topics/rustbench'; P={'ruff':('ruff','ruff'),'uv':('uv','uv'),'rust-analyzer':('rust-analyzer','rust-analyzer'),'ripgrep':('ripgrep','rg')}; p,brr=sys.argv[1:3]; n=int((sys.argv[3:] or [3])[0])
HZ=os.sysconf('SC_CLK_TCK'); N=os.cpu_count(); T=B/'targets/idle'; STEP=.1
def busy():
    x=list(map(int,open('/proc/stat').readline().split()[1:9])); return sum(x)-x[3]-x[4]
def procs(root):
    """cpu ticks of all descendants of root, with a name"""
    par,tick={},{}
    for d in os.listdir('/proc'):
        if d.isdigit():
            try: s=open(f'/proc/{d}/stat').read()
            except OSError: continue
            i=s.rindex(')'); f=s[i+2:].split(); par[int(d)]=int(f[1]); tick[int(d)]=(int(f[11])+int(f[12]),s[s.index('(')+1:i])
    out={}
    for d in tick:
        q=d
        while q in par and q!=root: q=par[q]
        if q==root and d!=root: out[d]=tick[d]
    return out
names={}
def name(d,comm):
    if (d,comm) not in names:
        try: a=open(f'/proc/{d}/cmdline').read().split('\0')
        except OSError: a=[]
        names[d,comm]=a[a.index('--crate-name')+1]+('/build' if a[a.index('--crate-name')+1].startswith('build_script') and False else '') if '--crate-name' in a and comm.startswith('rustc') else comm
        if names[d,comm]=='build_script_build' and '--crate-name' in a:
            m=[x for x in a if x.endswith('.rs')]; names[d,comm]='build script of '+(m[0].split('/')[-2] if m and '/' in m[0] else '?')
    return names[d,comm]
lost=collections.Counter(); total=0; alone=collections.Counter()
for r in range(n):
    shutil.rmtree(T,ignore_errors=True); e={**os.environ,'CARGO_TARGET_DIR':str(T),'CARGO_HOME':str(B/'cargo-home')}; names.clear()
    q=subprocess.Popen([brr,'build','--offline','-q','-p',P[p][0],'--bin',P[p][1]],cwd=B/'src'/p,env=e); t0=t=time.time(); b=busy(); old={}; L=[]
    while q.poll() is None:
        time.sleep(max(0,t+STEP-time.time())); u=time.time(); c=busy(); new=procs(q.pid); use=collections.Counter()
        for d,(k,comm) in new.items(): use[name(d,comm)]+=(k-old.get(d,(0,))[0])/HZ/(u-t)
        L.append((u-t0,u-t,(c-b)/HZ/(u-t),use)); t,b,old=u,c,new
    if q.returncode: sys.exit(f'build failed: {q.returncode}')
    end=L[-1][0]; idle=sum(max(0,N-c)*dt for _,dt,c,_ in L); total+=idle; print(f'== {p} round {r}: {end:.1f} s, {idle/end:.1f} of {N} cores idle on average')
    for _,dt,c,use in L:
        i=max(0,N-c)*dt; s=sum(v for v in use.values() if v>.05) or 1
        for x,v in use.items():
            if v>.05: lost[x]+=i*v/s
        if c<N/2: alone[' + '.join(x for x,v in use.most_common(3) if v>.15) or 'nothing']+=dt
    if r==0:
        for k in range(0,len(L),5):
            g=L[k:k+5]; use=collections.Counter()
            for *_,x in g: use.update(x)
            print(f'{g[0][0]-STEP:5.1f} s {sum(c for _,_,c,_ in g)/len(g):5.1f} busy  '+', '.join(f'{x} {v/len(g):.1f}' for x,v in use.most_common(6) if v/len(g)>.1))
print(f'-- idle capacity {total/n:.0f} core seconds a build, shared among what ran then:',', '.join(f'{x} {v/n:.1f}' for x,v in lost.most_common(25)))
print('-- less than half of the cores busy, seconds a build:',', '.join(f'{x} {v/n:.2f}' for x,v in alone.most_common(25))); shutil.rmtree(T,ignore_errors=True)
