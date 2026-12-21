#include "../unit-pipelines/unit.cuh"
#include "../source-programs/constant.hpp"
#include "../whole-batch/service.hpp"
#include <condition_variable>

using ipc::now;
constexpr int64_t WindowUs = 200;

struct Result {
    const Object *obj;
    Wide request, hash;
};

// The slot thread keeps its own storage until the last reply byte is sent.
// One issuer borrows the slot for the duration of a shared launch.
struct Job {
    Arena &arena;
    Wide nonce;
    Header h{};
    Unit unit{};
    Unit *descriptors = nullptr;
    Key *indices = nullptr;
    Wide request = 0;
    int64_t ready = 0;

    void prepare(const std::vector<U> &words) {
        memcpy(&h, words.data(), sizeof(h));
        if (h.words != words.size() || h.magic != WideMir) fail("stage service requires GPU7");
        size_t cap = std::min(wide::validate({words.data()}), size_t(ipc::Limit));
        arena.cursor = 0;
        auto input = arena.device<U>(h.words);
        auto output = reinterpret_cast<Object *>(arena.device<unsigned char>(cap));
        Image x{input, nullptr, &output->fragment_overflow, 31, arena.device<ssa::Counts>(1)};
        unit = {x, input, arena.device<MemoryFragment>(h.ops), arena.device<SectionPiece>(h.items),
                arena.device<Counts>(1), output, cap, arena.mapped, nullptr,
                arena.device<SpanTime>(h.items)};
        // Reserve before admission to the GPU launch. Any valid slot may
        // supply the descriptors for up to eight 1024-item GPU7 images.
        descriptors = arena.device<Unit>(8);
        indices = arena.device<Key>(8 * 1024);
        // A failed publication must not expose an earlier slot occupant.
        memset(arena.reply, 0, sizeof(Object));
        memcpy(arena.staging, words.data(), h.words * 4);
        request = digest(words.data(), h.words * 4);
        ready = now();
    }

    void upload(cudaStream_t stream) const {
        CUDA(cudaMemsetAsync(unit.output, 0, sizeof(Object), stream));
        CUDA(cudaMemsetAsync(unit.counts, 0, sizeof(Counts), stream));
        CUDA(cudaMemsetAsync(unit.image.stats, 0, sizeof(ssa::Counts), stream));
        CUDA(cudaMemcpyAsync(unit.input, arena.staging, h.words*4, cudaMemcpyHostToDevice, stream));
    }

    Result result(bool trace) const {
        auto obj = reinterpret_cast<const Object *>(arena.reply);
        auto counts = reinterpret_cast<const Counts *>(arena.reply + unit.capacity);
        if (counts->rejected || obj->fragment_overflow || !obj->size || obj->size > unit.capacity - 8)
            fail("stage rejected object");
        if (trace) {
            std::vector<SpanTime> spans(h.items);
            CUDA(cudaMemcpy(spans.data(), unit.trace, h.items*sizeof(SpanTime), cudaMemcpyDeviceToHost));
            std::ofstream file("trace-" + std::to_string(nonce), std::ios::binary);
            Image x{arena.staging};
            for (U i = 0; i < h.items; ++i)
                if (x.item(i).kind == 1)
                    file.write(reinterpret_cast<char *>(&spans[i]), sizeof(SpanTime));
            file.close();
            if (!file) fail("writing lowering trace");
        }
        return {obj, request, digest(&obj->header, obj->size)};
    }
};

struct Batch {
    int64_t deadline;
    bool issued = false, done = false;
    std::condition_variable changed;
    std::vector<Job *> jobs;

    void launch(const std::string &policy, bool trace) {
        if (jobs.empty()) return;
        auto issue = now();
        auto &arena = jobs.front()->arena;
        auto stream = arena.stream;
        U n = jobs.size(), total = 0, width = 0, blocks = 0;
        std::vector<Unit> units;
        for (auto *j : jobs) {
            units.push_back(j->unit);
            total += j->h.items;
            width = std::max(width, j->h.items);
            blocks = std::max(blocks, std::min(j->h.ops, 1024u));
        }
        auto device = jobs.front()->descriptors;
        Key *compact = nullptr;
        std::vector<Key> keys;
        int64_t key_us = 0;
        if (policy == "compact" || policy == "work") {
            auto start = now();
            compact = jobs.front()->indices;
            keys.reserve(total);
            for (U item = 0; item < width; ++item)
                for (U i = 0; i < n; ++i)
                    if (item < jobs[i]->h.items) keys.push_back({i, item});
            if (policy == "work") {
                // Approximate remaining lowering work by uploaded MIR op count.
                auto cost = [&](Key k) {
                    auto &item = Image{jobs[k.unit]->arena.staging}.item(k.item);
                    return item.kind == 1 ? item.count : 0u;
                };
                std::stable_sort(keys.begin(), keys.end(), [&](Key a, Key b) {
                    return cost(a) > cost(b);
                });
            }
            key_us = now() - start;
            CUDA(cudaMemcpyAsync(compact, keys.data(), total*sizeof(Key), cudaMemcpyHostToDevice, stream));
        }
        CUDA(cudaMemcpyAsync(device, units.data(), n*sizeof(Unit), cudaMemcpyHostToDevice, stream));
        for (auto *j : jobs) j->upload(stream);
        Launch launch{device, n, width, blocks, total, compact, stream, arena.ev};
        launch.enqueue<false>(trace);
        CUDA(cudaEventSynchronize(arena.ev[6]));
        auto published = now();
        for (auto *j : jobs) {
            printf("grid nonce=%llu batch=%llu issuer=%ld ready=%ld deadline=%ld issue=%ld "
                   "published=%ld size=%u items=%u ops=%u total=%u padded=%u key_us=%ld\n",
                   (unsigned long long)j->nonce, (unsigned long long)jobs.front()->nonce,
                   syscall(SYS_gettid), j->ready, deadline, issue, published, n, j->h.items,
                   j->h.ops, total, n*width, key_us);
        }
    }
};

struct Scheduler {
    std::string policy;
    bool trace;
    std::mutex gate;
    std::shared_ptr<Batch> current;

    Result operator()(Arena &arena, std::vector<U> &words, U flags, Wide nonce, int64_t received) {
        if (flags != ipc::PassBits) fail("stage service requires GPU_SSA_MASK=31");
        Job job{arena, nonce};
        job.prepare(words);
        if (policy == "streams") {
            // In serial mode the common service gate covers this entire call.
            Batch batch{};
            batch.deadline = received;
            batch.jobs.push_back(&job);
            batch.launch(policy, trace);
            return job.result(trace);
        }
        // A group contains only fully validated, launchable jobs. Every
        // participant can issue the grid once the first job's window closes.
        std::unique_lock lock(gate);
        if (!current || now() >= current->deadline) {
            current = std::make_shared<Batch>();
            current->deadline = job.ready + WindowUs;
        }
        auto batch = current;
        batch->jobs.push_back(&job);
        auto end = ipc::Clock::time_point(std::chrono::microseconds(batch->deadline));
        if (!batch->changed.wait_until(lock, end, [&] { return batch->issued; })) {
            batch->issued = true;
            if (current == batch) current.reset();
            lock.unlock();
            batch->launch(policy, trace);
            lock.lock();
            batch->done = true;
            batch->changed.notify_all();
        } else {
            batch->changed.wait(lock, [&] { return batch->done; });
        }
        lock.unlock();
        return job.result(trace);
    }
};

int main(int argc, char **argv) try {
    if (argc != 4 || strcmp(argv[1], "--serve") || !getenv("GPU_STAGE_GRID"))
        fail("expected --serve slots live|serial and GPU_STAGE_GRID");
    Scheduler scheduler{getenv("GPU_STAGE_GRID"), getenv("GPU_STAGE_TRACE") != nullptr};
    if (scheduler.policy != "streams" && scheduler.policy != "compact" &&
        scheduler.policy != "padded" && scheduler.policy != "work")
        fail("unknown GPU_STAGE_GRID");
    return serve(argv[2], argv[3], scheduler);
} catch (const std::exception &e) {
    fprintf(stderr, "stage service: %s\n", e.what());
    return 1;
}
