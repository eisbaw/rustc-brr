use subject::UnicodeXID;

const VERSION: (u64, u64, u64) = subject::UNICODE_VERSION;
fn classify<T: UnicodeXID + Copy>(value: T) -> (bool, bool) {
    (value.is_xid_start(), value.is_xid_continue())
}
fn main() {
    assert_eq!(VERSION, (16, 0, 0));
    assert_eq!(classify('α'), (true, true));
    assert_eq!(classify('\u{301}'), (false, true));
}
