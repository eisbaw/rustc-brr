fn main() {
    let mut args = pico_args::Arguments::from_env();
    let count: u64 = args.value_from_str(["-n", "--count"]).unwrap();
    let label: String = args.free_from_str().unwrap();
    assert!(args.finish().is_empty());
    let value = count * label.len() as u64;
    println!("{}", value + u64::from(bench_input::BIAS));
}
