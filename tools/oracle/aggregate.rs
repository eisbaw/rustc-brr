#![no_std]

#[no_mangle]
pub extern "C" fn gpu_entry(x: u64, n: u64) -> u64 {
    let pair = (x, n);
    if pair.0 < pair.1 { pair.1 } else { pair.0 }
}
