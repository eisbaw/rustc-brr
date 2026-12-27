"""emu.py RUSTC ROUNDS [flags]: one edit in a function of ruff_linter, compiled by the same compiler without and with
an emulation, in turns: -Zincremental-forward, or with MODE=items what RBRR_ITEMS switches on. Every run starts from the same incremental folder, since the emulation does not write
the nodes that it keeps. Compares the outputs of both."""
import re,subprocess,shlex,os,sys,glob,time,hashlib,shutil,statistics as st
S=os.path.dirname(os.path.abspath(__file__))+'/'; R=os.environ.get('RUFF',S+'../real/ruff/'); F=R+'crates/ruff_linter/src/message/mod.rs'
rustc,rounds,extra=sys.argv[1],int(sys.argv[2]),sys.argv[3:]
a=shlex.split(open(S+'args.txt').read())[1:]
env=dict(x.split('=',1) for x in subprocess.run(['bash','-c',f'set -a; . {S}env.txt; env -0'],capture_output=True,text=True).stdout.split('\0') if '=' in x)
env={k:v for k,v in env.items() if k not in ('CARGO_MAKEFLAGS','MAKEFLAGS')}
args=[]; i=0
while i<len(a):
    x=a[i]
    if x=='--out-dir' or x=='-C' and a[i+1].startswith('incremental='): i+=2; continue
    if x.startswith(('--error-format','--json')): i+=1; continue
    args.append(x); i+=1
W=S+'emu/'; shutil.rmtree(W,ignore_errors=True); os.makedirs(W)
sig='pub fn create_panic_diagnostic(error: &PanicError, path: Option<&Path>) -> Diagnostic {'; old=open(F).read(); assert old.count(sig)==1
edit=lambda text: open(F,'w').write(old.replace(sig,sig+f' std::hint::black_box("{text}");'))
PERF=os.environ.get('PERF'); counts={}; phases={}
ITEMS=os.environ.get('MODE')=='items'
WHO=os.environ.get('WHO')
def run(inc,out,flags,known=None,prefix=[]):
    os.makedirs(out,exist_ok=True); e={**env,'RBRR_ITEMS':W+known} if known else env; t=time.time()
    p=subprocess.run([*prefix,*([PERF,'stat','-x,','-e','instructions:u,cycles:u','-o',W+'stat'] if PERF else []),rustc,*args,'--out-dir',out,'-C','incremental='+inc,*extra,*flags],cwd=R,env=e,capture_output=True,text=True); t=time.time()-t
    assert p.returncode==0,p.stderr[-3000:]
    return t,p.stderr
def outputs(d):
    """Hashes of the outputs. The names of the object files in an rlib have a part that is random in every run, so only their contents count."""
    h=lambda b: hashlib.sha256(b).hexdigest()[:16]; res={}
    for f in sorted(glob.glob(d+'/*')):
        data=open(f,'rb').read(); name=os.path.basename(f)
        if name.endswith('.d'): continue
        if not data.startswith(b'!<arch>\n'): res[name]=h(data); continue
        i=8; objects=[]; names=b''
        while i<len(data):
            who,size=data[i:i+16].strip(),int(data[i+48:i+58]); body=data[i+60:i+60+size]; i+=60+size+size%2
            if who==b'//': names=body
            if who in (b'/',b'//',b'/SYM64/'): continue
            if who[:1]==b'/' and who[1:].isdigit(): who=names[int(who[1:]):].split(b'/\n')[0]
            if who.startswith(b'lib.rmeta-link'): continue # lists the names of the others
            objects.append(h(body))
        res[name]=h(' '.join(sorted(objects)).encode()); res[name+' members']=len(objects)
    return res
try:
    if ITEMS: # the state that the emulation starts from has to come from a compiler that numbers definitions in the same way
        for n,text in enumerate(('zero','one')): edit(text); os.makedirs(W+f'k{n}'); run(W+'incK',W+'outK',[],f'k{n}')
    edit('zero'); print('full %.1f s'%run(W+'inc0',W+'out0',[])[0]); edit('one'); print('edit %.1f s'%run(W+'inc0',W+'out0',[])[0],flush=True)
    edit('two')
    if ITEMS:
        os.makedirs(W+'known'); subprocess.run(['cp','-al',W+'incK',W+'inc'],check=True); run(W+'inc',W+'out',[],'known')
        print('known:',{f:len(open(W+'known/'+f).read().split()) for f in sorted(os.listdir(W+'known'))},flush=True)
    if WHO:
        shutil.rmtree(W+'inc'); subprocess.run(['cp','-al',W+'incK',W+'inc'],check=True)
        print('%.1f s'%run(W+'inc',W+'out',[],'known',[WHO,'record','-e','cycles:u','-F','9000','-g','-o',W+'who.data'])[0]); sys.exit()
    times={'off':[],'on':[]}; seen={}
    for r in range(rounds):
        for name in (('off','on') if r%2==0 else ('on','off')):
            shutil.rmtree(W+'inc',ignore_errors=True); subprocess.run(['cp','-al',W+('incK' if ITEMS and name=='on' else 'inc0'),W+'inc'],check=True); shutil.rmtree(W+'out',ignore_errors=True)
            t,err=run(W+'inc',W+'out',['-Zincremental-forward'] if name=='on' and not ITEMS else [],'known' if ITEMS and name=='on' else None); times[name].append(t)
            if PERF:
                for l in open(W+'stat'):
                    c=l.split(',')
                    if len(c)>3 and c[0].isdigit(): counts.setdefault(c[2],{}).setdefault(name,[]).append(int(c[0]))
            if r==0: print(name,*[l for l in err.splitlines() if l.startswith('[lowering]')])
            for l in err.splitlines():
                m=re.match(r'time:\s+([\d.]+);.*\t(\S+)$',l)
                if m: phases.setdefault(m[2],{}).setdefault(name,[]).append(float(m[1]))
            seen.setdefault(name,set()).add(tuple(outputs(W+'out').items()))
        print(r,*(f'{n} {v[-1]:.2f}' for n,v in times.items()),flush=True)
    if not ITEMS:
     shutil.rmtree(W+'inc'); subprocess.run(['cp','-al',W+'inc0',W+'inc'],check=True)
     print(*[l for l in run(W+'inc',W+'out',['-Zincremental-forward','-Zincremental-info'])[1].splitlines() if 'forward' in l],sep='\n')
    a,b=(st.median(times[n]) for n in ('off','on')); print(f'median off {a:.3f} on {b:.3f}: {1-b/a:.1%} less; on was faster in {sum(y<x for x,y in zip(times["off"],times["on"]))} of {rounds} rounds')
    for e,v in counts.items(): x,y=(st.median(v[n])/1e9 for n in ('off','on')); print(f'{e}: off {x:.1f} on {y:.1f} billion: {1-y/x:.1%} less')
    med=lambda v,n: st.median(v[n]) if n in v else 0
    for d,k,x,y in sorted(((med(v,'on')-med(v,'off'),k,med(v,'off'),med(v,'on')) for k,v in phases.items()),key=lambda z:-abs(z[0]))[:24]: print(f'  {k:45} off {x:.3f} on {y:.3f}  {d:+.3f}')
    print('outputs per setting:',{n:len(v) for n,v in seen.items()},'same' if seen['off']==seen['on'] else 'DIFFERENT'); [print(n,*v) for n,v in seen.items() if seen['off']!=seen['on']]
finally: open(F,'w').write(old)
