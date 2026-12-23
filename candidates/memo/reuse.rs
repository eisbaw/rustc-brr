//! How much of a crate's source would a per-function store keep across real commits? Usage: reuse REPO COMMITS
#![feature(rustc_private)]
#![allow(dead_code)]
extern crate rustc_lexer; extern crate rustc_driver;
#[path = "../edit-only/source.rs"] mod source;
use std::{collections::{HashMap, HashSet}, process::Command};
fn git(repo: &str, a: &[&str]) -> Vec<u8> { Command::new("git").arg("-C").arg(repo).args(a).output().unwrap().stdout }
/// Text without comments and spacing.
fn norm(t: &str) -> String { let (mut o, mut at) = (String::new(), 0); for k in rustc_lexer::tokenize(t, rustc_lexer::FrontmatterAllowed::No) { let e = at + k.len as usize; if !matches!(k.kind, rustc_lexer::TokenKind::Whitespace | rustc_lexer::TokenKind::LineComment { .. } | rustc_lexer::TokenKind::BlockComment { .. }) { o.push_str(&t[at..e]); o.push(' '); } at = e; } o }
struct Tree { bodies: HashMap<String, (HashSet<String>, usize)>, iface: HashMap<String, String> }
fn krate(p: &str) -> String { let v: Vec<&str> = p.split('/').collect(); if v[0] == "crates" { format!("{}/{}", v[0], v[1]) } else { "root".into() } }
fn main() {
    let a: Vec<String> = std::env::args().collect(); let (repo, n) = (&a[1], &a[2]);
    let log = String::from_utf8(git(repo, &["log", "--no-merges", "--format=%H", "-n", n, "--", "crates/**/*.rs", "crates/*.rs"])).unwrap();
    let mut cache: HashMap<String, (Vec<String>, String)> = HashMap::new();
    let (mut kept, mut total, mut plain_only, mut files_kept, mut crates_kept, mut commits, mut touched) = (0f64, 0f64, 0, 0f64, 0f64, 0, vec![]);
    let mut per = vec![];
    for c in log.lines() {
        let mut tree = |rev: &str| -> Vec<(String, Vec<String>, String)> {
            let l = String::from_utf8(git(repo, &["ls-tree", "-r", rev, "crates"])).unwrap(); let mut out = vec![];
            for x in l.lines().filter(|x| x.ends_with(".rs")) { let (m, p) = x.split_once('\t').unwrap(); let h = m.split(' ').nth(2).unwrap().to_string();
                let e = cache.entry(h.clone()).or_insert_with(|| { let t = String::from_utf8_lossy(&git(repo, &["cat-file", "blob", &h])).into_owned(); let f = source::functions(&t); let mut rest = String::new(); let mut at = 0; let mut b = vec![];
                    for f in &f { rest.push_str(&t[at..f.body.0]); b.push(norm(&t[f.all.0..f.all.1])); at = f.body.1; } rest.push_str(&t[at..]); (b, norm(&rest)) });
                out.push((p.to_string(), e.0.clone(), e.1.clone())); }
            out };
        let (new, old) = (tree(c), tree(&format!("{c}^"))); if old.is_empty() { continue; }
        let had: HashSet<&String> = old.iter().flat_map(|x| &x.1).collect(); let o: HashMap<&String, &(String, Vec<String>, String)> = old.iter().map(|x| (&x.0, x)).collect();
        let size = |v: &[String]| v.iter().map(|s| s.len()).sum::<usize>() as f64;
        let all: f64 = new.iter().map(|x| size(&x.1)).sum(); let k: f64 = new.iter().flat_map(|x| &x.1).filter(|b| had.contains(b)).map(|b| b.len()).sum::<usize>() as f64;
        let same = |x: &(String, Vec<String>, String)| o.get(&x.0).is_some_and(|y| y.1 == x.1 && y.2 == x.2);
        let fk: f64 = new.iter().filter(|x| same(x)).map(|x| size(&x.1)).sum(); let dirty: HashSet<String> = new.iter().filter(|x| !same(x)).map(|x| krate(&x.0)).collect();
        let ck: f64 = new.iter().filter(|x| !dirty.contains(&krate(&x.0))).map(|x| size(&x.1)).sum();
        if dirty.is_empty() { continue; } // comments or spacing only
        let iface = new.iter().all(|x| o.get(&x.0).is_some_and(|y| y.2 == x.2)) && new.len() == old.len();
        commits += 1; plain_only += iface as usize; kept += k; total += all; files_kept += fk; crates_kept += ck; touched.push(new.iter().flat_map(|x| &x.1).filter(|b| !had.contains(b)).count()); per.push(1.0 - k / all);
    }
    touched.sort(); per.sort_by(f64::total_cmp); let m = touched.len();
    println!("{commits} commits that change code\nfunction text already seen in the parent commit: {:.2}%\nin unchanged files: {:.1}%\nin unchanged crates (dependents not counted): {:.1}%\nnew functions per commit: median {} p90 {} max {}\ncommits with no change outside function bodies: {:.0}%\nchanged share per commit: median {:.3}% p90 {:.2}%", 100. * kept / total, 100. * files_kept / total, 100. * crates_kept / total, touched[m / 2], touched[m * 9 / 10], touched[m - 1], 100. * plain_only as f64 / commits as f64, 100. * per[m / 2], 100. * per[m * 9 / 10]);
}
