// The wrapper prepends the locked crate's declarations and substitutes the
// checked entry and visibility. Only ABI conversion belongs on this side.
extern "C" {
    #[link_name = "GPU_ENTRY"]
    fn native_token(ptr: *const u8, len: usize, out: *mut u64);
}

VISIBILITY fn first_token(input: &str) -> Token {
    assert!(!input.is_empty(), "native first_token needs nonempty input");
    let mut row = [0; 7];
    // The pinned AArch64 entry reads this UTF-8 slice and returns seven
    // aligned u64 slots. Neither pointer escapes the call.
    unsafe { native_token(input.as_ptr(), input.len(), row.as_mut_ptr()) };
    decode(row)
}
