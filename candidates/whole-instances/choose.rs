#![no_std]

// Nested instance keys share templates but specialize to different layouts.
#[inline(never)]
fn choose<T: Copy>(a: T, b: T, first: bool) -> T {
    if first { a } else { b }
}

#[inline(never)]
fn pair<T: Copy>(a: T, b: T, first: bool) -> T {
    choose(b, a, first)
}

pub fn byte(a: u8, b: u8, second: bool) -> u8 {
    pair(a, b, second)
}

pub fn half(a: u16, b: u16, second: bool) -> u16 {
    pair(a, b, second)
}

pub fn word(a: u64, b: u64, second: bool) -> u64 {
    pair(a, b, second)
}

#[repr(u8)]
pub enum Tagged {
    Empty = 7,
    Data(u8) = 1,
}

pub fn tagged(empty: bool, value: u8) -> Tagged {
    if empty { Tagged::Empty } else { Tagged::Data(value) }
}

#[repr(i8)]
pub enum Signed {
    Neg = -1,
    Zero = 0,
}

pub fn sign(v: Signed) -> bool {
    matches!(v, Signed::Neg)
}
