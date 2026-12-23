//! Memory for a copy that lives for one edit: hand out fresh memory and never take any back.
//! Everywhere else these forward to the C library. The compiler's libraries pick them up because the program defines them.
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering::Relaxed};
unsafe extern "C" {
    fn __libc_malloc(n: usize) -> *mut u8; fn __libc_free(p: *mut u8); fn __libc_calloc(n: usize, m: usize) -> *mut u8; fn __libc_realloc(p: *mut u8, n: usize) -> *mut u8; fn __libc_memalign(a: usize, n: usize) -> *mut u8;
    fn mmap(at: *mut u8, n: usize, prot: i32, flags: i32, fd: i32, off: i64) -> *mut u8; fn madvise(at: *mut u8, n: usize, what: i32) -> i32;
}
const SIZE: usize = 16 << 30; const CHUNK: usize = 1 << 20;
static ONCE: AtomicBool = AtomicBool::new(false); static BASE: AtomicUsize = AtomicUsize::new(0); static NEXT: AtomicUsize = AtomicUsize::new(0);
#[thread_local] static mut HERE: (usize, usize) = (0, 0);

/// From now on this process only takes memory.
pub fn keep_everything() {
    // SAFETY: a private mapping that nothing else uses. Memory is taken from the system as it is touched.
    let p = unsafe { mmap(std::ptr::null_mut(), SIZE, 3, 0x4022, -1, 0) } as usize; if p == usize::MAX { return; }
    let p = p.next_multiple_of(2 << 20); unsafe { madvise(p as *mut u8, SIZE - (2 << 20), 14); } BASE.store(p, Relaxed); NEXT.store(p, Relaxed); ONCE.store(true, Relaxed);
}
/// Each block has its size in the word before it.
unsafe fn take(n: usize, align: usize) -> *mut u8 { unsafe {
    let align = align.max(16); let need = n + align + 16; let (mut at, mut end) = HERE;
    if end - at < need { let c = need.next_multiple_of(CHUNK); at = NEXT.fetch_add(c, Relaxed); end = at + c; if end > BASE.load(Relaxed) + SIZE - (2 << 20) { return __libc_memalign(align, n); } }
    let p = (at + 8).next_multiple_of(align); *((p - 8) as *mut usize) = n; HERE = (p + n, end); p as *mut u8
} }
unsafe fn size(p: *mut u8) -> usize { unsafe {
    let w = *(p.sub(8) as *const usize); let b = BASE.load(Relaxed);
    if (b..b + SIZE).contains(&(p as usize)) { w } else { (w & !7) - if w & 2 != 0 { 16 } else { 8 } } // the C library's own header
} }
#[unsafe(no_mangle)] pub unsafe extern "C" fn malloc(n: usize) -> *mut u8 { unsafe { if ONCE.load(Relaxed) { take(n, 16) } else { __libc_malloc(n) } } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn free(p: *mut u8) { unsafe { if !ONCE.load(Relaxed) { __libc_free(p) } } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn calloc(n: usize, m: usize) -> *mut u8 { unsafe { if !ONCE.load(Relaxed) { return __libc_calloc(n, m); } let Some(n) = n.checked_mul(m) else { return std::ptr::null_mut() }; let p = take(n, 16); let b = BASE.load(Relaxed); if !(b..b + SIZE).contains(&(p as usize)) { p.write_bytes(0, n); } p } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn realloc(p: *mut u8, n: usize) -> *mut u8 { unsafe {
    if !ONCE.load(Relaxed) { return __libc_realloc(p, n); } if p.is_null() { return take(n, 16); } let old = size(p); if n <= old { return p; }
    let (at, end) = HERE; if p as usize + old == at && end - at > n - old { HERE.0 = p as usize + n; *(p.sub(8) as *mut usize) = n; return p; }
    let q = take(n, 16); std::ptr::copy_nonoverlapping(p, q, old); q
} }
#[unsafe(no_mangle)] pub unsafe extern "C" fn memalign(a: usize, n: usize) -> *mut u8 { unsafe { if ONCE.load(Relaxed) { take(n, a) } else { __libc_memalign(a, n) } } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn aligned_alloc(a: usize, n: usize) -> *mut u8 { unsafe { memalign(a, n) } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn posix_memalign(out: *mut *mut u8, a: usize, n: usize) -> i32 { unsafe { let p = memalign(a, n); if p.is_null() { return 12; } *out = p; 0 } }
#[unsafe(no_mangle)] pub unsafe extern "C" fn malloc_usable_size(p: *mut u8) -> usize { unsafe { if p.is_null() { 0 } else { size(p) } } }
