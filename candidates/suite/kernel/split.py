"""split.py PROJECT...: user and kernel time of a full build with the newest version, page faults; not a timing, only the shares"""
import sys,os,resource,subprocess,pathlib,shutil,time
B=pathlib.Path.home()/'topics/rustbench'; sys.path.insert(0,str(B))
P={'ruff':('ruff','ruff'),'uv':('uv','uv'),'rust-analyzer':('rust-analyzer','rust-analyzer'),'ripgrep':('ripgrep','rg')}
T=B/'targets/split'
for p in sys.argv[1:]:
    shutil.rmtree(T,ignore_errors=True)
    e={**os.environ,'CARGO_TARGET_DIR':str(T),'CARGO_HOME':str(B/'cargo-home')}
    a=resource.getrusage(resource.RUSAGE_CHILDREN); t=time.time()
    r=subprocess.run(['nice',str(B/'brr-night/brr'),'build','--offline','-q','-p',P[p][0],'--bin',P[p][1]],cwd=B/'work/split'/p if (B/'work/split'/p).exists() else B/'src'/p,env=e,capture_output=True,text=True)
    b=resource.getrusage(resource.RUSAGE_CHILDREN); w=time.time()-t
    print(p,r.returncode,r.stderr[-300:] if r.returncode else '',f'{w:.1f} s, user {b.ru_utime-a.ru_utime:.1f} kernel {b.ru_stime-a.ru_stime:.1f} ({(b.ru_stime-a.ru_stime)/(b.ru_utime-a.ru_utime+b.ru_stime-a.ru_stime):.1%}), {(b.ru_minflt-a.ru_minflt)/1e6:.2f} M faults',flush=True)
shutil.rmtree(T,ignore_errors=True)
