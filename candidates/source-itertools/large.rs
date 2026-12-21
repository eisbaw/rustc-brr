#[inline(never)]
pub fn take(a: &[u8; 320]) -> [u8; 320] {
    *a
}

pub type Walk = fn(&mut [usize; 4]) -> usize;

#[inline(never)]
pub fn inner(walk: Walk, output: &mut [usize; 4], a: usize, b: usize, c: usize, d: usize,
             e: usize, f: usize, g: usize, h: usize) -> usize {
    let tag = walk(output);
    tag ^ a ^ b ^ c ^ d ^ e ^ f ^ g ^ h
}

#[inline(never)]
pub fn outer(walk: Walk, output: &mut [usize; 4], seed: usize) -> usize {
    let value = inner(walk, output, seed, 2, 4, 8, 16, 32, 64, 128);
    value ^ seed
}
