struct Guard(&'static str);

impl Drop for Guard {
    fn drop(&mut self) {
        eprintln!("{}", self.0);
    }
}

#[inline(never)]
fn inner() {
    let _guard = Guard("inner");
    panic!("intentional");
}

#[inline(never)]
fn outer() {
    let _guard = Guard("outer");
    inner();
}

#[cfg(double)]
impl Drop for Secondary {
    fn drop(&mut self) {
        panic!("secondary");
    }
}
#[cfg(double)]
struct Secondary;

fn main() {
    #[cfg(double)]
    let _secondary = Secondary;
    #[cfg(caught)]
    catcher::catch(outer);
    #[cfg(not(caught))]
    outer();
}
