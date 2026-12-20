// Additional scalar coverage for O3 trace optimization and direct lowering.
pub fn eq(x: u8) -> bool { x == 3 }
pub fn ne(x: u8) -> bool { x != 255 }
pub fn ge(x: u8) -> bool { x >= 127 }
pub fn classify(x: u64, y: u64) -> u64 {
    if x == y { 11 } else if x >= y { 13 } else if x != 0 && x <= y { 17 } else { 23 }
}
