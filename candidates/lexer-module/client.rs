// Link either the pristine crate or just the native object and unicode-xid.
#[path = "../lexer-callbacks/client.rs"]
mod escapes;
#[path = "../lexer-iterator/caller.rs"]
mod iterator;

use std::cell::RefCell;
use std::panic::{catch_unwind, AssertUnwindSafe};

struct DropLog<'a>(&'a RefCell<Vec<usize>>, usize);
impl Drop for DropLog<'_> {
    fn drop(&mut self) {
        self.0.borrow_mut().push(self.1);
    }
}

fn unwind(mode: usize) {
    let order = RefCell::new(Vec::new());
    let mut mutations = Vec::new();
    let result = catch_unwind(AssertUnwindSafe(|| {
        let _call = DropLog(&order, 0);
        escapes::library::stream(mode, "a\\nΩz!", &mut |event| {
            let _event = DropLog(&order, 1 + mutations.len());
            mutations.push(event);
            if mutations.len() == 3 {
                std::panic::panic_any(317u32);
            }
        });
    }));
    assert_eq!(*result.unwrap_err().downcast::<u32>().unwrap(), 317);
    assert_eq!(mutations.len(), 3);
    assert_eq!(*order.borrow(), [1, 2, 3, 0]);
    println!("[4,{mode},{mutations:?},{:?}]", order.into_inner());
}

fn main() {
    // All four panics must cross the actual native frames. Continue
    // using the module afterwards to check the restored caller state.
    std::panic::set_hook(Box::new(|_| {}));
    for mode in 0..4 {
        unwind(mode);
    }
    iterator::main();
    escapes::main();
}
