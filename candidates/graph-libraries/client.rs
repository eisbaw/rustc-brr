//! Both generated declarations must participate in stock constant evaluation.
use unicode_xid::UnicodeXID;

const BIAS: usize = bench_input::BIAS as usize;
const VERSION: (u64, u64, u64) = unicode_xid::UNICODE_VERSION;
const DATA: [u8; BIAS] = [17; BIAS];

fn classify<T: UnicodeXID + Copy>(value: T) -> u8 {
    u8::from(value.is_xid_start()) | (u8::from(value.is_xid_continue()) << 1)
}

fn main() {
    assert_eq!(VERSION, (16, 0, 0));
    // Cover a singleton in each table, its neighbors, ASCII and a combining mark.
    let values = ['a', '\u{a9}', '\u{aa}', '\u{ab}', '\u{301}', 'α', char::MAX];
    println!("{} {:?}", DATA.len(), values.map(classify));
}
