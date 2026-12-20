#![no_std]

#[no_mangle]
pub extern "C" fn gpu_entry(mut x: u64, n: u64) -> u64 {
    let slot = &mut x;
    *slot += n;
    x
}
