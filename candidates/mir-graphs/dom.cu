// Replay frozen MIR graphs. All IDs are graph-local except offsets into packed buffers.
#include <cuda_runtime.h>
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <numeric>
#include <string>
#include <vector>

using namespace std;
using U = unsigned;
static constexpr U Missing = ~0u;
constexpr int Threads = 128;
constexpr int MaxBlocks = 4096;
using Clock = chrono::steady_clock;

#define CUDA(expr) do { cudaError_t e = (expr); if (e != cudaSuccess) { \
    fprintf(stderr, "%s: %s\n", #expr, cudaGetErrorString(e)); exit(1); } } while (0)
void check(bool valid, const char* message) {
    if (!valid) { fprintf(stderr, "%s\n", message); exit(1); }
}
double elapsed(Clock::time_point start) {
    return chrono::duration<double, micro>(Clock::now()-start).count();
}

struct Graph {
    vector<U> offsets, edges;
    U size() const { return offsets.size()-1; }
};
U word(ifstream &in) {
    U n;
    check(bool(in.read(reinterpret_cast<char*>(&n), sizeof n)), "Truncated CFG");
    return n;
}
Graph read_graph(ifstream &in) {
    Graph g;
    U n = word(in);
    check(n && n <= MaxBlocks, "Invalid CFG size");
    g.offsets.push_back(0);
    for (U i=0; i<n; ++i) {
        U count = word(in);
        check(count <= 100000, "Invalid degree");
        while (count--) {
            U target = word(in);
            check(target < n, "Invalid successor");
            g.edges.push_back(target);
        }
        g.offsets.push_back(g.edges.size());
    }
    return g;
}

// CPU reference. Classic Lengauer-Tarjan using DFS numbers and ancestor
// path compression. Buckets are linked lists over reusable scratch.
struct Reference {
    U rank[MaxBlocks], vertex[MaxBlocks], parent[MaxBlocks], count;
    U head[MaxBlocks], link[MaxBlocks], semi[MaxBlocks], ancestor[MaxBlocks];
    U label[MaxBlocks], idom[MaxBlocks], offsets[MaxBlocks+1];
    vector<U> pred;

    void dfs(const Graph &g, U v, U from) {
        U r = count++;
        vertex[r] = v;
        rank[v] = r;
        parent[r] = from;
        for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j)
            if (rank[g.edges[j]] == Missing) dfs(g, g.edges[j], r);
    }
    U eval(U v) {
        U a = ancestor[v];
        if (a != Missing && ancestor[a] != Missing) {
            U best = eval(a);
            if (semi[best] < semi[label[v]]) label[v] = best;
            ancestor[v] = ancestor[a];
        }
        return label[v];
    }
    void run(const Graph &g, U* output) {
        fill_n(rank, g.size(), Missing);
        fill_n(output, g.size(), Missing);
        count = 0;
        dfs(g, 0, Missing);
        fill_n(offsets, count, 0);
        for (U i=0; i<count; ++i) {
            U v = vertex[i];
            for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j) ++offsets[rank[g.edges[j]]];
        }
        partial_sum(offsets, offsets+count, offsets);
        offsets[count] = offsets[count-1];
        pred.resize(offsets[count]);
        for (U i=0; i<count; ++i) {
            head[i] = ancestor[i] = Missing;
            label[i] = semi[i] = i;
            U v = vertex[i];
            for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j)
                pred[--offsets[rank[g.edges[j]]]] = i;
        }
        for (U v=count-1; v>0; --v) {
            for (U i=offsets[v]; i<offsets[v+1]; ++i)
                semi[v] = min(semi[v], semi[eval(pred[i])]);
            link[v] = head[semi[v]];
            head[semi[v]] = v;
            U p = parent[v];
            ancestor[v] = p;
            for (U w=head[p]; w!=Missing; w=link[w]) {
                U a = eval(w);
                idom[w] = semi[a] < semi[w] ? a : p;
            }
            head[p] = Missing;
        }
        output[0] = 0;
        for (U v=1; v<count; ++v) {
            if (idom[v] != semi[v]) idom[v] = idom[idom[v]];
            output[vertex[v]] = vertex[idom[v]];
        }
    }
};

// Offsets are indices into a single upload. Device writes a packed idom
// array followed by one convergence counter per graph.
struct Packed {
    vector<U> words, inverse;
    U small, large, nodes;
    U order[MaxBlocks], number[MaxBlocks], used;
    void visit(const Graph &g, U v) {
        number[v] = 0;
        for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j)
            if (number[g.edges[j]] == Missing) visit(g, g.edges[j]);
        order[used++] = v;
    }
    void pack(const Graph *graphs, U count, U *upload) {
        small = large = nodes = 0;
        words.assign(count*3, 0);
        inverse.clear();
        U base = 0;
        for (U k=0; k<count; ++k) {
            const Graph &g = graphs[k];
            fill_n(number, g.size(), Missing);
            used = 0;
            visit(g, 0);
            reverse(order, order+used);
            U descriptor = 3*(used<=32 ? small++ : count-1-large++);
            U offset = words.size();
            words[descriptor] = offset;
            words[descriptor+1] = nodes;
            words[descriptor+2] = used;
            for (U i=0; i<used; ++i) {
                inverse.push_back(base+order[i]);
                number[order[i]] = i;
            }
            words.resize(offset+used+1, 0);
            for (U v=0; v<g.size(); ++v)
                if (number[v] != Missing)
                    for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j)
                        ++words[offset+number[g.edges[j]]];
            U cursor = words.size();
            for (U i=0; i<used; ++i) {
                cursor += words[offset+i];
                words[offset+i] = cursor;
            }
            words[offset+used] = cursor;
            words.resize(cursor);
            for (U v=0; v<g.size(); ++v)
                if (number[v] != Missing)
                    for (U j=g.offsets[v]; j<g.offsets[v+1]; ++j) {
                        U p = --words[offset+number[g.edges[j]]];
                        words[p] = number[v];
                    }
            nodes += used;
            base += g.size();
        }
        copy(words.begin(), words.end(), upload);
    }
};

__global__ void warp_dom(const U* input, U *output, U *passes, U count) {
    constexpr U all = ~0u;
    U graph = (blockIdx.x*blockDim.x+threadIdx.x)/32;
    if (graph>=count) return;
    U lane=threadIdx.x%32;
    const U *d=input+graph*3, *pred=input+d[0];
    U n=d[2], dom=lane ? all : 1, step=0;
    __shared__ U masks[Threads];
    U *row = masks+(threadIdx.x/32)*32;
    for (;;) {
        row[lane] = dom;
        __syncwarp();
        U next=dom;
        if (lane && lane<n) {
            for (U j=pred[lane]; j<pred[lane+1]; ++j) next &= row[input[j]];
            next |= 1u<<lane;
        }
        __syncwarp();
        ++step;
        if (!__any_sync(all,next!=dom)) break;
        dom=next;
    }
    // A strict dominator always has a smaller reverse-postorder index.
    if (lane<n) output[d[1]+lane] = lane ? 31-__clz(dom & ~(1u<<lane)) : 0;
    if (!lane) passes[graph]=step;
}

// All parents precede their children. Skip 32 ancestors only if the
// jump cannot cross the other node in reverse postorder.
__device__ U intersect(U a, U b, const U *parent, const U *jump) {
    while (a!=b) {
        if (a>b) a=jump[a]>=b ? jump[a] : parent[a];
        else b=jump[b]>=a ? jump[b] : parent[b];
    }
    return a;
}

__global__ void block_dom(const U* input, U *output, U *passes, U offset) {
    U graph = offset+blockIdx.x;
    const U *d=input+graph*3, *pred=input+d[0];
    U n=d[2], step=0;
    extern __shared__ U both[];
    U *current=both, *next=both+n, *jump=both+2*n;
    // A reachable non-entry block always has an earlier predecessor.
    // Seed a spanning tree, then intersect all predecessor ancestor chains.
    for (U v=threadIdx.x; v<n; v+=blockDim.x) {
        U parent=v;
        for (U j=pred[v]; j<pred[v+1]; ++j) parent=min(parent,input[j]);
        current[v]=parent;
    }
    __syncthreads();
    for (;;) {
        // A shared jump table prevents long pointer chases from dominating
        // exceptional joins. Build by doubling without modifying current.
        const U *prev=current;
        for (U i=0; i<5; ++i) {
            U *dst=i%2 ? next : jump;
            for (U v=threadIdx.x; v<n; v+=blockDim.x) dst[v]=prev[prev[v]];
            __syncthreads();
            prev=dst;
        }
        bool changed=false;
        constexpr U full=~0u;
        U lane=threadIdx.x%32;
        for (U base=0; base<n; base+=blockDim.x) {
            U v=base+threadIdx.x;
            U heavy=__ballot_sync(full,v<n && pred[v+1]-pred[v]>=8);
            if (v<n && !(heavy & (1u<<lane))) {
                U parent=current[v];
                for (U j=pred[v]; parent && j<pred[v+1]; ++j)
                    parent=intersect(parent,input[j],current,jump);
                next[v]=parent;
                changed |= current[v]!=parent;
            }
            // One warp cooperates on each heavy merge. Intersection in
            // the immutable previous tree is associative and idempotent.
            while (heavy) {
                U node=base+(threadIdx.x-lane)+__ffs(heavy)-1;
                heavy &= heavy-1;
                U parent=current[node];
                for (U j=pred[node]+lane; parent && j<pred[node+1]; j+=32)
                    parent=intersect(parent,input[j],current,jump);
                for (U stride=16; stride; stride/=2) {
                    U other=__shfl_down_sync(full,parent,stride);
                    if (lane<stride) parent=intersect(parent,other,current,jump);
                }
                if (!lane) {
                    next[node]=parent;
                    changed |= current[node]!=parent;
                }
            }
        }
        ++step;
        if (!__syncthreads_or(changed)) break;
        U *old=current; current=next; next=old;
    }
    for (U v=threadIdx.x; v<n; v+=blockDim.x) output[d[1]+v]=current[v];
    if (!threadIdx.x) passes[graph]=step;
}

struct Device {
    U *upload, *download, *input, *output;
    cudaEvent_t begin, uploaded, computed, done;
    void init(size_t words, size_t results) {
        CUDA(cudaMallocHost(&upload, words*sizeof(U)));
        CUDA(cudaMallocHost(&download, results*sizeof(U)));
        CUDA(cudaMalloc(&input, words*sizeof(U)));
        CUDA(cudaMalloc(&output, results*sizeof(U)));
        CUDA(cudaEventCreate(&begin));
        CUDA(cudaEventCreate(&uploaded));
        CUDA(cudaEventCreate(&computed));
        CUDA(cudaEventCreate(&done));
    }
    void run(const Packed &p, U max_n) {
        CUDA(cudaEventRecord(begin));
        CUDA(cudaMemcpyAsync(input, upload, p.words.size()*sizeof(U), cudaMemcpyHostToDevice));
        CUDA(cudaEventRecord(uploaded));
        if (p.small)
            warp_dom<<<(p.small+Threads/32-1)/(Threads/32),Threads>>>(input,output,output+p.nodes,p.small);
        if (p.large)
            block_dom<<<p.large,Threads,3*max_n*sizeof(U)>>>(input,output,output+p.nodes,p.small);
        CUDA(cudaGetLastError());
        CUDA(cudaEventRecord(computed));
        CUDA(cudaMemcpyAsync(download, output, (p.nodes+p.small+p.large)*sizeof(U), cudaMemcpyDeviceToHost));
        CUDA(cudaEventRecord(done));
        CUDA(cudaEventSynchronize(done));
    }
    ~Device() {
        CUDA(cudaFree(input));
        CUDA(cudaFree(output));
        CUDA(cudaFreeHost(upload));
        CUDA(cudaFreeHost(download));
        for (auto event : {begin,uploaded,computed,done}) CUDA(cudaEventDestroy(event));
    }
};

float micros(cudaEvent_t start, cudaEvent_t stop) {
    float ms;
    CUDA(cudaEventElapsedTime(&ms,start,stop));
    return ms*1000;
}

void measure(const Graph *graphs, U count, U batch, Device &dev, bool corrupt) {
    U total=0, max_n=0;
    for (U i=0; i<count; ++i) {
        total+=graphs[i].size();
        max_n=max(max_n,graphs[i].size());
    }
    vector<U> cpu(total), gpu(total);
    Packed p;
    Reference ref;
    for (int trial=0; trial<=20; ++trial) {
        double cpu_us, pack_us, wall_us, map_us;
        auto host = [&] {
            auto start=Clock::now();
            U pos=0;
            for (U i=0; i<count; ++i) {
                ref.run(graphs[i],cpu.data()+pos);
                pos+=graphs[i].size();
            }
            cpu_us=elapsed(start);
        };
        auto device = [&] {
            auto start=Clock::now();
            p.pack(graphs,count,dev.upload);
            pack_us=elapsed(start);
            dev.run(p,max_n);
            auto mapping=Clock::now();
            fill(gpu.begin(),gpu.end(),Missing);
            for (U k=0; k<count; ++k) {
                U base=p.words[3*k+1], n=p.words[3*k+2];
                for (U j=0; j<n; ++j) {
                    U dom=dev.download[base+j];
                    check(dom<n, "Invalid dominator returned");
                    gpu[p.inverse[base+j]]=p.inverse[base+dom]-p.inverse[base];
                }
            }
            map_us=elapsed(mapping);
            wall_us=elapsed(start);
        };
        if (trial%2) { host(); device(); } else { device(); host(); }
        if (corrupt) gpu[0]=Missing;
        if (cpu!=gpu) {
            U pos=mismatch(cpu.begin(),cpu.end(),gpu.begin()).first-cpu.begin();
            fprintf(stderr,"Dominator mismatch batch=%u index=%u CPU=%u GPU=%u\n",
                    batch,pos,cpu[pos],gpu[pos]);
            exit(2);
        }
        if (!trial) continue;
        U* steps=dev.download+p.nodes;
        printf("%u,%d,%u,%u,%u,%u,%u,%zu,%u,%u,%u,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f,%.3f\n",
               batch, trial, p.small, p.large, max_n, total, p.nodes, p.words.size()*sizeof(U),
               (p.nodes+count)*U(sizeof(U)), *max_element(steps,steps+count),
               accumulate(steps,steps+count,0u), cpu_us,wall_us,pack_us,micros(dev.begin,dev.uploaded),
               micros(dev.uploaded,dev.computed),micros(dev.computed,dev.done),map_us);
    }
}

int main(int argc, char **argv) {
    check(argc==2 || (argc==3 && string(argv[2])=="--corrupt"), "usage: dom input [--corrupt]");
    ifstream in(argv[1], ios::binary);
    U units=word(in);
    check(units && units<=128, "Invalid unit count");
    vector<Graph> graphs;
    vector<U> ranges{0};
    size_t words=0, results=0;
    for (U i=0; i<units; ++i) {
        U count=word(in);
        check(count && graphs.size()+count<=20000,"Invalid graph count");
        for (U j=0; j<count; ++j) {
            graphs.push_back(read_graph(in));
            const Graph &g=graphs.back();
            words+=3+g.offsets.size()+g.edges.size();
            results+=g.size()+1;
        }
        ranges.push_back(graphs.size());
    }
    check(in.peek()==EOF,"Trailing graph records");
    Device dev;
    auto start=Clock::now();
    dev.init(words,results);
    fprintf(stderr,"CUDA setup %.3f us, %zu bytes per side\n",elapsed(start),(words+results)*sizeof(U));
    printf("batch,trial,warps,ctas,max_nodes,blocks,reachable,upload_bytes,download_bytes,max_rounds,total_rounds,cpu_us,gpu_wall_us,pack_us,upload_us,kernels_us,download_us,remap_us\n");
    measure(graphs.data(),graphs.size(),0,dev,argc==3);
    for (U i=0; i<units; ++i)
        measure(graphs.data()+ranges[i],ranges[i+1]-ranges[i],i+1,dev,false);
}
