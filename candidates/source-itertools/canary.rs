// A leaf with no prologue sees the frame pointer of the GPU7 caller.
// Check the first link before following it into the parent.
std::arch::global_asm!(
    ".global frame_walk",
    "frame_walk:",
    "ldp x9, x10, [x29]",
    "stp x29, x10, [x0]",
    "sub x11, x9, x29",
    "cmp x11, #4095",
    "b.hi 1f",
    "ldr x10, [x9, #8]",
    "stp x9, x10, [x0, #16]",
    "1: mov x0, #256",
    "ret",
);
unsafe extern "Rust" {
    safe fn frame_walk(out: &mut [usize; 4]) -> usize;
}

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
    let mut frames = [0; 4];
    assert_eq!(large::outer(frame_walk, &mut frames, 1), 256 ^ 254);
    let [fp, caller, parent, grandparent] = frames;
    assert!(fp < parent && parent - fp < 4096 && (fp | parent) & 15 == 0);
    assert!((large::outer as *const () as usize..large::outer as *const () as usize + 4096)
            .contains(&caller));
    assert!(grandparent != 0 && grandparent != caller && grandparent & 3 == 0);

    std::panic::set_hook(Box::new(|_| {}));
    let failure = std::panic::catch_unwind(|| {
        large::outer(|_| panic!("walk"), &mut [0; 4], 1)
    });
    assert!(failure.is_err());
}
