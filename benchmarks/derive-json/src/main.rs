use serde::{Deserialize, Serialize};

#[derive(Deserialize, Serialize, PartialEq, Debug)]
struct Batch {
    lengths: Vec<u64>,
    copies: u64,
}

fn main() {
    let batch: Batch = serde_json::from_str(&std::env::args().nth(1).unwrap()).unwrap();
    let encoded = serde_json::to_string(&batch).unwrap();
    assert_eq!(batch, serde_json::from_str(&encoded).unwrap());
    let value = batch.lengths.iter().sum::<u64>() * batch.copies;
    println!("{}", value + u64::from(bench_input::BIAS));
}
