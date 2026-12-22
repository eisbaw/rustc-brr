// The stock crate supplies the oracle and concrete input values. All GPU
// entry points use the private six-word ABI, even for fieldless enums.
use rustc_lexer::{
    unescape::{EscapeError, Mode},
    Base, LiteralKind, TokenKind,
};
use std::fmt::{self, Debug};
type Row = [u64; 6];
type Case<T> = (T, Row);
type Write = unsafe extern "C" fn(*mut std::ffi::c_void, u64, *const u8, usize, u64);
type Format = unsafe extern "C" fn(&Row, *mut std::ffi::c_void, Write);
type CloneFn = unsafe extern "C" fn(&Row, &mut Row);
type Equal = unsafe extern "C" fn(&Row, &Row) -> u64;
type Compare = unsafe extern "C" fn(&Row, &Row) -> i64;

extern "C" {
    fn gpu_derive_129(a: &Row, ctx: *mut std::ffi::c_void, write: Write);
    fn gpu_derive_132(a: &Row, b: &Row) -> u64;
    fn gpu_derive_144(a: &Row, ctx: *mut std::ffi::c_void, write: Write);
    fn gpu_derive_147(a: &Row, out: &mut Row);
    fn gpu_derive_223(a: &Row, out: &mut Row);
    fn gpu_derive_226(a: &Row, ctx: *mut std::ffi::c_void, write: Write);
    fn gpu_derive_229(a: &Row, b: &Row) -> u64;
    fn gpu_derive_233(a: &Row, b: &Row) -> i64;
    fn gpu_derive_235(a: &Row, b: &Row) -> i64;
    fn gpu_derive_261(a: &Row, out: &mut Row);
    fn gpu_derive_264(a: &Row, ctx: *mut std::ffi::c_void, write: Write);
    fn gpu_derive_267(a: &Row, b: &Row) -> u64;
    fn gpu_derive_271(a: &Row, b: &Row) -> i64;
    fn gpu_derive_273(a: &Row, b: &Row) -> i64;
    fn gpu_derive_285(a: &Row, out: &mut Row);
    fn gpu_derive_288(a: &Row, ctx: *mut std::ffi::c_void, write: Write);
    fn gpu_derive_291(a: &Row, b: &Row) -> u64;
    fn gpu_derive_294(a: &Row, b: &Row) -> i64;
    fn gpu_derive_296(a: &Row, b: &Row) -> i64;
}

#[no_mangle]
pub extern "C" fn gpu_xid_start(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_start(char::from_u32(c).unwrap()) as u64
}
#[no_mangle]
pub extern "C" fn gpu_xid_continue(c: u32) -> u64 {
    unicode_xid::UnicodeXID::is_xid_continue(char::from_u32(c).unwrap()) as u64
}

struct Event(u64, String, u64);
unsafe extern "C" fn write(
    ctx: *mut std::ffi::c_void,
    event: u64,
    text: *const u8,
    len: usize,
    value: u64,
) {
    let name = if event <= 2 {
        assert!(!text.is_null() && (1..=64).contains(&len));
        std::str::from_utf8(std::slice::from_raw_parts(text, len))
            .unwrap()
            .to_owned()
    } else {
        String::new()
    };
    // The generated call only borrows this sink during render.
    (*ctx.cast::<Vec<Event>>()).push(Event(event, name, value));
}

// Generic adapter from the runtime formatting calls to std::fmt. No
// access to lexer declarations or input values while rendering.
enum Value {
    Word(String),
    Object(String, Vec<(String, Value)>),
    Bool(bool),
    Size(usize),
}
impl Debug for Value {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Word(s) => f.write_str(s),
            Self::Object(name, fields) => {
                let mut builder = f.debug_struct(name);
                for (field, value) in fields {
                    builder.field(field, value);
                }
                builder.finish()
            }
            Self::Bool(b) => b.fmt(f),
            Self::Size(n) => n.fmt(f),
        }
    }
}
fn value(events: &mut impl Iterator<Item = Event>) -> Value {
    let Event(op, name, payload) = events.next().unwrap();
    match op {
        0 => Value::Word(name),
        1 => {
            let mut fields = Vec::new();
            loop {
                let Event(op, field, _) = events.next().unwrap();
                if op == 5 {
                    break;
                }
                assert_eq!(op, 2);
                fields.push((field, value(events)));
            }
            Value::Object(name, fields)
        }
        3 if payload <= 1 => Value::Bool(payload != 0),
        4 => Value::Size(payload as usize),
        _ => panic!("unexpected event {op}"),
    }
}

fn rendered(row: &Row, render: Format) -> Value {
    let mut events: Vec<Event> = Vec::new();
    unsafe { render(row, std::ptr::addr_of_mut!(events).cast(), write) };
    let mut events = events.into_iter();
    let actual = value(&mut events);
    assert!(events.next().is_none());
    actual
}

fn formats<T: Debug>(cases: &[Case<T>], render: Format) {
    for (item, row) in cases {
        let actual = rendered(row, render);
        assert_eq!(format!("{actual:?}"), format!("{item:?}"), "{row:?}");
        assert_eq!(format!("{actual:#?}"), format!("{item:#?}"), "{row:?}");
        println!("{actual:?}");
    }
}
fn copies<T: Clone + Debug>(cases: &[Case<T>], copy: CloneFn, render: Format) {
    for (item, row) in cases {
        let mut dst = [u64::MAX; 6];
        unsafe { copy(row, &mut dst) };
        assert_eq!(dst, *row);
        assert_eq!(
            format!("{:?}", rendered(&dst, render)),
            format!("{:?}", item.clone())
        );
    }
}
fn equals<T: PartialEq>(cases: &[Case<T>], eq: Equal) {
    for (a, x) in cases {
        for (b, y) in cases {
            assert_eq!(unsafe { eq(x, y) }, u64::from(a == b), "{x:?} vs {y:?}");
        }
    }
}
fn ordered<T: Clone + Debug + Ord>(
    cases: &[Case<T>],
    render: Format,
    copy: CloneFn,
    eq: Equal,
    partial: Compare,
    cmp: Compare,
) {
    formats(cases, render);
    copies(cases, copy, render);
    equals(cases, eq);
    for (a, x) in cases {
        for (b, y) in cases {
            assert_eq!(
                unsafe { partial(x, y) },
                a.partial_cmp(b).unwrap() as i64,
                "{a:?} vs {b:?}"
            );
            assert_eq!(unsafe { cmp(x, y) }, a.cmp(b) as i64, "{a:?} vs {b:?}");
        }
    }
}

fn units<T, const N: usize>(items: [T; N]) -> Vec<Case<T>> {
    items
        .into_iter()
        .enumerate()
        .map(|(i, x)| (x, [i as u64, 0, 0, 0, 0, 0]))
        .collect()
}

fn literals(bases: &[Case<Base>]) -> Vec<Case<LiteralKind>> {
    use LiteralKind::*;
    let mut cases = vec![];
    for b in [false, true] {
        let n = b as u64;
        for &(base, [k, ..]) in bases {
            cases.push((Int { base, empty_int: b }, [0, k, n, 0, 0, 0]));
            cases.push((
                Float {
                    base,
                    empty_exponent: b,
                },
                [1, k, n, 0, 0, 0],
            ));
        }
        for (i, item) in [
            Char { terminated: b },
            Byte { terminated: b },
            Str { terminated: b },
            ByteStr { terminated: b },
        ]
        .into_iter()
        .enumerate()
        {
            cases.push((item, [2 + i as u64, n, 0, 0, 0, 0]));
        }
        for terminated in [false, true] {
            for n_hashes in [0, 2, usize::MAX] {
                for (i, item) in [
                    RawStr {
                        n_hashes,
                        started: b,
                        terminated,
                    },
                    RawByteStr {
                        n_hashes,
                        started: b,
                        terminated,
                    },
                ]
                .into_iter()
                .enumerate()
                {
                    cases.push((
                        item,
                        [6 + i as u64, n_hashes as u64, n, terminated as u64, 0, 0],
                    ));
                }
            }
        }
    }
    cases
}

fn kinds(lits: &[Case<LiteralKind>]) -> Vec<Case<TokenKind>> {
    use TokenKind::*;
    let mut cases = units([
        LineComment,
        BlockComment { terminated: false },
        Whitespace,
        Ident,
        RawIdent,
    ]);
    cases.push((BlockComment { terminated: true }, [1, 1, 0, 0, 0, 0]));
    for &(kind, [k, a, b, c, ..]) in lits {
        for suffix_start in [0, usize::MAX] {
            cases.push((
                Literal { kind, suffix_start },
                [5, k, a, b, c, suffix_start as u64],
            ));
        }
    }
    for starts_with_number in [false, true] {
        cases.push((
            Lifetime { starts_with_number },
            [6, starts_with_number as u64, 0, 0, 0, 0],
        ));
    }
    for (i, item) in [
        Semi,
        Comma,
        Dot,
        OpenParen,
        CloseParen,
        OpenBrace,
        CloseBrace,
        OpenBracket,
        CloseBracket,
        At,
        Pound,
        Tilde,
        Question,
        Colon,
        Dollar,
        Eq,
        Not,
        Lt,
        Gt,
        Minus,
        And,
        Or,
        Plus,
        Star,
        Slash,
        Caret,
        Percent,
        Unknown,
    ]
    .into_iter()
    .enumerate()
    {
        cases.push((item, [7 + i as u64, 0, 0, 0, 0, 0]));
    }
    cases
}
fn main() {
    use EscapeError::*;
    let errors = units([
        ZeroChars,
        MoreThanOneChar,
        LoneSlash,
        InvalidEscape,
        BareCarriageReturn,
        BareCarriageReturnInRawString,
        EscapeOnlyChar,
        TooShortHexEscape,
        InvalidCharInHexEscape,
        OutOfRangeHexEscape,
        NoBraceInUnicodeEscape,
        InvalidCharInUnicodeEscape,
        EmptyUnicodeEscape,
        UnclosedUnicodeEscape,
        LeadingUnderscoreUnicodeEscape,
        OverlongUnicodeEscape,
        LoneSurrogateUnicodeEscape,
        OutOfRangeUnicodeEscape,
        UnicodeEscapeInByte,
        NonAsciiCharInByte,
        NonAsciiCharInByteString,
    ]);
    formats(&errors, gpu_derive_129);
    equals(&errors, gpu_derive_132);
    #[cfg(changed)]
    let byte_string = Mode::ByteString;
    #[cfg(not(changed))]
    let byte_string = Mode::ByteStr;
    let modes = units([Mode::Char, Mode::Str, Mode::Byte, byte_string]);
    formats(&modes, gpu_derive_144);
    copies(&modes, gpu_derive_147, gpu_derive_144);
    let bases = units([Base::Binary, Base::Octal, Base::Hexadecimal, Base::Decimal]);
    let lits = literals(&bases);
    let tokens = kinds(&lits);
    ordered(
        &bases,
        gpu_derive_288,
        gpu_derive_285,
        gpu_derive_291,
        gpu_derive_294,
        gpu_derive_296,
    );
    ordered(
        &lits,
        gpu_derive_264,
        gpu_derive_261,
        gpu_derive_267,
        gpu_derive_271,
        gpu_derive_273,
    );
    ordered(
        &tokens,
        gpu_derive_226,
        gpu_derive_223,
        gpu_derive_229,
        gpu_derive_233,
        gpu_derive_235,
    );
}
