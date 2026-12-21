// The external caller owns the catch. Its callback unwinds through GPU-compiled code.
#[inline(never)]
pub fn catch(f: fn()) {
    assert!(std::panic::catch_unwind(f).is_err());
    eprintln!("caught");
}
