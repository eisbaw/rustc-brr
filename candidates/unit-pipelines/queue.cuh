#pragma once

enum Schedule { Serial, Streams, Padded, Compact };
const char *names[] = {"serial", "streams", "padded", "compact"};

struct Launch {
    Unit *units;
    U count, width, publish_blocks, total;
    const Key *keys;
    cudaStream_t stream;
    cudaEvent_t *events;

    template <bool pointers> void enqueue(bool trace) {
        dim3 grid = keys ? dim3(total) : dim3(width, count);
        CUDA(cudaEventRecord(events[1], stream));
        if constexpr (pointers)
            fixup<<<dim3((width + 127) / 128, count), 128, 0, stream>>>(units);
        CUDA(cudaEventRecord(events[2], stream));
        items<Simplify, pointers><<<grid, 128, 0, stream>>>(units, keys);
        items<Transform, pointers><<<grid, 128, 0, stream>>>(units, keys);
        CUDA(cudaEventRecord(events[3], stream));
        if (trace)
            items<Lower, pointers, true><<<grid, 128, 0, stream>>>(units, keys);
        else
            items<Lower, pointers><<<grid, 128, 0, stream>>>(units, keys);
        CUDA(cudaEventRecord(events[4], stream));
        layout<<<dim3(1, count), LayoutThreads, 0, stream>>>(units);
        items<Emit, pointers><<<grid, 128, 0, stream>>>(units, keys);
        CUDA(cudaEventRecord(events[5], stream));
        publish_units<<<dim3(publish_blocks, count), 256, 0, stream>>>(units);
        CUDA(cudaGetLastError());
        CUDA(cudaEventRecord(events[6], stream));
    }
};
