use std::time::Instant;

extern "C" {
    fn gpu_entry(x: u64, n: u64) -> u64;
}

fn main() {
    let count = std::env::args().nth(1).unwrap().parse::<u64>().unwrap();
    let mut checksum = 0u64;
    let start = Instant::now();
    for i in 0..count {
        // The driver is identical across modes. Each object supplies this C ABI.
        let value = unsafe { gpu_entry(i % 31, 17) };
        checksum = checksum.rotate_left(5) ^ value;
    }
    println!("{checksum} {}", start.elapsed().as_nanos());
}
