// Time each thread only while it is in a top-level MIR visitor. Charge
// nested intervals to their innermost category, including recursive queries.
// This is elapsed time summed over threads. The clock itself has a cost.
use std::cell::RefCell;
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::time::Instant;

const N: usize = 16;
static CALLS: [AtomicU64; N] = [const { AtomicU64::new(0) }; N];
static NS: [AtomicU64; N] = [const { AtomicU64::new(0) }; N];
static TOTAL: AtomicU64 = AtomicU64::new(0);

struct Clock {
    active: usize,
    begin: Instant,
    last: Instant,
    ns: [u64; N],
    calls: [u64; N],
}
impl Clock {
    fn tick(&mut self, now: Instant) {
        self.ns[self.active] += now.duration_since(self.last).as_nanos() as u64;
        self.last = now;
    }
}

thread_local! {static CLOCK:RefCell<Option<Clock>>=const{RefCell::new(None)};}
pub(crate) struct Guard(Option<usize>);

pub(crate) fn enter(id: usize) -> Guard {
    CLOCK.with_borrow_mut(|state| {
        if let Some(clock) = state {
            clock.tick(Instant::now());
            clock.calls[id] += 1;
            return Guard(Some(std::mem::replace(&mut clock.active, id)));
        }
        if id != 0 {
            return Guard(None);
        }
        let now = Instant::now();
        let mut calls = [0; N];
        calls[0] = 1;
        *state = Some(Clock {
            active: 0,
            begin: now,
            last: now,
            ns: [0; N],
            calls,
        });
        Guard(Some(N))
    })
}

impl Drop for Guard {
    fn drop(&mut self) {
        let Some(old) = self.0 else { return };
        CLOCK.with_borrow_mut(|state| {
            let clock = state.as_mut().unwrap();
            let now = Instant::now();
            clock.tick(now);
            if old != N {
                clock.active = old;
                return;
            }
            assert_eq!(clock.active, 0);
            TOTAL.fetch_add(now.duration_since(clock.begin).as_nanos() as u64, Relaxed);
            for i in 0..N {
                NS[i].fetch_add(clock.ns[i], Relaxed);
                CALLS[i].fetch_add(clock.calls[i], Relaxed);
            }
            *state = None;
        });
    }
}
pub(crate) fn save() {
    let ns = NS.each_ref().map(|n| n.load(Relaxed));
    let calls = CALLS.each_ref().map(|n| n.load(Relaxed));
    let total = TOTAL.load(Relaxed);
    assert_eq!(total, ns.iter().sum::<u64>());
    let out =
        std::path::PathBuf::from(std::env::var_os("LIVE_STATS").unwrap()).join("visitor.json");
    std::fs::write(
        out,
        format!("[{},{total},{ns:?},{calls:?}]\n", std::process::id()),
    )
    .unwrap();
}
