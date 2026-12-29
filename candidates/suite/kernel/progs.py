"""progs.py PROJECT BRR [CHECKOUT]: which programs of a full build cost user and kernel time and page faults, with progs.so. Not a timing"""
import sys,os,resource,subprocess,pathlib,shutil,collections
B=pathlib.Path.home()/'topics/rustbench'; P={'ruff':('ruff','ruff'),'uv':('uv','uv'),'rust-analyzer':('rust-analyzer','rust-analyzer'),'ripgrep':('ripgrep','rg')}; p,brr=sys.argv[1:3]
T=B/'targets/progs'; L=B/f'results/progs-{p}-{pathlib.Path(brr).name}.log'; shutil.rmtree(T,ignore_errors=True); L.unlink(missing_ok=True)
e={**os.environ,'CARGO_TARGET_DIR':str(T),'CARGO_HOME':str(B/'cargo-home'),'LD_PRELOAD':str(B/'tmp/kern/progs.so'),'PROGS_LOG':str(L)}
a=resource.getrusage(resource.RUSAGE_CHILDREN); r=subprocess.run([brr,'build','--offline','-q','-p',P[p][0],'--bin',P[p][1]],cwd=B/'src'/p,env=e,capture_output=True,text=True); b=resource.getrusage(resource.RUSAGE_CHILDREN)
U,K,F=b.ru_utime-a.ru_utime,b.ru_stime-a.ru_stime,(b.ru_minflt-a.ru_minflt)/1e6; print(f'== {p} {pathlib.Path(brr).name}: exit {r.returncode}, user {U:.1f} kernel {K:.1f} s, {F:.2f} M faults'); C=collections.defaultdict(lambda:[0]*7)
for l in open(L):
    n,_,*x=l.rsplit(' ',7); c=C[n]; c[0]+=1
    for i,v in enumerate(x): c[i+1]+=float(v)
for n,c in sorted(C.items(),key=lambda x:-x[1][2])[:18]: print(f'{c[0]:6} x {n[:34]:34} user {c[1]:7.2f} kernel {c[2]:6.2f} faults {c[3]/1e6:6.3f} M  switches {c[4]/1e3:6.0f} k  written {c[5]*512/1e6:6.0f} MB  mean rss {c[6]/c[0]/1024:5.0f} MB')
s=[sum(c[i] for c in C.values()) for i in range(7)]; print(f'{s[0]:6.0f} programs: user {s[1]:.1f} kernel {s[2]:.1f} faults {s[3]/1e6:.2f} M; not in any program (ends of processes, programs without the recorder): user {U-s[1]:.1f} kernel {K-s[2]:.1f} faults {F-s[3]/1e6:.2f} M'); shutil.rmtree(T,ignore_errors=True)
