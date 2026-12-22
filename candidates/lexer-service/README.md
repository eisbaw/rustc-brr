# Whole-library compilation with resident drivers

Run `nix-shell --run 'just lexer-service'` using the [library setup](../lexer-library/).
The cold comparison launches the Python Cargo wrapper, rustc and a
[quality worker](../lexer-quality/) per request. The steady comparison
uses a native Cargo client and a private local socket. It keeps two
rustc_driver processes per policy and device, one for projection and
one for publication. Each invocation gets a fresh compiler session.
Startup of the comparison pool is reported separately. The selected
GPU paths share a CUDA service. There is one selected unit per graph.

The dispatcher verifies the pinned tools, process configuration and
dependency identity. Each compiler uses a fixed working area in
/dev/shm. It is cleared between invocations. Copies to and from the
attempt directory are timed. Unselected units exec stock rustc. An
injected type-check request uses a dedicated compiler process because
it changes the provider configuration. The stale reply check uses the
live publisher. Both failures must leave the target unpublished.

This compares a combined change in dispatch and process lifetime.
Compare CUDA with the matching CPU service before attributing any
improvement to GPU work. Source edits, no-op builds and rejection
checks run outside the three paired release timings.
