"""Which parts of Cranelift, and which crates of rustc, take the processor time of a build?
Make BACKEND.sym in this directory for BACKEND = llvm and cranelift: perf record -F 199 cargo build ..., then perf report --sort dso,symbol -F overhead,dso,symbol"""
import re,sys,collections
def load(f):
    for l in open(f):
        m=re.match(r'\s*([\d.]+)%\s+(\S+)\s+\[(.)\]\s+(.*)',l)
        if m: yield float(m[1]),m[2],m[4].strip()
CL=[('register allocation',r'regalloc2'),('lowering to instructions',r'isle|lower|Lower|isa::'),('egraph, alias, dce',r'egraph|alias_analysis|dominator|loop_analysis|unionfind|remove_constant_phis|flowgraph|inst_predicates|scoped_hash|nan_canon'),
('emission of code',r'emit|MachBuffer|machinst::buffer|vcode'),('CLIF construction',r'cranelift_frontend|FunctionBuilder|ssa::|InstBuilder|write_debug'),('object files and debug info',r'object::|gimli|cranelift_object|debuginfo|ObjectModule|unwind'),
('verifier',r'verifier'),('MIR to CLIF',r'rustc_codegen_cranelift|codegen_|rustc_middle|rustc_')]
tot=0; g=collections.Counter(); other=collections.Counter(); R=list(load('cranelift.sym'))
for p,d,s in R:
    if 'codegen_cranelift' not in d: continue
    tot+=p
    for n,r in CL:
        if re.search(r,s): g[n]+=p; break
    else: g['other']+=p; other[s]+=p
print(f'cranelift library {tot:.2f}%'); [print(f'  {n:32} {v:5.2f}%  {100*v/tot:4.0f}% of it') for n,v in g.most_common()]; print('  other:',[(round(v,2),k[:70]) for k,v in other.most_common(8)])
for f in ('llvm','cranelift'):
    c=collections.Counter(); 
    for p,d,s in load(f+'.sym'):
        if 'rustc_driver' in d:
            m=re.search(r'(rustc_[a-z_]+|hashbrown|core|alloc|std|parking_lot|smallvec|jemalloc|rayon\w*)',s); c[m[1] if m else s[:30]]+=p
    print(f,[(k,round(v,1)) for k,v in c.most_common(30)])
