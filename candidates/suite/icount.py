"""icount.py RECORDS CRATES ROUNDS RUSTC...: instructions (user) of whole compilations of recorded crates with one thread on one fast core, from nothing. RECORDS has a CRATE.json for each, with the command, folder and environment of the compiler (cmd, cwd, env)"""
import sys,json,os,subprocess,shutil,statistics as st
S=sys.argv[1]; crates=sys.argv[2].split(','); n=int(sys.argv[3]); R=sys.argv[4:]; T='/dev/shm/brr-icount'
def run(r,c):
    f=f'{S}/{c}.json'; j=json.load(open(f)); e={k:v for k,v in j['env'].items() if k not in('CARGO_MAKEFLAGS','MAKEFLAGS','MFLAGS')}; e['PATH']=os.environ['PATH']; e['LC_ALL']='C'; e['CG_CLIF_FORCE_GNU_AS']='1'
    shutil.rmtree(T,ignore_errors=True); os.makedirs(T+'/out'); a=list(j['cmd'][1:])
    for i,x in enumerate(a):
        if x.startswith('incremental='): a[i]='incremental='+T+'/inc'
        elif x.startswith('-Cincremental='): a[i]='-Cincremental='+T+'/inc'
        elif x=='--out-dir': a[i+1]=T+'/out'
        elif x.startswith('--jobs-frontend='): a[i]='--jobs-frontend=1'
    p=subprocess.run(['taskset','-c','2','perf','stat','-x,','-e','cpu_core/instructions/u','-o',T+'/stat',r,*a],cwd=j['cwd'],env=e,capture_output=True,text=True)
    if p.returncode: sys.exit(p.stderr[-1500:])
    return sum(int(l.split(',')[0]) for l in open(T+'/stat') if 'instructions' in l and l[0].isdigit())
for c in crates:
    v=[[] for _ in R]
    for _ in range(n):
        for i,r in enumerate(R): v[i].append(run(r,c))
    print(c,' '.join(f"{r.split('/')[-4]} {st.median(x)/1e9:.3f}G ({st.median(x)/st.median(v[0]):.4f}, spread {max(x)/min(x)-1:.2%})" for r,x in zip(R,v)),flush=True)
shutil.rmtree(T,ignore_errors=True)
