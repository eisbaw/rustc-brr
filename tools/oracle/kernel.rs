#![no_std]

fn choose<T: Copy>(flag: bool, a: T, b: T) -> T {
    if flag { a } else { b }
}

fn step(x: u64) -> u64 {
    choose(x < 10, x + 3, x - 2)
}

#[no_mangle]
pub extern "C" fn gpu_entry(mut x: u64, mut n: u64) -> u64 {
    while n > 0 {
        x = step(x);
        n -= 1;
    }
    x
}
