extern "C" {
    fn gpu_entry(x: u64, n: u64) -> u64;
}

fn main() {
    let mut args = pico_args::Arguments::from_env();
    let x = args.free_from_str().unwrap();
    let n = args.free_from_str().unwrap();
    // Both arguments and the return value are u64 with the C calling convention.
    let value = unsafe { gpu_entry(x, n) };
    println!("{}", value + u64::from(bench_input::BIAS));
}
