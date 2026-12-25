# Start the unit first that the rest of the build waits for longest

Cargo starts the unit first that the most others depend on, and takes all of them for equally long. A build script that compiles
a large C library for one crate then comes late: in a check of uv, `tikv-jemalloc-sys` was ready after 2.7 s, started after 7.8 s, and took
15.5 s, with which the check ended. CPU only, and only in Cargo. **It has helped, so it is part of [rustc-brr](../rustc-brr/README.md).** This folder has the measurements.

With `-Zcritical-path`, Cargo starts the unit first from which the longest path leads to the end of the build. The time for an
edge is the time until the metadata is there if the dependent needs no more than that, otherwise until the unit is done.

* **Times** come from earlier builds. They are in `$CARGO_HOME/.unit-times`, by name, version and kind of a unit, and also without the version. So they help
  after `cargo clean`, in another checkout, in another project with the same dependencies, and after an update. Builds from
  nothing and builds with old output have separate times. Pauses do not count.
* **Without a time** it guesses: 20 s for a build script of a package with `links`, which mostly compile a C library, 1 s for a library.
* The times change the order and nothing else. The file can be deleted, damaged or read-only.

The code is in the Cargo patch of [rustc-brr](../rustc-brr/README.md), and its test is `tests/order.py` there. The flag works without the rest of
rustc-brr and with any rustc. Unit tests in the patch check the order for a small graph, and damaged lines. Of Cargo's own tests, those that
build something pass and fail as in Cargo without the patch when the flag is forced on.

## Results

GX10, 20 cores, our optimized compiler with Headstart, builds from nothing, medians of 5 rounds in seconds. "No times": the file was
deleted before each build. In brackets the 95 % interval of the ratio to the old order.

| | old order | new order | no times |
|---|---:|---:|---:|
| ruff check | 13.39 | **11.61** (0.83-0.88) | 11.66 (0.86-0.88) |
| uv check | 23.82 | **20.44** (0.84-0.86) | 20.63 (0.86-0.87) |
| uv build | 31.58 | 29.81 (0.89-1.01) | |
| ruff build | 27.72 | 27.86 (0.97-1.04) | |

The build of ruff needs about 430 s of processor time, which are 21.5 s on 20 cores: no order helps much there.
Builds and checks of ripgrep and rust-analyzer, which compile no large C library, take as long as before (within 1.4 %).
Expected were 15 % for the check of uv and 8 % for the build of ruff (H-c71de01a, falsified). At first the guess for a C library
was 5 s, and without times the check of uv gained nothing.

## Not waiting for C libraries does not help

In ruff and uv, Rust crates wait 12 to 14 s for build scripts that compile C libraries. Cargo could let them start with what the script printed last
time, and check it at the end. Before building that, we measured what it could give at most: `no_wait.py` puts the libraries of an earlier build in
place and runs the same scripts next to the build, under one job server. It was no faster (medians of 5 rounds,
[raw data](../suite/results/no-wait.jsonl)):

| | as usual | nobody waits |
|---|---:|---:|
| ruff build | 16.2 | 17.2 |
| uv build | 26.8 | 28.4 |

The processors have enough other work while the scripts run. The emulation costs a little itself, as two Cargos do not know each other's priorities, so
a small gain is not excluded.

## Limits

* With `-Zheadstart`, a unit that links starts on metadata and then waits for the rlibs. This wait is missing in the paths.
* A build that is stopped (Ctrl-C) keeps no times. When many builds end at the same moment, the times of some are lost.
* If several crates fail, the order decides which error comes first, as it did before.
