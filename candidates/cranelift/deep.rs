// how deep can this recursion go on 8 MB of stack?
#[derive(Clone, Debug)] pub enum T { Leaf(u64, String), Node(Box<T>, Vec<T>, Option<u32>) }
#[inline(never)] pub fn walk(t: &T, depth: u64, out: &mut Vec<String>) -> Result<u64, String> {
    let here = &depth as *const _ as usize; LOW.with(|l| if here < l.get() { l.set(here) });
    match t {
        T::Leaf(n, s) if *n > 3 => { let a = format!("{s}{n}"); let b = a.chars().rev().collect::<String>(); out.push(b.clone()); Ok(b.len() as u64 + *n) }
        T::Leaf(n, s) => s.parse::<u64>().map(|x| x + n).map_err(|e| format!("{e:?} at {depth}")),
        T::Node(l, r, o) => { let mut x = walk(l, depth + 1, out)?; for (i, c) in r.iter().enumerate() { x += walk(c, depth + 1, out)? * (i as u64 + 1); } if let Some(o) = o { x ^= u64::from(*o); } let y = x.checked_mul(3).ok_or_else(|| "too large".to_string())?; Ok(y % 1000003) } } }
thread_local!(static LOW: std::cell::Cell<usize> = const { std::cell::Cell::new(usize::MAX) });
fn main() { let mut t = T::Leaf(9, "a".into()); for i in 0..200 { t = T::Node(Box::new(t), vec![T::Leaf(5, "x".into())], Some(i)); } let top = 0u8; let mut o = vec![]; let r = walk(&t, 0, &mut o); println!("{:?} {} bytes of stack for each level", r, (&top as *const _ as usize - LOW.with(|l| l.get())) / 201); }
