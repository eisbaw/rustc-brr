// Daily stock simulation. Returns unfilled orders and updates inventory in place.
pub fn simulate(stock: &mut u64, days: u64, capacity: u64) -> u64 {
    let mut day = 0u64;
    let mut lost = 0u64;
    while day < days {
        let peak = (day & 7) == 5;
        let mut shift = 0u64;
        while shift < 3 {
            let demand = requested(day, shift, peak);
            lost += dispatch(stock, demand);
            shift += 1;
        }
        if *stock < (capacity & 31) {
            restock(stock, minimum(capacity, day + 13), capacity);
        }
        day += 1;
    }
    lost
}

fn minimum(a: u64, b: u64) -> u64 {
    if a < b { a } else { b }
}

pub fn requested(day: u64, shift: u64, peak: bool) -> u64 {
    let fixed: u64;
    if peak {
        fixed = 9;
    } else {
        fixed = 2;
    }
    fixed + ((day * 3 + shift) & 7)
}

fn dispatch(stock: &mut u64, demand: u64) -> u64 {
    let available = minimum(*stock, demand);
    *stock -= available;
    demand - available
}

fn restock(stock: &mut u64, shipment: u64, limit: u64) {
    let destination = stock;
    *destination = minimum(*destination + shipment, limit);
}

pub fn projection(start: &u64, years: usize, cap: u64) -> u64 {
    let mut stock = *start;
    let mut y = 0usize;
    while y < years {
        stock = minimum(stock * 2 + 1, cap);
        y += 1;
    }
    stock
}

pub fn cycle(mut inventory: u32, mut reserve: u32) -> u32 {
    while reserve > 0 {
        inventory = inventory * 3 + reserve;
        reserve -= 1;
    }
    inventory
}
