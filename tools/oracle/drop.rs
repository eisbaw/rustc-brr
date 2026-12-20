#![no_std]

struct Guard<'a>(&'a mut u64);

impl Drop for Guard<'_> {
    fn drop(&mut self) {
        *self.0 += 1;
    }
}

#[no_mangle]
pub extern "C" fn gpu_entry(mut x: u64, n: u64) -> u64 {
    {
        let _guard = Guard(&mut x);
    }
    x + n
}
