"""Generate the private cursor ABI checks after the independent HIR inventory."""

METHODS = ("new", "prev", "nth_char", "is_eof", "len_consumed", "chars", "bump")
PATHS = ("strip_shebang", *(f"cursor::{{impl#0}}::{m}" for m in METHODS))


def symbols(owners, stock):
    reference = {row["path"]: row for row in stock}
    result = {}
    for i, owner in enumerate(owners, 1):
        if not owner.get("view"):
            continue
        path = owner["path"]
        if path not in PATHS or path in result or owner["reason"]:
            raise ValueError(f"unexpected view owner {path}")
        if any(
            owner[k] != reference[path][k]
            for k in ("kind", "file", "start", "end", "name")
        ):
            raise ValueError(f"view stock owner mismatch {path}")
        result[path] = f"raw_{i:03}"
    if set(result) != set(PATHS):
        raise ValueError(f"missing view symbols {set(PATHS) - result.keys()}")
    return result


def probe(bindings):
    declarations = []
    for path in PATHS:
        method = path.split("::")[-1]
        declarations.append(
            f'#[link_name="{bindings[path]}"] pub(super) fn {method}(input:*mut u64, n:usize, out:*mut u64);'
        )
    return CLIENT.replace("// DECLARATIONS", "\n".join(declarations))


def matches(output):
    tag, *counts = output.decode().split()
    if tag != "matched" or len(counts) != len(PATHS) or min(map(int, counts)) <= 0:
        raise ValueError(f"incomplete view checks {output!r}")
    return dict(zip(PATHS, map(int, counts), strict=True))


# Include the pristine cursor module in the comparator only. All raw calls
# use the same live strings, so pointer identity is directly observable
# without dereferencing any pointer returned by the generated code.
CLIENT = r"""
mod views {
    include!("src/cursor.rs");
    mod native {
        extern "C" {
            // DECLARATIONS
        }
    }

    type Slot = [u64; 3];
    type Operation = unsafe extern "C" fn(*mut u64, usize, *mut u64);

    fn view(s: &str, initial: usize) -> Slot {
        [s.as_ptr() as u64, s.len() as u64, initial as u64]
    }

    fn call(op: Operation, input: &mut Slot, n: usize) -> Slot {
        let mut out = [u64::MAX; 3];
        unsafe { op(input.as_mut_ptr(), n, out.as_mut_ptr()); }
        out
    }

    fn read(op: Operation, input: Slot, n: usize) -> Slot {
        let mut copy = input;
        let result = call(op, &mut copy, n);
        assert_eq!(copy, input, "shared input was modified");
        result
    }

    fn option(actual: Slot, expected: Option<u64>) {
        assert_eq!(actual[0], expected.is_some() as u64, "option tag");
        if let Some(value) = expected {
            assert_eq!(actual[1], value, "option payload");
        }
    }

    pub fn check() {
        let mut counts = [0usize; 8];
        for prefix in ["", "#", "#!", "#![", "%!", "%![", "&!", "&![", "!#"] {
            for tail in ["", "λ", "\n", "|", "/bin/🚀|arg\nnext", "é\r\n|last"] {
                let text = format!("{prefix}{tail}");
                if !text.is_empty() {
                    let result = read(native::strip_shebang, view(&text, 0), 0);
                    option(result, super::stock::strip_shebang(&text).map(|v| v as u64));
                    counts[0] += 1;
                }
            }
        }
        for text in ["", "a", "abc", "\0~", "λ界🚀", "a\u{301}🚀\r\n\0z", "#![λ]|\n"] {
            let mut cursor = Cursor::new(text);
            let mut state = read(native::new, view(text, 0), 0);
            assert_eq!(state, view(cursor.chars().as_str(), cursor.initial_len));
            counts[1] += 1;
            // A private-ABI width check. Only len_consumed reads this
            // synthetic counter. No allocation of that length is needed.
            let mut wide = Cursor::new(text);
            wide.initial_len += 1usize << 40;
            let input = view(text, wide.initial_len);
            assert_eq!(read(native::len_consumed, input, 0)[0], wide.len_consumed() as u64);
            counts[5] += 1;

            for _ in 0..text.chars().count()+2 {
                let rest = cursor.chars().as_str();
                assert_eq!(read(native::prev, state, 0)[0], cursor.prev() as u64);
                counts[2] += 1;
                for n in [0, 1, 2, rest.chars().count(), 1usize << 40] {
                    assert_eq!(read(native::nth_char, state, n)[0], cursor.nth_char(n) as u64,
                               "nth_char({n}) on {rest:?}");
                    counts[3] += 1;
                }
                assert_eq!(read(native::is_eof, state, 0)[0], cursor.is_eof() as u64);
                counts[4] += 1;
                assert_eq!(read(native::len_consumed, state, 0)[0], cursor.len_consumed() as u64);
                counts[5] += 1;
                assert_eq!(read(native::chars, state, 0), view(rest, 0));
                counts[6] += 1;
                let next = call(native::bump, &mut state, 0);
                option(next, cursor.bump().map(|c| c as u64));
                assert_eq!(state, view(cursor.chars().as_str(), cursor.initial_len), "bump on {rest:?}");
                counts[7] += 1;
            }
        }
        for n in counts { print!(" {n}"); }
    }
}
"""
