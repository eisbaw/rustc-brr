# Share all compiler objects and the matched host worker with graph-ident.
out := runs/graph-mapped
previous := runs/graph-ident
runtime := runs/lexer-runtime
nvcc := PATH=/usr/local/cuda/bin:/usr/bin:/bin /usr/local/cuda/bin/nvcc -ccbin /usr/bin/g++ -arch=sm_121 --default-stream per-thread -Xcompiler=-pthread
.PHONY: all
all: $(out)/cpu $(out)/gpu
$(out)/cpu: $(previous)/cpu
	cp $< $@
$(out)/worker.gpu.o: candidates/graph-source/worker.cu candidates/graph-mapped/Makefile
	$(nvcc) -DLEXER_REGISTER_ABI -DGRAPH_MAPPED -std=c++17 -O3 -lineinfo -MD -MF $@.d -c $< -o $@
$(out)/gpu: $(previous)/dependencies.gpu.o $(runtime)/lexer.gpu.o $(out)/worker.gpu.o
	$(nvcc) $^ -o $@
.DELETE_ON_ERROR:
-include $(out)/worker.gpu.o.d
