"""sum.py STACKS: shares of the user cycles of a whole build, from `perf script -F comm,ip,sym,dso`. By program, by phase of rustc (the innermost frame
that names one), by kind of work at the top of the stack, and the kinds within each phase."""
import sys,re,collections
PHASES=[('borrowck',r'rustc_borrowck::'),('match check',r'check_match|rustc_pattern_analysis'),('trait impls/coherence',r'coherent_trait|specialization_graph|coherence'),
 ('wf check',r'check_well_formed|wfcheck'),('typeck bodies',r'rustc_hir_typeck::|::typeck::|typeck_with'),('MIR build',r'rustc_mir_build::'),
 ('MIR passes',r'rustc_mir_transform::|rustc_mir_dataflow::'),('collect functions',r'rustc_monomorphize::'),
 ('regalloc',r'regalloc2::'),('Cranelift',r'cranelift_codegen::|cranelift_frontend::'),('to Cranelift IR',r'rustc_codegen_cranelift::'),('object files',r'cranelift_object|<object::write|^object::write'),
 ('write metadata',r'rmeta::encoder|encode_metadata'),('lints',r'rustc_lint::'),('privacy/reachable',r'rustc_privacy::|reachable'),('resolve names',r'rustc_resolve::'),
 ('expand macros',r'rustc_expand|rustc_builtin_macros'),('parse',r'rustc_parse::|rustc_lexer'),('lower to HIR',r'rustc_ast_lowering::'),('crate loading',r'creader::|rustc_metadata::locator'),
 ('incremental state',r'rustc_incremental::|DepGraph.*encode|on_disk_cache'),('codegen driver',r'rustc_codegen_ssa::'),('types of items',r'rustc_hir_analysis::'),('start/end',r'rustc_driver_impl|rustc_interface|rustc_session')]
PH=[(n,re.compile(r)) for n,r in PHASES]
KINDS=[('allocator',r'^(malloc|free|calloc|realloc|cfree|sdallocx|mallocx|rallocx|posix_memalign|aligned_alloc|je_|_rjem|tcache_|arena_|extent_|large_|pa[ic]?_|emap_|edata_|sz_|bin_|base_|ehooks|eset_|hpa|psset|do_rallocx|isalloc|ecache|__rdl|__rust_(de|re)?alloc|__rust_alloc|__rustc::__rust|_int_)|libjemalloc'),
 ('copy/zero/compare memory',r'^__?mem(move|cpy|set|cmp|chr)|^mem(move|cpy|set|cmp)|^__bcmp|^bcmp'),
 ('interning',r'CtxtInterners|InternTable|intern_table|::mk_args|::mk_type_list|::mk_canonical|::mk_external|::intern_|Interned|mk_clauses|mk_predicat|mk_poly'),
 ('query cache lookup',r'sharded::Sharded.*(ErasedData|get)|VecCache|DefIdCache|DefaultCache|query_get_at|try_get_cached|plumbing|rustc_query'),
 ('stable hash',r'StableHash|stable_hash|SipHasher128|hash_stable|Fingerprint'),
 ('other hash tables',r'hashbrown|indexmap|HashMap|HashSet|FxHash|DefaultHasher|IndexSet|IndexMap'),
 ('metadata encode/decode',r'Encodable|Decodable|MemDecoder|FileEncoder|EncodeContext|DecodeContext|leb128|opaque|LazyTable|LazyValue|TableBuilder|CrateMetadata|CStore'),
 ('trait solver',r'next_trait_solver|trait_selection|search_graph|rustc_infer|::relate|::fold|::visit|TypeFold|TypeVisit|ArgFolder'),
 ('source positions',r'SourceMap|SourceFile|span_encoding|SpanData|HygieneData|analyze_source'),
 ('register allocation',r'regalloc2'),('Cranelift',r'cranelift'),('loader',r'_dl_|do_lookup|ld-linux|dl_main'),('drop',r'drop_in_place|drop_glue|Drop>::drop')]
KD=[(n,re.compile(r)) for n,r in KINDS]
pc,kc={},{}
def phase(sy):
    if sy not in pc: pc[sy]=next((n for n,r in PH if r.search(sy)),None)
    return pc[sy]
def kind(sy,dso):
    k=(sy,dso)
    if k not in kc: kc[k]=next((n for n,r in KD if r.search(sy) or (n=='allocator' and 'jemalloc' in dso) or (n=='loader' and 'ld-linux' in dso)),None) or ('rustc: rest' if 'rustc_driver' in dso else 'other: '+dso.rsplit('/',1)[-1][:24])
    return kc[k]
prog,phs,kin,cross,selfs,incl=(collections.Counter() for _ in range(6)); depth=0
def flush(comm,st):
    if not st: return
    top=st[0]; rust=any('rustc_driver' in d or 'codegen_cranelift' in d for _,d in st); mac=not rust and comm.startswith('rustc')
    p='rustc' if rust or comm.startswith('rustc') else comm; prog[p]+=1
    if p!='rustc': return
    f=next((q for q in (phase(s) for s,_ in st) if q),None) or ('loader' if any('ld-linux' in d for _,d in st) else 'unknown stack' if len(st)<4 else 'other'); k=kind(*top)
    phs[f]+=1; kin[k]+=1; cross[f,k]+=1; selfs[top[0]]+=1
    for s in {s for s,_ in st}: incl[s]+=1
comm,st='',[]
for l in open(sys.argv[1],errors='replace'):
    if l[0] in '\t ' and st is not None and l.strip():
        a=l.strip().split(' ',1)
        if len(a)==2:
            i=a[1].rfind(' ('); st.append((a[1][:i],a[1][i+2:-1]))
    elif l.strip(): comm=l.strip()
    else: flush(comm,st); st=[]
flush(comm,st); n=sum(prog.values()); r=prog['rustc']
print(n,'samples;',', '.join(f'{k} {v/n:.1%}' for k,v in prog.most_common(8)))
print('\nPHASE (share of rustc)'); [print(f'{v/r:6.1%} {k:24}',', '.join(f'{a[1]} {c/v:.0%}' for a,c in sorted(((x,y) for x,y in cross.items() if x[0]==k),key=lambda t:-t[1])[:5])) for k,v in phs.most_common()]
print('\nKIND at the top of the stack'); [print(f'{v/r:6.1%} {k}') for k,v in kin.most_common(26)]
print('\nSELF'); [print(f'{v/r:6.2%} {k[:170]}') for k,v in selfs.most_common(55)]
print('\nINCLUSIVE'); [print(f'{v/r:6.1%} {k[:170]}') for k,v in incl.most_common(400) if .004<v/r<.6 and not re.search(r'thread|closure#|catch_unwind|rayon|__rust_begin_short|try_execute_query|get_query|clone3|FnOnce',k)][:70]
