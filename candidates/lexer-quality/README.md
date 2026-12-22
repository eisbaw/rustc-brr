# Register forwarding in the published module

Run `nix-shell --run 'just lexer-quality'` with the [library setup](../lexer-library/).
The [worker](worker.cu) runs the [iterator pass](../iterator-quality/optimize.cuh)
between branch validation and function sizing. Each iterator body has
one block. Callback frames use a different calling convention and the
derived methods have a separate selector. Both bypass the pass.

The paired CPU implementation uses the same transformation. The driver
requires the extra kernel in the one-shot device profile and repeats
the library and Cargo journey with unchanged consumer and timing rules.
