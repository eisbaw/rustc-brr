extern "C" {
    fn gpu_entry(x: u64, n: u64) -> u64;
}

fn main() {
    let mut args = std::env::args().skip(1).map(|s| s.parse::<u64>().unwrap());
    let (x, n) = (args.next().unwrap(), args.next().unwrap());
    // Both objects expose this exact C ABI with no pointer arguments.
    println!("{}", unsafe { gpu_entry(x, n) });
}
