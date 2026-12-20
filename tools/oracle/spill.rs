#![no_std]

// Keep twelve distinct values live across a call. x19..x28 cannot hold all of them.
fn inc(x: u64) -> u64 { x + 1 }

#[no_mangle]
pub extern "C" fn gpu_entry(mut x: u64, n: u64) -> u64 {
    let a = 1u64;
    let b = 2u64;
    let c = 3u64;
    let d = 4u64;
    let e = 5u64;
    let f = 6u64;
    let g = 7u64;
    let h = 8u64;
    let i = 9u64;
    let j = 10u64;
    let k = 11u64;
    let l = 12u64;
    x = inc(x);
    x += a;
    x += b;
    x += c;
    x += d;
    x += e;
    x += f;
    x += g;
    x += h;
    x += i;
    x += j;
    x += k;
    x += l;
    x + n
}
