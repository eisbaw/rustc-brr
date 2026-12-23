//! A process that has read, expanded and linked up everything except the open function bodies.
//!
//! Each plain body holds the macro call `source::OPEN`. The expander puts it off until the rest of the crate is expanded.
//! There the process waits. For every edit it forks, and the copy fills in the new bodies and compiles on.
use crate::{patch::{self, Template}, source::{self, Kept, Roomy}, *};
use rustc_ast::{self as ast, tokenstream::TokenStream};
use rustc_expand::{base::{DeriveResolution, ExpandResult, ExtCtxt, Indeterminate, LintStoreExpand, MacResult, MacroExpanderResult, ResolverExpand, SyntaxExtension, SyntaxExtensionKind, TTMacroExpander}, expand::{AstFragment, ExpansionConfig, Invocation, InvocationKind}};
use rustc_hir::def_id::{CrateNum, LOCAL_CRATE};
use rustc_lint::{EarlyCheckNode, LintStore};
use rustc_resolve::{Resolver, ResolverOutputs};
use rustc_data_structures::Limit;
use rustc_span::{DUMMY_SP, BytePos, Ident, RelativeBytePos, SourceFile, SourceFileHash, SourceFileLines, Span, Symbol, hygiene::{AstPass, LocalExpnId, MacroKind}, NormalizedPos};
use smallvec::{SmallVec, smallvec};
use std::{cell::RefCell, io::Read, os::{fd::AsRawFd, unix::net::{UnixListener, UnixStream}}};

unsafe extern "C" { fn fork() -> i32; fn _exit(code: i32) -> !; fn signal(n: i32, h: usize) -> usize; fn setsid() -> i32; fn close_range(from: u32, to: u32, flags: i32) -> i32; fn pipe(ends: *mut [i32; 2]) -> i32; fn poll(p: *mut [i32; 2], n: u64, ms: i32) -> i32; fn fcntl(fd: i32, what: i32, ...) -> i32; fn getpid() -> i32; fn getppid() -> i32; fn prctl(what: i32, ...) -> i32; }
const SIGCHLD: i32 = 17; const SIGIO: i32 = 29;
const IDLE_MINUTES: u32 = 60;

pub struct Serving { plan: Plan, listener: UnixListener, own: PathBuf, base: Vec<Kept>, link: Vec<String>, template: Mutex<Option<std::process::Child>> }
static SERVING: OnceLock<Serving> = OnceLock::new();
thread_local! {
    /// Set in a copy that works on an edit. Reports the outcome when the compiler thread ends, however it ends.
    static REPLY: RefCell<Option<Reply>> = const { RefCell::new(None) };
    static BODIES: RefCell<HashMap<BytePos, SmallVec<[ast::Stmt; 1]>>> = RefCell::new(HashMap::new());
    static SEEN: RefCell<HashSet<Span>> = RefCell::new(HashSet::new());
    /// Objects with edited functions of libraries.
    static EDITS: RefCell<Vec<String>> = const { RefCell::new(vec![]) };
    static CLOSED: RefCell<Vec<(BytePos, BytePos)>> = const { RefCell::new(vec![]) };
}
/// The connection, and this copy's turn at the files of the crate.
struct Reply(UnixStream, #[allow(dead_code)] Option<fs::File>);
impl Drop for Reply { fn drop(&mut self) { finish(&mut self.0, 1) } }
/// Lets the kernel end this process as soon as the client is gone, for example after Ctrl-C.
fn end_with(client: &UnixStream) {
    const F_SETFL: i32 = 4; const F_SETOWN: i32 = 8; const O_ASYNC: i32 = 0o20000; let fd = client.as_raw_fd();
    // SAFETY: the signal that follows has no handler. The client says nothing more, so only its end can cause it.
    unsafe { signal(SIGIO, 0); fcntl(fd, F_SETOWN, getpid()); fcntl(fd, F_SETFL, O_ASYNC); if poll(&mut [fd, 0], 1, 0) > 0 { _exit(0); } }
}
fn finish(s: &mut UnixStream, code: u8) -> ! {
    unsafe { signal(SIGIO, 1); }
    let why = GIVE_UP.lock().unwrap().clone(); let m = MESSAGES.lock().unwrap();
    log(&match &why { Some(w) => format!("snapshot: {w}"), None => format!("edit{} {:?} from snapshot", if code == 0 { "" } else { " failed" }, EDITED.get().map_or(vec![], |e| e.iter().map(|e| e.name.as_str()).collect())) });
    let _ = s.write_all(&[if why.is_some() { 255 } else { code }]); if why.is_none() { let _ = s.write_all(&m); }
    let _ = s.shutdown(std::net::Shutdown::Both); if let Some(s) = SERVING.get() && why.is_none() && code == 0 { if RENEW.load(Relaxed) { start(&s.plan); } else if TEMPLATE.get().is_some_and(|t| t.is_some()) { spare(&s.own); } }
    unsafe { _exit(0) }
}
pub fn answering() -> bool { REPLY.with_borrow(|r| r.is_some()) }
thread_local! { static BESIDE: RefCell<Option<fs::File>> = const { RefCell::new(None) }; }
/// Runs some checks in a copy of this process. False if there is no copy. `joined` has the outcome.
pub fn beside(checks: impl FnOnce() -> bool) -> bool {
    use std::os::fd::FromRawFd; let mut ends = [0; 2]; let seen = MESSAGES.lock().unwrap().len();
    // SAFETY: as for the copy that works on an edit. Code generation has not started its threads yet.
    let parent = unsafe { getpid() }; let (mut from, mut to, pid) = unsafe { if pipe(&mut ends) != 0 { return false; } (fs::File::from_raw_fd(ends[0]), fs::File::from_raw_fd(ends[1]), fork()) };
    if pid < 0 { return false; } if pid > 0 { drop(to); BESIDE.set(Some(from)); return true; }
    // It is of no use without the original.
    unsafe { prctl(1, 9); if getppid() != parent { _exit(0); } }
    let _ = &mut from; let good = std::panic::catch_unwind(std::panic::AssertUnwindSafe(checks)); let given_up = GIVE_UP.lock().unwrap().is_some();
    if !given_up && good.is_ok_and(|g| g) { let _ = to.write_all(&[1]); let _ = to.write_all(&MESSAGES.lock().unwrap()[seen..]); } drop(to); unsafe { _exit(0) }
}
/// False if the copy found an error or did not finish.
pub fn joined() -> bool {
    let Some(mut f) = BESIDE.take() else { return true }; let mut r = vec![]; let _ = f.read_to_end(&mut r);
    match r.split_first() { Some((1, m)) => { MESSAGES.lock().unwrap().extend(m); true } _ => false }
}
/// The edit compiled. Turn it into a program and report.
pub fn done() -> ! {
    let mut r = REPLY.take().unwrap(); let s = SERVING.get().unwrap(); let p = Plan { edits: EDITS.take(), ..s.plan.clone() };
    let Some(old) = warnings::repeated(&p.state, &s.base) else { give_up::<()>("the warnings cannot be repeated"); finish(&mut r.0, 0) }; MESSAGES.lock().unwrap().splice(0..0, old);
    if patch(s, &p).is_none() { link(&p, &s.link); } finish(&mut r.0, 0)
}

// ---- A program with free space, so that an edit needs no linker

/// Set when a new server should take over, with a template that has more functions.
static RENEW: AtomicBool = AtomicBool::new(false);
static TEMPLATE: OnceLock<Option<Target>> = OnceLock::new();
/// What edits are written into.
enum Target { Program(Template), Library(library::Library) }
fn link_template(p: &Plan, own: &Path, line: &[String]) -> Option<std::process::Child> {
    // Libraries as they were before any edit, because edits are added to the template each time. A library that only other
    // crates know, which this tool may not have built, does not announce its edits here, so it stays as it is.
    let line: Vec<String> = line.iter().map(|x| if x.ends_with(".rlib") && let Some((state, _)) = plan::built(Path::new(x)) && p.edits.iter().any(|e| Path::new(e).parent() == Some(&state)) { state.join("rlib").display().to_string() } else { x.clone() }).collect(); let line = &line[..];
    let (object, room, ready) = (p.state.join("edit.o"), own.join("room.o"), own.join("ready")); fs::write(&room, patch::room()).ok()?;
    let o = line.iter().position(|x| x == "-o")? + 1; let a: Vec<&std::ffi::OsStr> = line.iter().enumerate().skip(1).map(|(i, x)| if i == o { ready.as_ref() } else if Path::new(x) == object { room.as_ref() } else { x.as_ref() }).collect();
    let mut also = get(p.state.join("wanted")).unwrap_or_default(); if let Some(std) = line.iter().find(|x| x.contains("/libstd-") && x.ends_with(".rlib")) { also.extend(patch::printing(&fs::read(std).ok()?)); }
    Command::new(&line[0]).args(a).args(also.iter().map(|x| format!("--undefined={x}"))).arg("--icf=none").spawn().ok()
}
/// The next edit gets a copy that is already there.
fn spare(state: &Path) -> Option<()> { let part = state.join("spare.part"); fs::copy(state.join("ready"), &part).ok()?; fs::rename(part, state.join("spare")).ok() }
fn patch(s: &Serving, p: &Plan) -> Option<()> {
    let t = TEMPLATE.get()?.as_ref()?; let (state, own) = (&s.plan.state, &s.own); let mine = own.join("patched");
    if fs::rename(own.join("spare"), &mine).is_err() { fs::copy(own.join("ready"), &mine).ok()?; }
    let mut objects = vec![]; if !EDITED.get()?.is_empty() { objects.push(fs::read(state.join("edit.o")).ok()?); }
    let mut missing = vec![]; let f = fs::OpenOptions::new().write(true).open(&mine).ok()?;
    let done = match t { Target::Library(l) => l.apply(&objects[0], &f), Target::Program(t) => { for e in &p.edits { objects.push(fs::read(e).ok()?); } t.apply(&objects, &f, &mut missing) } };
    if done.is_none() { let _ = fs::remove_file(&mine); log(&format!("cannot patch, linking; missing {missing:?}")); let wanted = get(state.join("wanted")).unwrap_or_default(); if missing.iter().any(|m| !wanted.contains(m)) { missing.extend(wanted); put(state.join("wanted"), &missing).ok()?; RENEW.store(true, Relaxed); } return None; }
    fs::rename(&mine, &p.out).ok()?; if p.lib { return finish_library(p); } dep_info(p)?; lap("patch"); Some(())
}

/// Starts a server for the kept build in the background.
pub fn start(p: &Plan) {
    let _ = Command::new(std::env::current_exe().unwrap()).arg("--serve").arg(&p.state).arg(&p.rustc).args(&p.args).env_remove("CARGO_MAKEFLAGS").env_remove("MAKEFLAGS").env_remove("EDIT_ONLY_LINK")
        .stdin(std::process::Stdio::null()).stdout(std::process::Stdio::null()).stderr(std::process::Stdio::null()).spawn();
}
/// A connection that says nothing asks for nothing, but the process there looks whether it is still wanted.
pub fn connect(state: &Path) -> bool { fs::File::open(state).is_ok_and(|d| UnixStream::connect(format!("/proc/self/fd/{}/socket", d.as_raw_fd())).is_ok()) }
pub fn running(p: &Plan) -> bool { connect(&p.state) }
pub fn serve(state: PathBuf, p: Plan) -> Option<()> {
    // SAFETY: nothing is open here yet but what the caller left open, and the caller may wait for that to close.
    unsafe { setsid(); close_range(3, u32::MAX, 0); }
    let p = Plan { state, ..p }; if get(p.state.join("key"))? != p.key || !plan::same_environment(&p.state) { return None; }
    let dir = fs::File::open(&p.state).ok()?; let id = std::process::id().to_string(); let own = p.state.join(&id); fs::create_dir(&own).ok()?;
    let listener = UnixListener::bind(format!("/proc/self/fd/{}/{id}/socket", dir.as_raw_fd())).ok()?;
    let (base, mut files) = (load(&p)?, HashMap::new()); KEPT.set(p.state.clone()).ok()?;
    for k in &base {
        if k.text.contains("e_!") || k.text.contains("column!") || k.text.contains("recursion_limit") || k.text.contains('\r') || k.text.starts_with('\u{feff}') { return None; }
        files.insert(k.path.clone(), (Roomy::new(&k.text, &k.f, &k.f, true)?.text, String::new()));
    }
    let args = edit_args(&p)?; let link = if p.lib { fs::hard_link(p.state.join("rlib"), own.join("ready")).ok()?; vec![] } else { get(p.state.join("link"))? }; let template = Mutex::new(if p.lib { None } else { link_template(&p, &own, &link) });
    SERVING.set(Serving { plan: p, listener, own, base, link, template }).ok()?;
    compile(&args, &mut Driver { mode: Mode::Snapshot, files }); stopped()
}

fn leave(s: &Serving) -> ! { let _ = fs::remove_dir_all(&s.own); std::process::exit(0) }
fn stopped() -> ! { log(&format!("no snapshot: {:?} {}", GIVE_UP.lock().unwrap(), String::from_utf8_lossy(&MESSAGES.lock().unwrap()))); std::process::exit(1) }
/// Runs in the server where every open body waits. Returns only in copies that have an edit to compile.
fn pause(cx: &ExtCtxt<'_>) {
    let s = SERVING.get().unwrap(); let map = cx.sess.source_map();
    // A copy has only the thread that makes it. A procedural macro may have started others.
    if fs::read_dir("/proc/self/task").map_or(0, |d| d.count()) > 2 { let _: Option<()> = give_up("other threads run"); }
    if GIVE_UP.lock().unwrap().is_some() { stopped(); }
    let mut plain = HashSet::new();
    for k in &s.base { let r = Roomy::new(&k.text, &k.f, &k.f, false).unwrap(); plain.extend(k.f.iter().filter(|f| f.plain).map(|f| (k.path.clone(), r.moved(f.at)))); install(&file(map, &k.path), &k.text, r); }
    let _ = BLANK.set(plain);
    // Reading what the other crates export takes a while and does not depend on the edit.
    ty::tls::with(|tcx| {
        let crates = tcx.untracked().stable_crate_ids.read().len(); for c in 1..crates { tcx.ensure_done().exported_generic_symbols(CrateNum::from_usize(c)); }
    });
    // Take over from an older server only now that edits need not wait.
    let earlier = s.own.join("earlier"); let _ = fs::create_dir(&earlier).and_then(|_| fs::hard_link(s.plan.state.join("socket"), earlier.join("socket")));
    if fs::rename(s.own.join("socket"), s.plan.state.join("socket")).is_err() { leave(s); } connect(&earlier);
    let node = || fs::metadata(s.plan.state.join("socket")).map(|m| std::os::unix::fs::MetadataExt::ino(&m)).ok(); let mine = node();
    let current = || mine.is_some() && node() == mine && s.plan.state.file_name().is_some_and(|n| fs::read_to_string(s.plan.state.with_file_name("current")).is_ok_and(|c| *c == *n)); let mut idle = 0;
    TEMPLATE.get_or_init(|| { if s.plan.lib { let l = library::Library::new(&fs::read(s.own.join("ready")).ok()?)?; spare(&s.own)?; return Some(Target::Library(l)); }
        let ok = s.template.lock().unwrap().take()?.wait().ok()?.success(); let t = if ok { Template::new(&fs::read(s.own.join("ready")).ok()?).map(Target::Program) } else { None }; if t.is_some() { spare(&s.own)?; } else { log("no template to patch, edits will be linked"); } t });
    unsafe { signal(SIGCHLD, 1); } // ended copies need no waiting for
    loop {
        // SAFETY: only the compiler thread and a main thread that waits for it exist here, so the copy holds no foreign locks.
        if unsafe { poll(&mut [s.listener.as_raw_fd(), 1], 1, 60_000) } < 1 { idle += 1; if idle >= IDLE_MINUTES || !current() { leave(s); } continue; }
        idle = 0; let Ok((c, _)) = s.listener.accept() else { continue }; if !current() { leave(s); } LAPS.lock().unwrap().clear(); lap(""); if unsafe { fork() } != 0 { continue; }
        memory::keep_everything(); unsafe { signal(SIGCHLD, 0); } let mut n = [0; 4]; if (&c).read_exact(&mut n).is_err() { unsafe { _exit(0) } }
        let mut edits = vec![0; u32::from_le_bytes(n) as usize]; if (&c).read_exact(&mut edits).is_err() { unsafe { _exit(0) } } end_with(&c);
        lap("fork"); REPLY.set(Some(Reply(c.try_clone().unwrap(), s.plan.lock()))); lap("turn");
        if !current() { let _: Option<()> = give_up("kept build was replaced"); }
        if GIVE_UP.lock().unwrap().is_none() && fill(cx, s, edits).is_none() { let _: Option<()> = give_up("snapshot cannot take this edit"); }
        if GIVE_UP.lock().unwrap().is_some() { drop(REPLY.take()); }
        lap("fill"); if EDITED.get().unwrap().is_empty() { done(); } return;
    }
}
pub fn file(map: &SourceMap, path: &Path) -> Arc<SourceFile> { map.files().iter().find(|f| local(f).as_deref() == Some(path)).expect("read by this process").clone() }

/// Replaces the text of a file. All positions stay valid, because the free ones count for nothing: lines, columns and
/// offsets come out as in the plain text.
pub fn install(f: &Arc<SourceFile>, text: &str, roomy: Roomy) {
    let mut n = SourceFile::new(f.name.clone(), roomy.text, f.src_hash.kind, None).unwrap(); n.start_pos = f.start_pos;
    n.src_hash = SourceFileHash::new_in_memory(f.src_hash.kind, text); n.checksum_hash = f.checksum_hash.map(|h| SourceFileHash::new_in_memory(h.kind, text)); n.unnormalized_source_len = text.len() as u32;
    let mut lines = n.lines().to_vec(); let (mut free, mut i) = (0u32, 0);
    for &(at, len) in &roomy.gaps {
        while i < lines.len() && lines[i].0 < at as u32 { i += 1; }
        if at + len == n.normalized_source_len.0 as usize { lines.truncate(i); } else { lines[i] = RelativeBytePos((at + len) as u32); }
        free += len as u32; n.normalized_pos.push(NormalizedPos { pos: RelativeBytePos((at + len) as u32), diff: free.wrapping_neg() });
    }
    n.lines = rustc_data_structures::sync::FreezeLock::frozen(SourceFileLines::Lines(lines));
    // SAFETY: single-threaded, and nobody holds a borrow into the file while the expander waits. The old text is leaked.
    unsafe { std::ptr::write(Arc::as_ptr(f) as *mut SourceFile, n); }
}

fn fill(cx: &ExtCtxt<'_>, s: &Serving, libraries: Vec<u8>) -> Option<()> {
    EDITS.set(String::from_utf8(libraries).ok()?.split_terminator('\0').map(String::from).collect());
    exact_inputs_same(&s.plan)?; let (map, mut edited) = (cx.sess.source_map(), vec![]);
    for b in &s.base {
        if fs::read(&b.path).ok()? == b.text.as_bytes() { continue; } let (new, f, keep) = compare(b)?; if keep.iter().any(|&k| f[k].next.is_none()) { return give_up("code follows the function on its last line"); }
        if !keep.is_empty() && (new.contains("e_!") || new.contains("column!")) { return give_up("source text the snapshot does not handle"); }
        let Some(r) = Roomy::new(&new, &f, &b.f, false) else { return give_up("edit is too long for the snapshot") }; let old = &b.f;
        let sf = file(map, &b.path); let layout = Roomy::new(&b.text, old, old, false)?; let mut parsers = vec![];
        for &k in &keep {
            let (f, o) = (&f[k], &old[k]); let (open, close) = (r.moved(f.body.0 - 1), r.moved(f.all.1));
            // The compiler reads just the new body, at its place in the file.
            let mut part = SourceFile::new(sf.name.clone(), r.text[open..close].into(), sf.src_hash.kind, None).ok()?; part.start_pos = BytePos(sf.start_pos.0 + open as u32); let start = sf.start_pos;
            unsafe { std::ptr::write(Arc::as_ptr(&sf) as *mut SourceFile, part); }
            let p = rustc_parse::new_parser_from_source_str(&cx.sess.psess, sf.name.clone(), String::new(), rustc_parse::lexer::StripTokens::Nothing);
            unsafe { (*(Arc::as_ptr(&sf) as *mut SourceFile)).start_pos = start; }
            match p { Ok(p) => parsers.push((p, start + BytePos(layout.moved(source::stub(&b.text, o)) as u32))), Err(e) => { e.into_iter().for_each(|e| { e.cancel(); }); return give_up("body does not lex"); } }
            CLOSED.with_borrow_mut(|c| c.push((start + BytePos(r.moved(f.at) as u32), start + BytePos(close as u32))));
            edited.push(Edited { file: b.path.clone(), name: f.name.clone(), at: r.moved(f.at), all: (r.moved(f.all.0), close) });
        }
        install(&sf, &new, r);
        for (mut p, at) in parsers {
            match p.parse_block() { Ok(b) => { BODIES.with_borrow_mut(|m| m.insert(at, b.stmts.into_iter().collect())); } Err(e) => { e.cancel(); return give_up("body does not parse"); } }
        }
    }
    if cx.sess.dcx().has_errors().is_some() { return give_up("body does not parse"); }
    EDITED.set(edited).ok()
}

// ---- The compiler's steps up to name resolution, as in rustc_interface::passes, with open bodies

struct Open;
/// An item that expands to nothing. Without it, a crate with no other macro looks stuck to the expander.
fn nothing(name: Symbol) -> Box<ast::Item> {
    let args = ast::DelimArgs { dspan: ast::tokenstream::DelimSpan::dummy(), delim: ast::token::Delimiter::Brace, tokens: TokenStream::default() }; let mac = ast::MacCall { path: ast::Path::from_ident(Ident::with_dummy_span(name)), args: Box::new(args) };
    Box::new(ast::Item { attrs: Default::default(), id: ast::DUMMY_NODE_ID, span: DUMMY_SP, vis: ast::Visibility { kind: ast::VisibilityKind::Inherited, span: DUMMY_SP }, kind: ast::ItemKind::MacCall(Box::new(mac)), tokens: None })
}
struct Stmts(SmallVec<[ast::Stmt; 1]>);
impl MacResult for Stmts { fn make_stmts(self: Box<Self>) -> Option<SmallVec<[ast::Stmt; 1]>> { Some(self.0) } fn make_items(self: Box<Self>) -> Option<SmallVec<[Box<ast::Item>; 1]>> { Some(smallvec![]) } }
impl TTMacroExpander for Open {
    fn expand<'cx, 'a: 'cx>(&'a self, cx: &'cx mut ExtCtxt<'_>, span: Span, _: TokenStream) -> MacroExpanderResult<'cx> {
        if span.is_dummy() { return ExpandResult::Ready(Box::new(Stmts(smallvec![]))); }
        // The second visit comes after a round over everything else.
        if SEEN.with_borrow_mut(|s| s.insert(span)) { return ExpandResult::Retry(()); }
        if !answering() { pause(cx); }
        let stmts = BODIES.with_borrow_mut(|b| b.remove(&span.lo())).unwrap_or_else(|| {
            let body = Box::new(ast::Block { stmts: Default::default(), id: ast::DUMMY_NODE_ID, rules: ast::BlockCheckMode::Default, span });
            smallvec![ast::Stmt { id: ast::DUMMY_NODE_ID, span, kind: ast::StmtKind::Expr(Box::new(ast::Expr { id: ast::DUMMY_NODE_ID, kind: ast::ExprKind::Loop(body, None, span), span, attrs: Default::default(), tokens: None })) }]
        });
        ExpandResult::Ready(Box::new(Stmts(stmts)))
    }
}
struct WithOpen<'r, 'ra, 'tcx> { inner: &'r mut Resolver<'ra, 'tcx>, open: Arc<SyntaxExtension>, name: Symbol }
impl ResolverExpand for WithOpen<'_, '_, '_> {
    fn resolve_macro_invocation(&mut self, i: &Invocation, root: LocalExpnId, force: bool) -> Result<Arc<SyntaxExtension>, Indeterminate> {
        if let InvocationKind::Bang { mac, span } = &i.kind && mac.path.segments.len() == 1 && mac.path.segments[0].ident.name == self.name {
            let data = self.open.expn_data(LocalExpnId::ROOT, *span, self.name, MacroKind::Bang, None, None); self.inner.tcx().with_stable_hashing_context(|h| i.expansion_data.id.set_expn_data(data, h)); return Ok(self.open.clone());
        }
        self.inner.resolve_macro_invocation(i, root, force)
    }
    fn next_node_id(&mut self) -> ast::NodeId { ResolverExpand::next_node_id(self.inner) }
    fn invocation_parent(&self, id: LocalExpnId) -> LocalDefId { self.inner.invocation_parent(id) }
    fn resolve_dollar_crates(&self) { self.inner.resolve_dollar_crates() }
    fn visit_ast_fragment_with_placeholders(&mut self, id: LocalExpnId, f: &AstFragment) { self.inner.visit_ast_fragment_with_placeholders(id, f) }
    fn register_builtin_macro(&mut self, n: Symbol, e: SyntaxExtensionKind) { self.inner.register_builtin_macro(n, e) }
    fn expansion_for_ast_pass(&mut self, s: Span, p: AstPass, f: &[Symbol], m: Option<ast::NodeId>) -> LocalExpnId { self.inner.expansion_for_ast_pass(s, p, f, m) }
    fn resolve_imports(&mut self) { self.inner.resolve_imports() }
    fn record_macro_rule_usage(&mut self, id: ast::NodeId, i: usize) { self.inner.record_macro_rule_usage(id, i) }
    fn check_unused_macros(&mut self) { self.inner.check_unused_macros() }
    fn has_derive_copy(&self, id: LocalExpnId) -> bool { self.inner.has_derive_copy(id) }
    fn has_derive_ord(&self, id: LocalExpnId) -> bool { self.inner.has_derive_ord(id) }
    fn resolve_derives(&mut self, id: LocalExpnId, force: bool, p: &dyn Fn() -> Vec<DeriveResolution>) -> Result<(), Indeterminate> { self.inner.resolve_derives(id, force, p) }
    fn take_derive_resolutions(&mut self, id: LocalExpnId) -> Option<Vec<DeriveResolution>> { self.inner.take_derive_resolutions(id) }
    fn cfg_accessible(&mut self, id: LocalExpnId, p: &ast::Path) -> Result<bool, Indeterminate> { self.inner.cfg_accessible(id, p) }
    fn macro_accessible(&mut self, id: LocalExpnId, p: &ast::Path) -> Result<bool, Indeterminate> { self.inner.macro_accessible(id, p) }
    fn get_proc_macro_quoted_span(&self, k: CrateNum, id: usize) -> Span { self.inner.get_proc_macro_quoted_span(k, id) }
    fn declare_proc_macro(&mut self, id: ast::NodeId) { self.inner.declare_proc_macro(id) }
    fn append_stripped_cfg_item(&mut self, p: ast::NodeId, i: Ident, c: rustc_hir::attrs::CfgEntry, s: Span) { self.inner.append_stripped_cfg_item(p, i, c, s) }
    fn registered_attr_tools(&self) -> &ty::RegisteredTools { ResolverExpand::registered_attr_tools(self.inner) }
    fn registered_lint_tools(&self) -> &ty::RegisteredTools { ResolverExpand::registered_lint_tools(self.inner) }
    fn register_glob_delegation(&mut self, id: LocalExpnId) { self.inner.register_glob_delegation(id) }
    fn glob_delegation_suffixes(&self, t: DefId, i: LocalDefId, s: Span) -> Result<Vec<(Ident, Option<Ident>)>, Indeterminate> { self.inner.glob_delegation_suffixes(t, i, s) }
    fn insert_impl_trait_name(&mut self, id: ast::NodeId, n: Symbol) { self.inner.insert_impl_trait_name(id, n) }
    fn mark_scope_with_compile_error(&mut self, id: ast::NodeId) { self.inner.mark_scope_with_compile_error(id) }
}
struct Lints<'a>(&'a LintStore);
impl LintStoreExpand for Lints<'_> {
    fn pre_expansion_lint(&self, s: &Session, f: &rustc_feature::Features, t: &ty::RegisteredTools, id: ast::NodeId, a: &[ast::Attribute], i: &[Box<ast::Item>], n: Symbol) { early(s, f, self.0, t, EarlyCheckNode::LoadedMod(id, a, i), n) }
}
fn early(s: &Session, f: &rustc_feature::Features, l: &LintStore, t: &ty::RegisteredTools, n: EarlyCheckNode<'_>, _: Symbol) { rustc_lint::check_ast_node(s, f, true, l, t, None, n) }

/// Edited functions end where their new text ends.
fn close(items: &mut [Box<ast::Item>], at: &[(BytePos, BytePos)]) {
    let end = |f: &mut ast::Fn, span: &mut Span| if let (Some(e), Some(b)) = (at.iter().find(|e| e.0 == f.ident.span.lo()), &mut f.body) { b.span = b.span.with_hi(e.1); *span = span.with_hi(e.1); };
    for i in items { let i = &mut **i; match &mut i.kind {
        ast::ItemKind::Fn(f) => end(f, &mut i.span),
        ast::ItemKind::Mod(_, _, ast::ModKind::Loaded(items, ..)) => close(items, at),
        ast::ItemKind::Impl(m) => for a in &mut m.items { let a = &mut **a; if let ast::AssocItemKind::Fn(f) = &mut a.kind { end(f, &mut a.span); } },
        _ => {}
    } }
}

pub fn resolver_for_lowering<'tcx>(tcx: TyCtxt<'tcx>, _: ()) -> (&'tcx Steal<ty::ResolverAstLowering<'tcx>>, &'tcx Steal<ast::Crate>, &'tcx ty::ResolverGlobalCtxt) {
    let arenas = rustc_data_structures::sync::WorkerLocal::new(|_| Resolver::arenas()); let _ = tcx.registered_attr_tools(()); let _ = tcx.registered_lint_tools(());
    let (mut krate, attrs) = tcx.crate_for_resolver(()).steal(); let mut resolver = Resolver::new(tcx, &attrs, krate.spans.inner_span, krate.spans.inject_use_span, &arenas);
    let (sess, features) = (tcx.sess, tcx.features()); let store = rustc_lint::unerased_lint_store(sess); let name = tcx.crate_name(LOCAL_CRATE);
    early(sess, features, store, tcx.registered_lint_tools(()), EarlyCheckNode::CrateRoot(&krate, &attrs), name);
    rustc_builtin_macros::register_builtin_macros(&mut resolver);
    let imports = rustc_builtin_macros::standard_library_imports::inject(&mut krate, &attrs, &mut resolver, sess, features);
    let open_name = Symbol::intern("e_"); let open = Arc::new(SyntaxExtension::default(SyntaxExtensionKind::LegacyBang(Arc::new(Open)), sess.edition()));
    {
        let config = ExpansionConfig { crate_name: name, features, recursion_limit: Limit::new(128), trace_mac: false, should_test: false, span_debug: false, proc_macro_backtrace: false };
        let mut with = WithOpen { inner: &mut resolver, open, name: open_name }; krate.items.push(nothing(open_name)); let lints = Lints(store); let mut cx = ExtCtxt::new(sess, config, &mut with, Some(&lints)); cx.num_standard_library_imports = imports;
        krate = cx.monotonic_expander().expand_crate(krate); lap("expand"); if cx.nb_macro_errors > 0 { sess.dcx().abort_if_errors(); }
        sess.psess.buffered_lints.with_lock(|b| b.append(&mut cx.buffered_early_lint)); cx.check_unused_macros(); if cx.reduced_recursion_limit.is_some() { sess.dcx().abort_if_errors(); unreachable!(); }
    }
    if !answering() { stopped(); } // no open body in this crate
    CLOSED.with_borrow(|c| close(&mut krate.items, c));
    rustc_builtin_macros::test_harness::inject(&mut krate, sess, features, &mut resolver);
    rustc_ast_passes::ast_validation::check_crate(sess, features, &krate, tcx.is_sdylib_interface_build(), resolver.lint_buffer());
    resolver.resolve_crate(&krate); rustc_metadata::creader::CStore::from_tcx(tcx).report_session_incompatibilities(tcx, &krate); tcx.untracked().freeze_cstore(); lap("resolve");
    let ResolverOutputs { global_ctxt, ast_lowering } = resolver.into_outputs();
    (tcx.arena.alloc(Steal::new(ast_lowering)), tcx.arena.alloc(Steal::new(krate)), tcx.arena.alloc(global_ctxt))
}
