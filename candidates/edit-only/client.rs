//! The `RUSTC_WRAPPER`. Asks the server that holds the crate half compiled, or else starts the compiler side.
#[allow(dead_code)] // the compiler side uses the rest
mod plan;
use plan::Plan;
use std::{fs, io::{Read, Write}, os::{fd::AsRawFd, unix::{net::UnixStream, process::CommandExt}}, process::{Command, exit}, time::SystemTime};

/// Some(exit code) if the server handled the edit.
fn ask(p: &Plan) -> Option<i32> {
    // Socket paths are limited to about 100 bytes, so go through the open directory.
    let dir = fs::File::open(&p.state).ok()?; let mut s = UnixStream::connect(format!("/proc/self/fd/{}/socket", dir.as_raw_fd())).ok()?;
    let t: String = p.edits.iter().map(|k| format!("{k}\0")).collect(); s.write_all(&(t.len() as u32).to_le_bytes()).ok()?; s.write_all(t.as_bytes()).ok()?;
    let mut r = vec![]; s.read_to_end(&mut r).ok()?; let (code, messages) = r.split_first()?;
    if *code > 1 { return None; } let _ = std::io::stderr().write_all(messages); Some(*code as i32)
}
/// A library whose own source is that of its kept build, because Cargo only runs it for a dependency or because an edit was
/// taken back.
fn unchanged(p: &Plan) -> Option<()> {
    if !p.lib { return None; } for i in plan::inputs(&p.state)? { if fs::read(&i.path).ok()? != fs::read(&i.copy).ok()? { return None; } }
    let _turn = p.lock()?; let part = p.state.join("again"); let _ = fs::remove_file(&part); fs::hard_link(p.state.join("rlib"), &part).ok()?; fs::rename(&part, &p.out).ok()?;
    let _ = fs::remove_file(&part); fs::File::options().write(true).open(&p.out).ok()?.set_modified(SystemTime::now()).ok()?; p.publish(false)?; let _ = std::io::stderr().write_all(&fs::read(p.state.join("warnings")).ok()?); Some(())
}
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect(); let mut c = Command::new(&a[0]);
    if let Some(p) = plan::plan(&a) {
        if let Some(p) = p.kept() { if let Some(code) = unchanged(&p).map(|_| 0).or_else(|| ask(&p)) { if code == 0 { p.announce(); } exit(code); } }
        c = Command::new(plan::compiler().expect("own path")); c.arg(&a[0]);
    } else { plan::forget(&a[1..]); }
    let e = c.args(&a[1..]).exec(); eprintln!("edit-only: {e}"); exit(1)
}
