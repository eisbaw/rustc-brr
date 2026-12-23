// An allocator that never gives memory back, on huge pages. For processes that live a second.
#define _GNU_SOURCE
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <sys/mman.h>
#define CHUNK (32ul << 20)
#define HUGE_PAGE (2ul << 20)
static __thread char *at, *end, *last;
static void *take(size_t align, size_t n) {
    if (n > PTRDIFF_MAX - CHUNK) { errno = ENOMEM; return 0; }
    if (align < 16) align = 16;
    char *p = (char *)(((uintptr_t)at + 16 + align - 1) & ~(align - 1));
    if (!at || p + n > end) {
        size_t want = n + align + 16 > CHUNK / 4 ? ((n + align + 16 + HUGE_PAGE - 1) & ~(HUGE_PAGE - 1)) : CHUNK;
        char *m = mmap(0, want + HUGE_PAGE, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_NORESERVE, -1, 0);
        if (m == MAP_FAILED) { errno = ENOMEM; return 0; }
        m = (char *)(((uintptr_t)m + HUGE_PAGE - 1) & ~(HUGE_PAGE - 1)); madvise(m, want, MADV_HUGEPAGE);
        p = (char *)(((uintptr_t)m + 16 + align - 1) & ~(align - 1));
        if (want != CHUNK) { ((size_t *)p)[-1] = n; return p; }
        end = m + want;
    }
    ((size_t *)p)[-1] = n; at = p + n; last = p; return p;
}
void *malloc(size_t n) { return take(16, n); }
void free(void *p) { (void)p; }
void *calloc(size_t a, size_t b) { size_t n; if (__builtin_mul_overflow(a, b, &n)) { errno = ENOMEM; return 0; } return take(16, n); } // new pages are zero and nothing is used twice, but see realloc
void *realloc(void *p, size_t n) {
    if (!p) return take(16, n);
    size_t old = ((size_t *)p)[-1];
    if (n <= old) return p; // the size stays, so the rest is not handed out again
    if (p == last && (char *)p + n <= end) { ((size_t *)p)[-1] = n; at = (char *)p + n; return p; }
    void *q = take(16, n); if (q) memcpy(q, p, old); return q;
}
void *memalign(size_t a, size_t n) { return take(a, n); }
void *aligned_alloc(size_t a, size_t n) { return take(a, n); }
int posix_memalign(void **p, size_t a, size_t n) { void *q = take(a, n); if (!q) return ENOMEM; *p = q; return 0; }
size_t malloc_usable_size(void *p) { return p ? ((size_t *)p)[-1] : 0; }
