// Load only the JIT machine code, layout, data segments and private inputs.
// The trusted startup driver verifies the cached image and bounds.
#include "abi.hpp"
#include "../resident-rustc/native.hpp"
#include <cuda.h>
#include <chrono>
#include <iostream>

using HostClock = chrono::steady_clock;
double elapsed(HostClock::time_point a,HostClock::time_point b){
    return chrono::duration<double,milli>(b-a).count();
}
void check(cudaError_t s){ensure(s==cudaSuccess,cudaGetErrorString(s));}
void driver(CUresult s){
    if(s!=CUDA_SUCCESS){
        const char *name=nullptr;
        cuGetErrorName(s,&name);
        throw runtime_error(name?name:"CUDA driver failure");
    }
}
template<class T>T *storage(size_t n,const T *data=nullptr){
    T *dst;
    check(cudaMalloc(&dst,sizeof(T)*n));
    if(data)check(cudaMemcpy(dst,data,sizeof(T)*n,cudaMemcpyHostToDevice));
    else check(cudaMemset(dst,0,sizeof(T)*n));
    return dst;
}
struct Image {
    Layout layout;
    Entry *entries;
    U initial_token;
    Element *elements;
    vector<L> globals;
    vector<B> initial;
    template<class T>vector<T> read(ifstream &in,U count){
        vector<T> data(count);in.read((char*)data.data(),sizeof(T)*count);
        ensure(bool(in),"truncated layout");
        return data;
    }
    Image(fs::path path){
        ifstream in(path,ios::binary);
        layout=read<Layout>(in,1)[0];
        ensure(layout.start<layout.functions&&layout.pages<=layout.limit&&layout.limit<=MaxPages,"layout limits");
        auto functions=read<Entry>(in,layout.functions);
        initial_token=functions[layout.start].token;
        entries=storage(layout.functions,functions.data());
        elements=storage(layout.table,read<Element>(in,layout.table).data());
        globals=read<L>(in,layout.globals);
        initial=read<B>(in,layout.pages*65536);
        ensure(in.peek()==EOF,"layout length");
    }
};

void copy_string(char *dst,const string &value){
    ensure(value.size()<PathSize,"long input");
    strcpy(dst,value.c_str());
}
State stage(Image &image,const fs::path &root,bool graph,bool dependency){
    State state{};
    state.entries=image.entries;
    state.token=image.initial_token;
    state.table=image.elements;
    state.globals=storage(image.globals.size(),image.globals.data());
    state.stack=storage<L>(Capacity);
    state.frames=storage<Resume>(Depth);
    auto &v=state.io;
    v.pages=image.layout.pages;
    v.memory=storage<B>(65536ull*image.layout.limit);
    check(cudaMemcpy(v.memory,image.initial.data(),image.initial.size(),cudaMemcpyHostToDevice));
    vector<B> blob;
    Files files{};
    vector<string> args{"rustc","--sysroot","/sys","--target","aarch64-unknown-linux-gnu","--edition=2021",
                        "--crate-name",dependency?"bench_input":graph?"tiny":"sample"};
    if(graph&&!dependency)
        args.insert(args.end(),{"--crate-type","bin","-O","-Cembed-bitcode=no","--emit=obj","--extern","bench_input=/libbench_input.rmeta"});
    else args.insert(args.end(),{"--crate-type","rlib","--emit=metadata","-o","/result.rmeta"});
    if(dependency)args.insert(args.end(),{"-O","-Cembed-bitcode=no"});
    args.push_back(dependency?"/lib.rs":graph?"/main.rs":"/test.rs");
    for(auto &arg:args)copy_string(files.argv[files.argc++],arg);
    files.count=files.fd[3].file=1;
    files.nodes[0].kind=3;
    copy_string(files.nodes[0].path,"/");
    ensure(!fs::is_symlink(root),"root");
    for(auto &file:fs::recursive_directory_iterator(root)){
        ensure(!file.is_symlink()&&files.count<MaxNodes,"VFS input");
        auto &node=files.nodes[files.count++];
        string path="/"+file.path().lexically_relative(root).string();
        ensure(path!="/program.idx"&&path!="/result.rmeta"&&path!="/libbench_input.rmeta","reserved path");
        copy_string(node.path,path);
        node.kind=file.is_directory()?3:4;
        if(node.kind==4){
            ensure(file.is_regular_file()&&blob.size()+file.file_size()<(1ull<<31),"file");
            Reader r(file.path());
            node.offset=blob.size();
            node.size=r.bytes.size();
            blob.insert(blob.end(),r.bytes.begin(),r.bytes.end());
        }
    }
    v.fs=storage(1,&files);
    v.blob=storage(blob.size(),blob.data());
    v.output=storage<B>(OutputCapacity*OutputSlots);
    return state;
}
__device__ Node *result(Vfs &io,const char *name){
    int i=io.find_file(name);
    if(io.trap||io.exitcode||i<0)return nullptr;
    auto &n=io.fs->nodes[i];
    return n.kind==4 && n.capacity && n.size && n.size<=n.capacity ? &n : nullptr;
}
__global__ void depend(State *jobs,State *deps){
    auto &src=deps[blockIdx.x].io;
    auto &dst=jobs[blockIdx.x].io;
    auto *file=result(src,"/result.rmeta");
    int id=dst.make("/libbench_input.rmeta",4);
    if(!file||id<0){dst.trap=106;return;}
    auto &node=dst.fs->nodes[id];
    node.size=file->size;
    memcpy(dst.data(node),src.data(*file),file->size);
}
__global__ void finish(State *jobs,Bridge *bridge){
    auto &io=jobs->io;
    auto *file=result(io,"/program.idx");
    if(!file||file->size>sizeof(bridge->data)){
        if(!io.trap&&!io.exitcode)io.trap=105;
        return;
    }
    memcpy(bridge->data,io.data(*file),file->size);
    bridge->size=file->size;
}
template<class T>void receive(T *dst,T *src,U count){
    check(cudaMemcpy(dst,src,count*sizeof(T),cudaMemcpyDeviceToHost));
}
void write(fs::path dest,const vector<B>&data){
    ensure(!data.empty()&&fs::create_directory(dest.parent_path()),"output");
    ofstream file(dest,ios::binary); file.write((char*)data.data(),data.size()); file.close();
    ensure(bool(file),"failed write");
}
int main(int argc,char **argv)try{
    auto start=HostClock::now();
    ensure(argc==3||(argc>=5&&argc<=9&&argc%2==1),"launch cache mode [in out]...");
    fs::path cache=argv[1];
    check(cudaSetDevice(0));
    size_t before,after,total;
    check(cudaMemGetInfo(&before,&total));
    U banks,width;
    ensure(bool(ifstream(cache/"banks")>>banks>>width) && banks&&width,"bank inventory");
    vector<CUfunction> functions(banks);
    for(U i=0;i<banks;i++){
        CUmodule module;
        driver(cuModuleLoad(&module,(cache/("rustc"+to_string(i)+".cubin")).c_str()));
        driver(cuModuleGetFunction(&functions[i],module,"compile"));
        driver(cuFuncLoad(functions[i]));
    }
    check(cudaMemGetInfo(&after,&total));
    auto loaded=HostClock::now();
    cerr<<"module_ms="<<elapsed(start,loaded)<<" bytes="<<before-after<<endl;
    if(string(argv[2])=="load")return 0;
    bool graph=string(argv[2])=="graph";
    U count=(argc-3)/2;
    ensure(count&&((graph&&count==1)||string(argv[2])=="metadata"),"mode");
    Image image(cache/"layout.bin");
    vector<State> states;
    vector<fs::path> outputs;
    for(U i=0;i<count;i++){
        auto dest=fs::absolute(argv[4+2*i]);
        dest=fs::canonical(dest.parent_path())/dest.filename();
        ensure(!fs::exists(fs::symlink_status(dest)) && find(outputs.begin(),outputs.end(),dest)==outputs.end(),"fresh output required");
        outputs.push_back(dest);
        states.push_back(stage(image,argv[3+2*i],graph,false));
    }
    Bridge *bridge=nullptr;
    Backend *backend=nullptr;
    if(graph){
        states.push_back(stage(image,argv[3],true,true));
        bridge=storage<Bridge>(1);
        backend=reserve_backend(bridge);
    }
    auto *jobs=storage(states.size(),states.data());
    L fuel=getenv("JIT_FUEL")?stoull(getenv("JIT_FUEL")):1000000000;
    // Device graph handles are private to each job. Every graph is
    // resident before the first compiler kernel starts.
    vector<CUgraphExec> roots;
    for(U j=0;j<states.size();j++){
        auto *state=jobs+j;
        auto *table=storage<CUgraphExec>(banks);
        vector<CUgraphExec> exec(banks);
        for(U i=0;i<banks;i++){
            CUgraph graph;
            CUgraphNode node;
            driver(cuGraphCreate(&graph,0));
            CUDA_KERNEL_NODE_PARAMS k{};
            k.func=functions[i];
            k.gridDimX=k.gridDimY=k.gridDimZ=k.blockDimX=k.blockDimY=k.blockDimZ=1;
            void *args[]={&state,&fuel,&table};
            k.kernelParams=args;
            driver(cuGraphAddKernelNode(&node,graph,nullptr,0,&k));
            driver(cuGraphInstantiate(&exec[i],graph,CUDA_GRAPH_INSTANTIATE_FLAG_DEVICE_LAUNCH));
            driver(cuGraphUpload(exec[i],nullptr));
            driver(cuGraphDestroy(graph));
        }
        check(cudaMemcpy(table,exec.data(),sizeof(CUgraphExec)*banks,cudaMemcpyHostToDevice));
        roots.push_back(exec.at((image.initial_token/Stride-1)/width));
    }
    check(cudaDeviceSynchronize());
    auto staged=HostClock::now();
    if(graph){
        driver(cuGraphLaunch(roots[1],nullptr));
        depend<<<1,1>>>(jobs,jobs+1);
        check(cudaGetLastError());
    }
    for(U i=0;i<count;i++)driver(cuGraphLaunch(roots[i],nullptr));
    if(graph){
        finish<<<1,1>>>(jobs,bridge);
        check(cudaGetLastError());
        enqueue_backend(backend);
    }
    check(cudaDeviceSynchronize());
    auto executed=HostClock::now();
    receive(states.data(),jobs,states.size());
    bool fail=false;
    for(U i=0;i<states.size();i++){
        auto &s=states[i];
        auto &io=s.io;
        Files files{};
        if(graph){
            receive(&files.log_size,&io.fs->log_size,1);
            ensure(files.log_size<=sizeof(files.log),"log");
            if(files.log_size)receive(files.log,io.fs->log,files.log_size);
        }else receive(&files,io.fs,1);
        ensure(files.log_size<=sizeof(files.log),"log");
        fwrite(files.log,1,files.log_size,stderr);
        cerr<<"job="<<i<<" status="<<io.exitcode<<" trap="<<io.trap<<" regions="<<io.steps<<" token="<<s.token
            <<" transfers="<<s.transfers<<" calls="<<s.calls<<" depth="<<s.high<<" pages="<<io.pages<<" import="<<io.service<<endl;
        if(io.exitcode||io.trap){fail=true;continue;}
        if(i>=count)continue;
        if(graph)write(outputs[i]/"result.o",final_elf(backend));
        else{
            vector<B> data;
            for(U j=0;j<files.count;j++){
                auto &file=files.nodes[j];
                if(file.capacity&&!strcmp(file.path,"/result.rmeta")){
                    ensure(file.size<=OutputCapacity,"size");
                    data.resize(file.size);
                    receive(data.data(),io.output+file.offset,file.size);
                }
            }
            write(outputs[i]/"result.rmeta",data);
        }
    }
    cerr<<"stage_ms="<<elapsed(loaded,staged)<<" execute_ms="<<elapsed(staged,executed)<<" publish_ms="<<elapsed(executed,HostClock::now())<<endl;
    return fail?1:0;
}catch(const exception &e){cerr<<e.what()<<endl;return 2;}
