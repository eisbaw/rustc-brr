// Exercise method slots beyond the signed nine-bit byte displacement range.
#![allow(dead_code)]
trait Methods {
    fn a(&self) {}
    fn b(&self) {}
    fn c(&self) {}
    fn d(&self) {}
    fn e(&self) {}
    fn f(&self) {}
    fn g(&self) {}
    fn h(&self) {}
    fn i(&self) {}
    fn j(&self) {}
    fn k(&self) {}
    fn l(&self) {}
    fn m(&self) {}
    fn n(&self) {}
    fn o(&self) {}
    fn p(&self) {}
    fn q(&self) {}
    fn r(&self) {}
    fn s(&self) {}
    fn t(&self) {}
    fn u(&self) {}
    fn v(&self) {}
    fn w(&self) {}
    fn x(&self) {}
    fn y(&self) {}
    fn z(&self) {}
    fn aa(&self) {}
    fn bb(&self) {}
    fn cc(&self) {}
    fn apply(&self, x: u64) -> u64;
}

struct Guard;

impl Methods for Guard {
    fn apply(&self, x: u64) -> u64 {
        x.saturating_add(5)
    }
}

impl Drop for Guard {
    fn drop(&mut self) {
        eprintln!("caller guard");
    }
}

#[inline(never)]
fn dispatch(receiver: &dyn Methods, x: u64) -> u64 {
    receiver.apply(x)
}

#[inline(never)]
fn memory(x: u64) -> u64 {
    let mut a = [x, 12, 13, 14];
    // Both overlapping ranges stay within the four-element array.
    unsafe {
        let p = a.as_mut_ptr();
        std::ptr::copy(p, p.add(1), 3);
        std::ptr::copy(p.add(1), p, 2);
        std::ptr::write_bytes(p.add(2), 4, 1);
    }
    assert!(a[1] == 12 && a[2] == 0x0404040404040404 && a[3] == 13);
    let mut words = [x as u16, 2, 3, 4];
    unsafe {
        let p = words.as_mut_ptr();
        std::ptr::copy(p, p.add(1), 3);
        std::ptr::copy(p.add(1), p, 2);
        std::ptr::write_bytes(p.add(2), 0x5a, 1);
        std::ptr::write_bytes(p, 0, 0);
        std::ptr::copy(p, p.add(1), 0);
        std::ptr::copy(p.cast::<()>(), p.cast::<()>(), 8);
        std::ptr::write_bytes(p.cast::<()>(), 1, 8);
    }
    assert!(words[0] == x as u16 && words[1] == 2 && words[2] == 0x5a5a && words[3] == 3);
    a[0]
}

fn main() {
    let guard = Guard;
    let mut args = pico_args::Arguments::from_env();
    let x = args.value_from_str(["-n", "--count"]).unwrap();
    println!("{}", dispatch(&guard, memory(x)));
}
