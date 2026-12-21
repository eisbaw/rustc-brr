use std::mem::{align_of, size_of};
use subject::{Signed, Tagged};

fn main() {
    assert_eq!((size_of::<Tagged>(), align_of::<Tagged>()), (2, 1));
    assert_eq!((size_of::<Signed>(), align_of::<Signed>()), (1, 1));
    assert_eq!((Signed::Neg as i8, Signed::Zero as i8), (-1, 0));
    // Only the active payload variant initializes both bytes.
    let bytes = unsafe { std::mem::transmute::<Tagged, [u8; 2]>(Tagged::Data(93)) };
    assert_eq!(bytes, [1, 93]);
    let empty = Tagged::Empty;
    let tag = unsafe { *std::ptr::addr_of!(empty).cast::<u8>() };
    assert_eq!(tag, 7);
}
