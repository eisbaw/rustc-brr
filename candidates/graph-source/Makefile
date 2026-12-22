src := candidates/graph-source
out ?= runs/graph-source
core ?= $(out)
nvcc := PATH=/usr/local/cuda/bin:/usr/bin:/bin /usr/local/cuda/bin/nvcc -ccbin /usr/bin/g++ -arch=sm_121 --default-stream per-thread -Xcompiler=-pthread
inputs := $(src)/Makefile $(src)/build.sh $(variant_inputs)
.PHONY: all
all: $(out)/cpu $(out)/gpu

$(out)/%.cpu.o: $(src)/%.cu $(inputs)
	g++ $(variant_flags) -x c++ -std=c++17 -O3 -Wall -Wno-missing-field-initializers -pthread -fno-strict-aliasing -MMD -MP -MF $@.d -c $< -o $@

$(out)/%.gpu.o: $(src)/%.cu $(inputs)
	$(nvcc) $(variant_flags) -std=c++17 -O3 -lineinfo -MD -MF $@.d -c $< -o $@

$(out)/cpu: $(out)/dependencies.cpu.o $(core)/lexer.cpu.o $(core)/worker.cpu.o
	g++ -pthread $^ -o $@

$(out)/gpu: $(out)/dependencies.gpu.o $(core)/lexer.gpu.o $(core)/worker.gpu.o
	$(nvcc) $^ -o $@

.DELETE_ON_ERROR:
-include $(wildcard $(out)/*.o.d)
