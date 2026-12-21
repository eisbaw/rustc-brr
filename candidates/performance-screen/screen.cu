// Fixed GPU7 MIR, independent mutable storage. Only binding and scheduling vary.
#define GPU7_LAYOUT_SCREEN
#include "../whole-backend/object.hpp"
#include "../whole-memory/select.hpp"
#include "../whole-lexer/compile.hpp"
#include "../device-ssa/optimize.hpp"
#include <cuda_runtime.h>
#include <fstream>
#include <random>
#include <memory>
#include <string>

#define CUDA(expr) do { auto err = (expr); if (err != cudaSuccess) \
    { fprintf(stderr, "CUDA %s: %s\n", #expr, cudaGetErrorString(err)); _Exit(1); } } while (0)
#include "../whole-batch/arena.hpp"

struct SpanTime { Wide begin, end; };
struct Unit {
    Image image;
    U *input;
    MemoryFragment *code;
    SectionPiece *pieces;
    Counts *counts;
    Object *output;
    size_t capacity;
    unsigned char *mapped;
    FunctionPointers *table;
    SpanTime *trace;
};
#include "../unit-pointers/fixup.cuh"
#include "../unit-grids/stages.cuh"
#include "../unit-pipelines/queue.cuh"

template<class T> std::vector<T> load_file(const std::string &path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    auto bytes = in.tellg();
    if (bytes <= 0 || bytes > ipc::Limit || bytes % sizeof(T))
        throw std::runtime_error("invalid file: " + path);
    std::vector<T> result(bytes / sizeof(T));
    in.seekg(0);
    if (!in.read(reinterpret_cast<char *>(result.data()), bytes))
        throw std::runtime_error("short file: " + path);
    return result;
}

struct Slot {
    Arena arena;
    Header h;
    Unit unit;
    std::string path;
    std::vector<unsigned char> reply;

    size_t prepare(const std::string &dir) {
        path = dir;
        auto words = load_file<U>(dir + "/request");
        reply = load_file<unsigned char>(dir + "/reply");
        if (words.size() < 6 || reply.size() <= 16) fail("truncated capture");
        memcpy(&h, words.data(), sizeof(h));
        if (h.words != words.size() || h.magic != WideMir) fail("expected GPU7");
        size_t cap = std::min(wide::validate({words.data()}), size_t(ipc::Limit));
        CUDA(cudaMallocHost(&arena.staging, h.words * 4));
        memcpy(arena.staging, words.data(), h.words * 4);
        arena.map(cap + sizeof(Counts));
        auto input = arena.device<U>(h.words);
        auto output = reinterpret_cast<Object *>(arena.device<unsigned char>(cap));
        Image x{input, nullptr, &output->fragment_overflow, 31, arena.device<ssa::Counts>(1)};
        unit = {x, input, arena.device<MemoryFragment>(h.ops), arena.device<SectionPiece>(h.items),
                arena.device<Counts>(1), output, cap, arena.mapped,
                arena.device<FunctionPointers>(h.items), arena.device<SpanTime>(h.items)};
        return sizeof(Unit) + h.words * 4 + h.ops * sizeof(MemoryFragment) +
               h.items * sizeof(SectionPiece) + sizeof(Counts) + sizeof(ssa::Counts) + cap;
    }
    void submit(cudaStream_t stream) {
        CUDA(cudaMemsetAsync(unit.output, 0, sizeof(Object), stream));
        CUDA(cudaMemsetAsync(unit.counts, 0, sizeof(Counts), stream));
        CUDA(cudaMemsetAsync(unit.image.stats, 0, sizeof(ssa::Counts), stream));
        CUDA(cudaMemcpyAsync(unit.input, arena.staging, h.words * 4, cudaMemcpyHostToDevice, stream));
    }
    void verify() const {
        auto obj = reinterpret_cast<const Object *>(arena.reply);
        auto counts = reinterpret_cast<const Counts *>(arena.reply + unit.capacity);
        if (counts->rejected || obj->fragment_overflow || obj->size > unit.capacity - 8 ||
            obj->size != reply.size() - 16 || memcmp(&obj->header, reply.data(), obj->size))
            throw std::runtime_error("wrong GPU ELF or rejected request: " + path);
    }
};

float micros(cudaEvent_t start, cudaEvent_t end) {
    float ms;
    CUDA(cudaEventElapsedTime(&ms, start, end));
    return ms * 1000;
}

// A scheduling diagnostic, not occupancy. Count distinct units with overlapping
// lowering CTA lifetimes. Multiple CTAs per unit count once.
U overlap(Slot *slots, U count) {
    std::vector<std::pair<Wide,int>> events;
    for (U i = 0; i < count; ++i) {
        auto &slot = slots[i];
        std::vector<SpanTime> spans(slot.h.items);
        CUDA(cudaMemcpy(spans.data(), slot.unit.trace, spans.size()*sizeof(SpanTime), cudaMemcpyDeviceToHost));
        Image host{slot.arena.staging};
        for (U j = 0; j < slot.h.items; ++j) {
            if (host.item(j).kind != 1) continue;
            auto span = spans[j];
            if (span.end <= span.begin) fail("invalid CTA lifetime");
            events.emplace_back(span.begin, int(i+1));
            events.emplace_back(span.end, -int(i+1));
        }
    }
    std::sort(events.begin(), events.end());
    std::vector<U> active(count+1);
    U peak = 0, current = 0;
    for (auto [time, id]: events) {
        if (id > 0) current += active[id]++ == 0;
        else current -= --active[-id] == 0;
        peak = std::max(peak, current);
    }
    return peak;
}

int main(int argc, char **argv) try {
    if (argc < 3 || argc > 34) fail("usage: performance-screen trials capture-dir... (1-32)");
    U n = argc-2, trials = std::stoul(argv[1]);
    if (trials < 1 || trials > 1000) fail("expected 1..1000 trials");
    auto init = ipc::now();
    CUDA(cudaSetDevice(0));
    CUDA(cudaFree(nullptr));
    auto setup = ipc::now();
    Arena control;
    auto slots = std::make_unique<Slot[]>(n);
    std::vector<Unit> units;
    U width = 0, blocks = 0;
    size_t bytes = 0, pinned = 0;
    for (U i = 0; i < n; ++i) {
        auto &s = slots[i];
        bytes += s.prepare(argv[2+i]);
        units.push_back(s.unit);
        width = std::max(width, s.h.items);
        blocks = std::max(blocks, std::min(s.h.ops, 1024u));
        pinned += s.h.words * 4 + s.unit.capacity + sizeof(Counts);
    }
    auto device = control.device<Unit>(n);
    CUDA(cudaMemcpy(device, units.data(), n * sizeof(Unit), cudaMemcpyHostToDevice));
    U total = 0;
    for (U i = 0; i < n; ++i) total += slots[i].h.items;
    auto compact = control.device<Key>(total);
    CUDA(cudaMallocHost(&control.staging, total * sizeof(Key)));
    auto keys = reinterpret_cast<Key *>(control.staging);
    CUDA(cudaDeviceSynchronize());
    fprintf(stderr, "native=%s init_us=%ld setup_us=%ld base_bytes=%zu unit_pinned_bytes=%zu pointer_bytes=%zu "
            "compact_bytes=%zu trace_bytes=%zu items=%u padded=%u\n", WHOLE_VERSION, setup-init,
            ipc::now()-setup, bytes, pinned, total*sizeof(FunctionPointers), total*sizeof(Key),
            total*sizeof(SpanTime), total, width*n);
    std::mt19937 rng(6307);
    std::vector<U> variants{0,1,2,3,4,5,6,7};
    puts("trial,schedule,pointers,units,wall_us,key_pack_us,first_us,tail_us,submit_us,bind_us,opt_us,lower_us,elf_us,publish_us,overlap");
    for (U round = 0; round <= trials+1; ++round) {
        bool trace = round == trials+1;
        std::shuffle(variants.begin(), variants.end(), rng);
        for (U variant: variants) {
            auto policy = Schedule(variant % 4);
            bool pointers = variant >= 4, grouped = policy >= Padded;
            U pipelines = grouped ? 1 : n;
            // Invalidate the previous publication before starting the timer.
            for (U i = 0; i < n; ++i) memset(slots[i].arena.reply, 0, sizeof(Object));
            auto start = ipc::now();
            CUDA(cudaEventRecord(control.ev[0], control.stream));
            int64_t key_pack = 0;
            if (policy == Compact) {
                auto begin = ipc::now();
                U at = 0;
                for (U item = 0; item < width; ++item)
                    for (U i = 0; i < n; ++i)
                        if (item < slots[i].h.items) keys[at++] = {i, item};
                key_pack = ipc::now() - begin;
                CUDA(cudaMemcpyAsync(compact, keys, total * sizeof(Key),
                                     cudaMemcpyHostToDevice, control.stream));
            }
            for (U i = 0; i < pipelines; ++i) {
                auto &s = slots[i];
                auto stream = policy == Streams ? s.arena.stream : control.stream;
                if (policy == Streams) CUDA(cudaStreamWaitEvent(stream, control.ev[0], 0));
                CUDA(cudaEventRecord(s.arena.ev[0], stream));
                U count = grouped ? n : 1;
                for (U j = 0; j < count; ++j) slots[i+j].submit(stream);
                Launch launch{device+i, count, grouped ? width : s.h.items,
                              grouped ? blocks : std::min(s.h.ops, 1024u), total,
                              policy == Compact ? compact : nullptr, stream, s.arena.ev};
                if (pointers) launch.enqueue<true>(trace);
                else launch.enqueue<false>(trace);
            }
            // All queues have been fed. Wait only for complete mapped publications.
            for (U i = 0; i < pipelines; ++i) CUDA(cudaEventSynchronize(slots[i].arena.ev[6]));
            auto wall = ipc::now()-start;
            for (U i = 0; i < n; ++i) slots[i].verify();
            float first = 1e30f, tail = 0, stages[6]{};
            for (U i = 0; i < pipelines; ++i) {
                auto ev = slots[i].arena.ev;
                auto end = micros(control.ev[0], ev[6]);
                first = std::min(first, end);
                tail = std::max(tail, end);
                for (U j = 0; j < 6; ++j) stages[j] += micros(ev[j], ev[j+1]);
            }
            printf("%u,%s,%d,%u,%ld,%ld,%.3f,%.3f", round, names[policy], pointers, n, wall, key_pack, first, tail);
            for (auto value : stages) printf(",%.3f", value);
            printf(",%u\n", trace ? overlap(slots.get(),n) : 0);
        }
    }
    return 0;
} catch (const std::exception &e) {
    fprintf(stderr, "GPU7 screen failed: %s\n", e.what());
    return 1;
}
