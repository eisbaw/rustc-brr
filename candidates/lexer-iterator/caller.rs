// A stock client and an ABI-only client of the same constructor and next operation.
use std::hint::black_box;

type Row = [u64; 7];

#[cfg(pristine)]
#[allow(dead_code)]
#[path = "../lexer-token/caller.rs"]
mod reference;

#[cfg(pristine)]
fn tokens(input: &str) -> impl Iterator<Item = Row> + '_ {
    rustc_lexer::tokenize(input).map(reference::fields)
}

#[cfg(not(pristine))]
extern "C" {
    fn gpu_tokenize(ptr: *const u8, len: usize, state: *mut u64);
    fn gpu_iterator_next(state: *mut u64, out: *mut u64) -> u64;
}

#[cfg(not(pristine))]
#[no_mangle]
extern "C" fn gpu_xid_start(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_start(char::from_u32(c).unwrap()) as u64
}

#[cfg(not(pristine))]
#[no_mangle]
extern "C" fn gpu_xid_continue(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_continue(char::from_u32(c).unwrap()) as u64
}

#[cfg(not(pristine))]
fn tokens(input: &str) -> impl Iterator<Item = Row> + '_ {
    let mut state = [0; 2];
    // State owns the pointer and byte length of a subslice. The return
    // lifetime prevents this caller from using it after input expires.
    unsafe { gpu_tokenize(input.as_ptr(), input.len(), state.as_mut_ptr()) };
    assert_eq!(state, [input.as_ptr() as u64, input.len() as u64]);
    std::iter::from_fn(move || {
        let mut row = [u64::MAX; 7];
        match unsafe { gpu_iterator_next(state.as_mut_ptr(), row.as_mut_ptr()) } {
            0 => None,
            1 => Some(row),
            _ => panic!("bad Option discriminant"),
        }
    })
}

pub fn main() {
    let rounds: u32 = std::env::args().nth(1).map(|x| x.parse().unwrap()).unwrap_or(1);
    let inputs = [
        ("", "a"),
        ("fn main() { let answer = 42; }", "αβ á"),
        ("/* /* */x*/ let _y = 4;", "//α\nΩ 123e-5 + z"),
        ("r###\"a\"###;𐐀b", "/* open"),
        ("'life 'a' 0xff_u8 1.2e3", "# λ\0 -> foo"),
        ("br#\"unterminated", "z  x"),
    ];
    let mut hash = 0u64;
    for _ in 0..rounds {
        for (pair, (a, b)) in inputs.into_iter().enumerate() {
            let mut streams = [tokens(black_box(a)), tokens(black_box(b))];
            let mut exhausted = [0, 0];
            // Even the longest stream consumes at least one byte per token.
            for _ in 0..a.len().max(b.len()) + 2 {
                for (i, stream) in streams.iter_mut().enumerate() {
                    if exhausted[i] == 2 {
                        continue;
                    }
                    let row = stream.next();
                    match row {
                        Some(r) => {
                            assert_eq!(exhausted[i], 0);
                            assert!(r[6] > 0);
                            for field in r {
                                hash = hash.wrapping_mul(257).wrapping_add(field);
                            }
                        }
                        None => exhausted[i] += 1,
                    }
                    if rounds == 1 {
                        println!("[{pair},{i},{:?}]", row.as_slice());
                    }
                }
            }
            assert_eq!(exhausted, [2, 2]);
        }
    }
    if rounds > 1 {
        println!("{hash}");
    }
}
