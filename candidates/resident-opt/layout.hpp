#pragma once

// A contiguous subsequence maps the current .rodata cursor x to
// align_up(x + before, alignment) + after. Because alignments are powers
// of two, the larger divides the address space into whole smaller units.
// Composition preserves exact item order, including padding between statics.
struct Span {
    U text, rels, names, before, alignment, after;
    __device__ U data() const { return align_up(before, alignment) + after; }
    __device__ Span then(Span b) const {
        U middle = after + b.before;
        Span both{text + b.text, rels + b.rels, names + b.names};
        if (alignment >= b.alignment) {
            both.before = before;
            both.alignment = alignment;
            both.after = align_up(middle, b.alignment) + b.after;
        } else {
            both.before = before + align_up(middle, alignment);
            both.alignment = b.alignment;
            both.after = b.after;
        }
        return both;
    }
};

constexpr U LayoutThreads = 128;
__device__ Span parallel_layout(Image x, SectionPiece *pieces) {
    __shared__ Span scan[LayoutThreads];
    constexpr Span empty{0, 0, 0, 0, 1, 0};
    Span prefix = empty;
    U lane = threadIdx.x;
    for (U base = 0; base < x.h().items; base += LayoutThreads) {
        U id = base + lane;
        Span seg = empty;
        if (id < x.h().items) {
            auto &d = x.item(id);
            seg.names = d.length;
            if (d.kind == 1) {
                seg.text = pieces[id].size;
                seg.rels = pieces[id].count;
            } else {
                seg.after = d.count;
                seg.alignment = d.first;
            }
        }
        scan[lane] = seg;
        __syncthreads();
        for (U delta = 1; delta < LayoutThreads; delta *= 2) {
            if (lane >= delta)
                seg = scan[lane - delta].then(seg);
            __syncthreads();
            scan[lane] = seg;
            __syncthreads();
        }
        if (id < x.h().items) {
            auto &s = pieces[id];
            auto &d = x.item(id);
            Span prev = lane ? prefix.then(scan[lane - 1]) : prefix;
            s.name = prev.names + 1;
            if (d.kind == 1) {
                s.offset = prev.text;
                s.reloc = prev.rels;
            } else {
                s.offset = align_up(prev.data(), d.first);
                s.size = d.count;
            }
        }
        prefix = prefix.then(scan[LayoutThreads - 1]);
        __syncthreads();
    }
    return prefix;
}
