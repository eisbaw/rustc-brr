#!/usr/bin/env bash
# tests.sh RUSTC: which errors are still reported with -Zskip-dep-borrowck -Zskip-dep-checks, in own crates and in dependencies (--cap-lints allow)?
set -u; R=$(realpath "$1"); D=$(mktemp -d); trap 'rm -r "$D"' EXIT; cd "$D" || exit 1; bad=0
# shellcheck disable=SC2206
F=(--edition=2024 -Zunstable-options --jobs-frontend=8 -Zskip-dep-borrowck -Zskip-dep-checks ${FLAGS:-}); export RUSTC_BOOTSTRAP=1
# shellcheck disable=SC2086
echo 'fn main() {}' > empty.rs; "$R" "${F[@]}" empty.rs || { echo "this compiler does not work at all" >&2; exit 1; }
# name, whether a dependency with this error passes, and the source
t() { printf '%s\n' "$3" > "$1.rs"
  for c in "" --cap-lints=warn --cap-lints=allow; do want=1; [ "$c" = --cap-lints=allow ] && [ "$2" = passes ] && want=0
    # shellcheck disable=SC2086
    "$R" "${F[@]}" --crate-type=lib $c "$1.rs" > o 2>&1; got=$?; [ $got = $want ] && ! grep -q 'panicked at\|internal compiler' o || { bad=$((bad+1)); echo "WRONG: $1 with '$c' ends with $got, not $want: $(head -2 o)"; }; done; }
t borrow passes 'pub fn f() -> usize { let mut v = vec![1]; let r = &v; v.push(2); r.len() }'
t wf passes 'pub struct R<T: Copy>(T); pub struct Q(pub R<String>);'
t signature passes 'pub trait T { fn f(&self, x: u32); } impl T for u8 { fn f(&self, x: u64) {} }'
t unsafety passes 'pub fn f(p: *const u8) -> u8 { *p }'
t opaque fails 'pub fn it() -> impl Iterator<Item = u32> { let v = vec![1u32]; v.iter().map(|y| y + 1) }'
t assertion fails 'const _: () = assert!(std::mem::size_of::<usize>() == 3, "never");'
t private fails 'mod m { pub struct S { x: u32 } impl S { pub fn new() -> S { S { x: 1 } } } } pub fn f() -> u32 { m::S::new().x }'
t private-literal fails 'mod m { pub struct S { x: u32 } } pub fn f() -> m::S { m::S { x: 1 } }'
t private-pattern fails 'mod m { pub struct S { x: u32 } impl S { pub fn new() -> S { S { x: 1 } } } } pub fn f() -> u32 { let m::S { x } = m::S::new(); x }'
t private-type fails 'mod m { struct P; pub trait T { type A; } impl T for u8 { type A = P; } }'
t supertrait passes 'pub trait A {} pub trait B: A {} impl B for u8 {}'
t moved passes 'pub fn f(s: String) -> (String, String) { (s, s) }'
t types fails 'pub fn f() -> u8 { "a" }'
t arms fails 'pub fn f(x: Option<u8>) -> u8 { match x { Some(y) => y } }'
t coherence fails 'pub trait T {} impl<X> T for X {} impl T for u8 {}'
t orphan fails 'impl std::fmt::Display for Vec<u8> { fn fmt(&self, _: &mut std::fmt::Formatter<'"'"'_>) -> std::fmt::Result { Ok(()) } }'
cat > good.rs <<'E2'
#![allow(unused)]
pub fn it<'a>(x: &'a [u32]) -> impl Iterator<Item = u32> + 'a { x.iter().map(|y| y + 1) }
pub async fn a(x: &str) -> usize { b(x).await + 1 }
async fn b(x: &str) -> usize { x.len() }
pub fn closures() -> usize { let mut n = 0; let mut f = |k: usize| { n += k; n }; f(1); f(2) }
pub const fn c(x: u32) -> u32 { x * 2 }
pub static T: [u32; c(2) as usize] = [c(1); 4];
pub struct Flag<const B: bool>; // the type of the argument below is only known after the signatures have been looked at
pub trait Tr { type A: Default; type O; fn m(&self) -> Self::A; }
impl Tr for u8 { type A = u16; type O = Flag<true>; fn m(&self) -> u16 { let dead = 1; *self as u16 } }
E2
echo 'fn main() { println!("{} {} {:?} {} {}", good::it(&[1, 2]).sum::<u32>(), good::closures(), good::T, good::Tr::m(&3u8), size_of_val(&good::a("abc"))); }' > user.rs
for c in "" --cap-lints=allow; do
  # shellcheck disable=SC2086
  "$R" "${F[@]}" --crate-type=lib $c good.rs && "$R" "${F[@]}" --extern good=libgood.rlib user.rs && ./user > "out.$c" || bad=$((bad+1)); mv user "user.$c"; done
cmp out. out.--cap-lints=allow && cmp user. user.--cap-lints=allow || bad=$((bad+1)); echo "$bad wrong"; [ "$bad" = 0 ]
