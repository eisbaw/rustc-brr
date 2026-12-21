// GX10 Linux AArch64. Python uses the same CLOCK_MONOTONIC time base.
use std::hint::black_box;
use std::io::Write;

fn now_ns() -> u64 {
    unsafe extern "C" {
        fn clock_gettime(id: i32, ts: *mut [i64; 2]) -> i32;
    }
    let mut stamp = [0; 2];
    // SAFETY: Linux LP64 timespec consists of two consecutive signed longs.
    assert_eq!(unsafe { clock_gettime(1, &mut stamp) }, 0);
    (stamp[0] * 1_000_000_000 + stamp[1]) as u64
}

fn main() {
    let entered = now_ns();
    let mut args = std::env::args().skip(1);
    let repeat: usize = args.next().unwrap().parse().unwrap();
    let seed: u64 = args.next().unwrap().parse().unwrap();
    let mutate = args.next().as_deref() == Some("mutate");
    let (start, stop, mut values) = workload(repeat, seed);
    if mutate {
        values[0] ^= 1;
    }
    let checksum = values.iter().fold(0u64, |sum, x| sum.rotate_left(7) ^ x);
    let bytes: Vec<_> = values.into_iter().flat_map(u64::to_le_bytes).collect();
    let writing = now_ns();
    let mut pipe = std::io::stdout().lock();
    pipe.write_all(&bytes).unwrap();
    pipe.flush().unwrap();
    let done = now_ns();
    eprintln!("{entered} {start} {stop} {writing} {done} {checksum}");
}
