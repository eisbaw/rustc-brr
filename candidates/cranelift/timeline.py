"""How many threads translate and compile codegen units at the same time? timeline.py chrome_profiler.json
The file: rustc -Zself-profile, then crox --minimum-duration 1000 FILE.mm_profdata"""
import json,collections,sys
E=json.load(open(sys.argv[1])); E=[e for e in E if e.get('ph')=='X']
cg=next(e for e in E if e['name'].startswith('codegen_crate')); a,b=cg['ts'],cg['ts']+cg['dur']; print('codegen_crate',round(cg['dur']/1e6,2),'s, thread',cg['tid'])
W=[e for e in E if e['name'].split(' ')[0] in('codegen','compile','write') and e['name'].startswith(('codegen cgu','compile functions','write object file')) and e['ts']+e['dur']>a and e['ts']<b]
step=(b-a)/24
print('  from s | translating | compiling+writing | main thread translating')
for i in range(24):
    x,y=a+i*step,a+(i+1)*step; s=collections.Counter()
    for e in W:
        o=min(y,e['ts']+e['dur'])-max(x,e['ts'])
        if o>0: s['t' if e['name'].startswith('codegen cgu') else 'c']+=o/step; s['m']+=o/step*(e['tid']==cg['tid'] and e['name'].startswith('codegen cgu'))
    print(f'  {(x-a)/1e6:5.1f}  | {s["t"]:5.2f} | {s["c"]:5.2f} | {s["m"]:5.2f}')
print('threads compiling',len({e['tid'] for e in W if e['name'].startswith('compile')}), 'units',sum(e['name'].startswith('codegen cgu') for e in W))
L=sorted(W,key=lambda e:-e['dur'])[:12]; print([(e['name'][:18],e.get('args'),round(e['dur']/1e6,2),round((e['ts']-a)/1e6,2)) for e in L])
