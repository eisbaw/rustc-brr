fn main() {
    let n: u64 = std::env::args().nth(1).unwrap().parse().unwrap();
    let sum: u64 = (1..=n).sum();
    println!("{sum}");
}
