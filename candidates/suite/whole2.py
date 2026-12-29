"""whole2.py FOLDED.zst: every sample of a whole build in one class: program, innermost stage of rustc; then the functions of the stages named on the command line"""
import sys,re,collections,subprocess,importlib.util
src=open(__file__.replace('whole2.py','whole.py')).read(); ns={}; exec(src[src.index('ST=['):src.index('TOP=[')],{'re':re},ns); ST=ns['ST']
memo={}
def cls(x):
    r=memo.get(x)
    if r is None: r=memo[x]=next((a for a,b in ST if b.search(x)),'')
    return r
weak={'session, interface','dep graph, incremental','metadata, reading','traits, other queries'}
def load(p):
    for l in subprocess.Popen(['zstd','-dc',p],stdout=subprocess.PIPE,text=True,errors='replace').stdout:
        n,_,s=l.rstrip('\n').partition(' '); yield int(n),s.split(';')
def stage(st):
    c=next((c for c in map(cls,st) if c and c!='session, interface'),'session, interface')
    return next((c for c in map(cls,reversed(st)) if c and c not in weak),c)
if __name__=='__main__':
    for p in sys.argv[1:]:
        N=0; P=collections.Counter(); C=collections.Counter()
        for n,s in load(p):
            N+=n
            if s[0] in('rustc','ctrl-c') or s[0].startswith(('opt cgu','rustc')) or any('rustc_' in x for x in s[1:6]): P['rustc']+=n; C[stage(s[1:])]+=n
            else: P[s[0] if s[0] in('cc1','as','ld.mold','mold','cargo','ld','sh','bash') else 'other programs']+=n
        print('==',p.split('/')[-1],N,' '.join(f'{a} {v/N:.1%}' for a,v in P.most_common(8)))
        for a,v in C.most_common(22): print(f'{v/N:7.2%} {a}')
