#![no_std]

#[derive(Clone, Copy)]
#[repr(C)]
struct Small(u8, u8);

#[derive(Clone, Copy)]
#[repr(C)]
struct Large(u16, u32);

#[inline(never)]
fn decide<T: Copy>(a: T, b: T, first: bool) -> T {
    if first { a } else { b }
}

#[inline(never)]
fn nested<T: Copy>(a: T, b: T, reverse: bool) -> T {
    decide(b, a, reverse)
}

#[allow(dead_code)]
fn unused<T: Copy>(value: T) -> T {
    value
}

pub fn small(a: u8, b: u8, rev: bool) -> u8 {
    let mix = |x: u8| -> u8 { x ^ a };
    mix(nested(Small(a, b), Small(b, a), rev).0)
}

pub fn large(a: u16, b: u32, rev: bool) -> u32 {
    let mix = |x: u32| -> u32 { x + b };
    mix(nested(Large(a, b), Large(a, b + 1234567u32), rev).1)
}
