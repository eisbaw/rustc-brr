fn main() {
    for cap in [0u64, 1, 23, 31, 32, 99, 4095, u64::MAX] {
        for days in [0u64, 1, 2, 6, 12, 31, 84, 365] {
            for start in [0u64, cap, 9, 21, 64, u64::MAX] {
                let mut stock = start;
                let lost = subject::simulate(&mut stock, days, cap);
                let projection = subject::projection(&start, days as usize, cap);
                let cycle = subject::cycle(start as u32, days as u32);
                let demand = subject::requested(days, start, days > 3);
                println!("{stock} {lost} {projection} {cycle} {demand}");
            }
        }
    }
}
