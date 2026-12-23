"""Write a binary that calls every public fiat-crypto function and prints a checksum per module,
or with --speed one that times every function. Usage: consumer.py CRATE_DIR OUT_DIR [--speed]"""
import re, sys, pathlib
crate, out = map(pathlib.Path, sys.argv[1:3])
speed = '--speed' in sys.argv
(out/'src').mkdir(parents=True, exist_ok=True)
(out/'Cargo.toml').write_text(f'''[package]
name = "fiat-app"
version = "0.1.0"
edition = "2021"
[dependencies]
fiat-crypto = {{ path = "{crate.resolve()}" }}
[workspace]
''')
mods = re.findall(r'pub mod (\w+);', (crate/'src/lib.rs').read_text())
body, count = [], 0
for m in mods:
    text = (crate/'src'/f'{m}.rs').read_text()
    aliases = dict(re.findall(r'pub type (\w+) = ([^;]+);', text))
    structs = {n: (t, int(k)) for n, t, k in re.findall(r'pub struct (\w+)\(pub \[(\w+); (\d+)\]\);', text)}
    lines = []
    for name, params in re.findall(r'pub const fn (\w+)\((.*?)\) \{', text):
        count += 1
        pre, args, post = [], [], []
        fixed, hold = [], []
        for i, p in enumerate(params.split(', ')):
            pn, ty = p.replace('mut out', 'out').split(': ', 1)
            mutable = ty.startswith('&mut ')
            t = ty.replace('&mut ', '').replace('&', '')
            v = f'a{i}'
            arr = re.fullmatch(r'\[(\w+); (\d+)\]', t)
            if t in structs or (t in aliases and aliases[t].startswith('[')) or arr:
                if t in structs: el, k = structs[t]; wrap = f'{m}::{t}'
                else:
                    a = arr or re.fullmatch(r'\[(\w+); (\d+)\]', aliases[t]); el, k = a[1], int(a[2]); wrap = ''
                el = aliases.get(el, el)
                init = f'core::array::from_fn::<{el}, {k}, _>(|_| r.next() as {el})' if not mutable else f'[0 as {el}; {k}]'
                pre.append(f'let {"mut " if mutable else ""}{v} = {wrap}({init});' if wrap else f'let {"mut " if mutable else ""}{v} = {init};')
                args.append(('&mut ' if mutable else '&') + v)
                if mutable: post.append(f'for x in {v}{".0" if wrap else ""} {{ h.add(x as u64); }}')
            else:
                el = aliases.get(t, t)
                if mutable: pre.append(f'let mut {v}: {el} = 0;'); args.append(f'&mut {v}'); post.append(f'h.add({v} as u64);')
                else: args.append(f'r.next() as {el}' if el not in ('u8','i8') or 'u1' not in t else f'(r.next() & 1) as {el}')
            if args[-1].startswith('&'): fixed.append(args[-1])
            else: hold.append(f'let s{i} = {args[-1]};'); fixed.append(f's{i}')
        if speed:
            # Arguments stay opaque and outputs observed, so neither compiler can drop or hoist the call.
            call = f'{m}::{name}({", ".join(a if a.startswith("&mut") else f"black_box({a})" for a in fixed)}); ' + ' '.join(f'black_box(&{a});' for a in fixed if a.startswith('&mut'))
            lines.append(f'    {{ {" ".join(pre)} {" ".join(hold)} time("{m}::{name}", || {{ {call} }}); }}')
        else:
            lines.append(f'    {{ {" ".join(pre)} {m}::{name}({", ".join(args)}); {" ".join(post)} }}')
    body.append(f'fn run_{m}(r: &mut Rng, {"_h" if speed else "h"}: &mut Hash) {{\n' + '\n'.join(lines) + '\n}\n')
main = '''use fiat_crypto::*;
struct Rng(u64);
impl Rng { #[inline(never)] fn next(&mut self) -> u64 { self.0 ^= self.0 << 13; self.0 ^= self.0 >> 7; self.0 ^= self.0 << 17; self.0 } }
struct Hash(u64);
impl Hash { #[inline(never)] fn add(&mut self, x: u64) { self.0 = (self.0 ^ x).wrapping_mul(0x100000001b3); } }
''' + ''.join(body) + '''fn main() {
    let rounds: u64 = std::env::args().nth(1).map_or(1, |s| s.parse().unwrap());
    let mut r = Rng(0x9e3779b97f4a7c15);
''' + ''.join(f'    let mut h = Hash(0xcbf29ce484222325); for _ in 0..rounds {{ run_{m}(&mut r, &mut h); }} println!("{m} {{:016x}}", h.0);\n' for m in mods) + '}\n'
if speed:
    main = '''use std::hint::black_box;
fn time(name: &str, mut f: impl FnMut()) {
    // Best of many short batches, in picoseconds per call.
    let mut n = 1u32;
    loop {
        let t = std::time::Instant::now();
        for _ in 0..n { f(); }
        if t.elapsed().as_nanos() > 20_000 { break; }
        n *= 2;
    }
    let mut best = u128::MAX;
    for _ in 0..60 {
        let t = std::time::Instant::now();
        for _ in 0..n { f(); }
        best = best.min(t.elapsed().as_nanos() * 1000 / n as u128);
    }
    println!("{name} {best}");
}
''' + main
(out/'src/main.rs').write_text(main)
print(count, 'functions', len(mods), 'modules')
