// The AArch64 ABI passes the indirect result pointer in x8. Force the
// output into a guarded region, including 320 bytes before the buffer.
fn main() {
    let source: [u8; 320] = std::array::from_fn(|i| (i * 3 + 5) as u8);
    let mut buffer = [0xA7u8; 960];
    unsafe {
        std::arch::asm!(
            "bl {take}",
            take = sym large::take,
            in("x0") source.as_ptr(),
            in("x8") buffer.as_mut_ptr().add(320),
            clobber_abi("C")
        );
    }
    assert_eq!(buffer[..320], [0xA7; 320]);
    assert_eq!(buffer[320..640], source);
    assert_eq!(buffer[640..], [0xA7; 320]);
}
