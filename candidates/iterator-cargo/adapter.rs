extern "C" {
    #[link_name = "GPU_ENTRY"]
    fn native_tokenize(ptr: *const u8, len: usize, state: *mut u64);
    #[link_name = "GPU_NEXT"]
    fn native_next(state: *mut u64, out: *mut u64) -> u64;
}

// Only the generated functions may access the captured slice. Keep its
// input lifetime on the returned iterator even though the ABI erases it.
VISIBILITY fn tokenize(input: &str) -> impl Iterator<Item = Token> + '_ {
    let mut state = [0; 2];
    unsafe { native_tokenize(input.as_ptr(), input.len(), state.as_mut_ptr()) };
    std::iter::from_fn(move || {
        let mut row = [0; 7];
        match unsafe { native_next(state.as_mut_ptr(), row.as_mut_ptr()) } {
            0 => None,
            1 => Some(decode(row)),
            _ => panic!("invalid native iterator discriminant"),
        }
    })
}
