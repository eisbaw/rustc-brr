#[inline(never)]
fn product(x: u64, y: u64) -> (u64, u64) {
    let (value, overflow) = (x.wrapping_add(1)).overflowing_mul(y);
    (value, overflow as u64)
}

fn main() {
    let x = std::env::args().nth(1).unwrap().parse().unwrap();
    let y = std::env::args().nth(2).unwrap().parse().unwrap();
    let (value, overflow) = product(x, y);
    println!("{} {}", value, overflow);
}
