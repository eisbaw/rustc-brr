type Next = unsafe extern "C" fn(*mut u64, usize, *mut u64);
extern "C" {
    #[link_name = "SYMBOL_factory"]
    fn make_iter(input: *const u64, unused: usize, output: *mut u64);
    #[link_name = "SYMBOL_closure"]
    fn step(input: *mut u64, unused: usize, output: *mut u64);
}

// Keep the original borrow alive across calls, even when two streams are
// interleaved. The device code must choose the correct function address.
struct Stream<'a, I> {
    tail: &'a str,
    reference: I,
    state: [u64; 3],
    count: usize,
}

fn stream(s: &str) -> Stream<'_, impl Iterator<Item = Token> + '_> {
    let input = [s.as_ptr() as u64, s.len() as u64];
    let mut state = [u64::MAX; 3];
    unsafe { make_iter(input.as_ptr(), 0, state.as_mut_ptr()) };
    assert_eq!(state, [input[0], input[1], step as *const () as u64]);
    Stream {
        tail: s,
        reference: tokenize(s),
        state,
        count: 0,
    }
}

impl<I: Iterator<Item = Token>> Stream<'_, I> {
    fn check(&mut self) -> bool {
        let mut actual = [u64::MAX; WORDS];
        assert_eq!(self.state[2], step as *const () as u64);
        unsafe {
            let next: Next = std::mem::transmute(self.state[2]);
            next(self.state.as_mut_ptr(), 0, actual.as_mut_ptr());
        }
        let expected = match self.reference.next() {
            Some(t) => {
                assert!(t.len > 0);
                self.tail = &self.tail[t.len..];
                self.count += 1;
                packed(t)
            }
            None => [0; WORDS],
        };
        assert_eq!(actual, expected, "token #{}", self.count);
        assert_eq!(
            self.state,
            [
                self.tail.as_ptr() as u64,
                self.tail.len() as u64,
                step as *const () as u64
            ]
        );
        actual[7] != 0
    }
}
fn iter_check() {
    let mut total = 0;
    for (a, b) in [
        ("", "++"),
        ("r#λ + /* β */ 0x23", r####"br##"λ"##xyz 2e+3 'life"####),
        (include_str!("src/lib.rs"), include_str!("src/cursor.rs")),
        (include_str!("src/unescape.rs"), "\0'δ' // test"),
    ] {
        let mut first = stream(a);
        let mut second = stream(b);
        loop {
            let l = first.check();
            let r = second.check();
            if !l && !r {
                break;
            }
        }
        assert!(!first.check() && !second.check());
        total += first.count + second.count;
    }
    let mut guard = stream("+++++++++++++++++");
    while guard.check() {}
    assert!(!guard.check());
    eprintln!("iterator {} {} {}", total, guard.count, guard.tail.len());
}
