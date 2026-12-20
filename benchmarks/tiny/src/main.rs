fn main() {
    let n: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let value = (1..=n).sum::<u64>();
    println!("{}", value + u64::from(bench_input::BIAS));
}
