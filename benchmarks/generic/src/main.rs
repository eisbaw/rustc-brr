use itertools::Itertools;

fn main() {
    let n: u32 = std::env::args().nth(1).unwrap().parse().unwrap();
    let value = (1..=n)
        .tuple_combinations::<(_, _, _)>()
        .filter(|(a, b, c)| a * a + b * b == c * c)
        .map(|(a, b, c)| u64::from(a + b + c))
        .unique()
        .sorted()
        .take(10)
        .sum::<u64>();
    println!("{}", value + u64::from(bench_input::BIAS));
}
