"""whole.py STACKS: every sample of a whole build in exactly one class: by program, then by the outermost known stage of rustc; second table: what is on top (allocation, hashing, kernel, ...)"""
import sys,re,collections
ST=[('Cranelift itself',r'cranelift_codegen::|regalloc2|cranelift_isle'),('translation for Cranelift, objects',r'rustc_codegen_cranelift|rustc_codegen_ssa'),
('collecting functions',r'rustc_monomorphize'),('metadata, writing',r'rustc_metadata::rmeta::encoder|encode_metadata|rustc_crate_store.*encod'),
('borrow check',r'rustc_borrowck'),('MIR build',r'rustc_mir_build'),('MIR passes',r'rustc_mir_transform|rustc_mir_dataflow'),
('type check of bodies',r'rustc_hir_typeck'),('checks of items, collect',r'rustc_hir_analysis'),('lints',r'rustc_lint'),('privacy, passes, liveness',r'rustc_privacy|rustc_passes'),
('lowering to HIR',r'rustc_ast_lowering'),('name resolution',r'rustc_resolve::(late|diagnostics|imports|build_reduced|def_coll)'),('macros and expansion',r'rustc_expand|rustc_builtin_macros|proc_macro|rustc_resolve::macros'),('parsing',r'rustc_parse|rustc_lexer'),
('resolution, other',r'rustc_resolve'),('traits, other queries',r'rustc_trait_selection|rustc_traits|rustc_ty_utils|rustc_const_eval'),('dep graph, incremental',r'rustc_incremental|dep_graph'),('metadata, reading',r'rustc_metadata|rustc_crate_store'),('dynamic loader',r'_dl_|dl_main|_dl_start'),('session, interface',r'rustc_interface|rustc_session|rustc_driver')]
ST=[(a,re.compile(b)) for a,b in ST]
TOP=[('kernel',r'^\[|entry_SYSCALL|asm_exc|^do_|^__x64|_raw_spin|clear_page|folio|^k'),('allocation',r'alloc::(raw_vec|alloc)|je_|malloc|^free$|rallocx|sdallocx|^mi_|mi_heap'),('memory copy/zero',r'^__mem|memset|memcpy'),('hashing',r'[Hh]asher|FxHash|hash_one|sip128|SipHash|HashStable|hash_stable'),('hash tables',r'hashbrown|Sharded|HashMap|HashTable'),('dep graph reads',r'read_index|DepGraph|ReadsRecorder|TaskReads'),('interning',r'intern'),('type folding/visiting',r'fold|visit'),('locks',r'parking_lot|lock_slow|futex|Lock'),('decoding',r'[Dd]ecod|MemDecoder|leb128'),('encoding',r'[Ee]ncod')]
TOP=[(a,re.compile(b)) for a,b in TOP]
n=0; P=collections.Counter(); C=collections.Counter(); T=collections.Counter(); X=collections.defaultdict(collections.Counter); st=[]; head=None; memo={}
def cls(x):
    r=memo.get(x)
    if r is None: r=memo[x]=next((a for a,b in ST if b.search(x)),'')
    return r
def put():
    global n
    if head is None: return
    n+=1; h=head.split()[0] if head.split() else '?'
    rust=any('librustc_driver' in d for d in dso)
    if not rust: P[h if h in('cc1','as','ld.mold','mold','cargo','bash','sh','ld','rustc','cc1plus') else 'other programs']+=1; return
    P['rustc']+=1
    # outermost stage
    c=next((c for c in map(cls,reversed(st)) if c and c!='session, interface'),'session, interface')
    # a stage deeper inside that is a demanded query counts for the stage that does the work: innermost
    i=next((c for c in map(cls,st) if c and c not in('session, interface','dep graph, incremental','metadata, reading','traits, other queries')),c)
    C[i]+=1; t=next((a for a,b in TOP if b.search(st[0])),'other'); T[t]+=1; X[i][t]+=1
dso=[]
for l in open(sys.argv[1],errors='replace'):
    if not l.strip(): put(); head=None; st=[]; dso=[]
    elif l[0] in '\t ' and head is not None:
        a,_,d=l.strip().split(' ',1)[-1].rpartition(' ('); st.append(re.sub(r'\+0x[0-9a-f]+$','',a)); dso.append(d)
    else: head=l
put(); print('==',sys.argv[1].split('/')[-1],n)
for t,c in(('program',P),('stage of rustc (innermost)',C),('on top',T)): print('--',t); [print(f'{v/n:7.2%} {x}') for x,v in c.most_common(26)]
print('-- on top by stage')
for c,v in C.most_common(12): print(f'{v/n:6.1%} {c}: '+', '.join(f'{a} {b/v:.0%}' for a,b in X[c].most_common(8)))
