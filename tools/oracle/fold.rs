#![no_std]

#[no_mangle]
pub extern "C" fn gpu_entry(x: u64, n: u64) -> u64 {
    let _unused = x + n;
    let wide = 0x1234_5678_9abc_def0u64 + 9;
    if x < n { x + wide } else { n - wide }
}
