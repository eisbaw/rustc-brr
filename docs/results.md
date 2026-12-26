# All numbers, and what they mean

The [README](../README.md) has the short version. This page has every compared setup, how certain the values are, and what we read out of them.

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold, and so are all
within 10% of it. In each table, all setups come from one series, in which they took turns, so no value compares builds of different days.

For builds, each value compares medians of 6 (5 for "tuned" in the first edit of uv), and each setup took each place in the order equally often. Differences below about 10% mean little.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory. One of the 864 builds is left out for that.
Little memory is left for files on their way to the disk, and the disk is slow at times. In 16 of 36 full builds of rust-analyzer, 11 of 36 full builds of ruff and 24 of 36 full builds of uv,
something waited for it for more than 3% of the time, and after edits in none. The slowest full build of the official compiler took at most 5%
longer than its fastest, but with rustc-brr it was 29% in uv. So the values for full builds of uv are the least certain
ones: single builds of rustc-brr were 1.29x to 1.66x as fast there. After an edit, the slowest build with rustc-brr took up to 19% longer than the fastest in
ripgrep, whose builds take a fraction of a second, and up to 10% in the others.

## What the setups are

* **Official**, which is 1x: Rust 1.100.0 with default settings.
* **Tuned**: the same compiler with the mold linker, 8 frontend threads, and only line tables as debug information, so a debugger shows lines
  but no variables. This needs none of our work, only a nightly compiler or `RUSTC_BOOTSTRAP=1`. On x86-64 Linux, Rust already uses a faster
  linker (lld) by default, so mold will give less there than here on 64-bit Arm.
* **rustc-brr**: the command `brr` from [candidates/rustc-brr](../candidates/rustc-brr/README.md), with nothing else set. It has the settings of "tuned", our compiler,
  wrapper and Cargo, and [Headstart](https://github.com/PowderworksCode/headstart), which is not our work. It generates code with Cranelift. Cargo also knows from earlier builds how
  long each crate takes, even for a full build.
* **rustc-brr with LLVM**: the same with `BRR_BACKEND=llvm`.
* **Official + Cranelift** and **Tuned + Cranelift**: the stable release has no Cranelift, so these two use the official build of a newer commit, the one that
  rustc-brr starts from. In an earlier and less careful series, that commit was 2% to 9% slower in full builds with LLVM, so
  its Cranelift may be a little better than it looks here. On the other hand, it cannot unwind: a panic always ends the program, even inside
  `catch_unwind`. In rustc-brr, panics work as usual, which costs time.

## The tables

### Full build from nothing

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.15x | 1.59x | 1.69x | 2.1x | **2.4x** |
| rust-analyzer | 0.96x | 1.71x | 1.66x | 2.5x | **2.8x** |
| ruff | 1.00x | 1.15x | 1.44x | 1.13x | **1.81x** |
| uv | 1.03x | 1.26x | 1.24x | **1.44x** | **1.51x** |

### First edit after a full build

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.33x | 2.0x | 2.2x | **2.6x** | **2.7x** |
| rust-analyzer | 1.16x | 1.90x | 1.91x | **5.4x** | **5.5x** |
| ruff | 0.99x | 1.47x | 1.51x | 1.85x | **2.4x** |
| uv | 1.14x | 2.5x | 2.4x | **6.4x** | **6.5x** |

### Edit that adds a line in a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.30x | 2.1x | 2.2x | **2.6x** | **2.9x** |
| rust-analyzer | 1.14x | 1.88x | 1.87x | **5.5x** | **5.4x** |
| ruff | 0.90x | 1.36x | 1.37x | 1.70x | **2.1x** |
| uv | 1.14x | 2.6x | 2.5x | **7.1x** | **7.1x** |

### Edit inside a line of a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.33x | 2.1x | 2.2x | **4.7x** | **5.0x** |
| rust-analyzer | 1.12x | 1.91x | 1.86x | **6.1x** | **6.2x** |
| ruff | 0.89x | 1.40x | 1.35x | **2.3x** | **2.2x** |
| uv | 1.16x | 2.7x | 2.6x | **11.3x** | **11.3x** |

### New function at the end of a library file

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.35x | 2.1x | 2.1x | 4.7x | **5.2x** |
| rust-analyzer | 1.16x | 1.94x | 1.91x | **6.3x** | **6.4x** |
| ruff | 1.03x | 1.35x | 1.57x | 1.67x | **2.3x** |
| uv | 1.17x | 2.5x | 2.4x | **11.4x** | **11.5x** |

### Edit in the program itself

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.36x | **2.5x** | **2.6x** | **2.5x** | **2.7x** |
| rust-analyzer | 1.22x | 3.8x | 3.8x | **5.3x** | **5.2x** |
| ruff | 0.83x | 3.2x | 3.2x | **4.0x** | **4.3x** |
| uv | 1.16x | **9.8x** | **10.1x** | 9.2x | **9.2x** |

### `cargo check` from nothing

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.40x | **1.77x** |
| rust-analyzer | 1.59x | **2.3x** |
| ruff | 1.22x | **1.39x** |
| uv | 0.98x | **1.08x** |

### `cargo check` after an edit inside a line

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | **0.88x** | **0.95x** |
| rust-analyzer | 0.93x | **3.0x** |
| ruff | 0.91x | **1.49x** |
| uv | 0.90x | **2.5x** |

### Building all tests after an edit

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.93x | **3.5x** |
| ruff | **1.30x** | 0.97x |
| uv | **7.6x** | 5.5x |

### Full build without state for later edits

| Project | rustc-brr | Time that it saves without the state |
| --- | ---: | ---: |
| rust-analyzer | 2.8x | 14% |
| ruff | 1.94x | 10% |
| uv | 1.45x | 4% |

The edits:

* **First edit after a full build:** the function gets a line with a new text. The compiler saves some state only then, so it can take a little longer than the same edit later.
* **Edit that adds a line:** the same later. All lines below it move, by another number each time.
* **Edit inside a line:** the text in that line gets other characters, and nothing moves.
* **New function at the end of a library file:** it is public, and the function above calls it. No line moves, so this is a best case for us, too. In the middle of a file, expect less.
* **Edit in the program itself:** as inside a line, but in the topmost crate.

## Checks, tests, and builds without state

These have series of their own, in which their setups took turns: 6 builds for each value for checks and for builds without state, and 3 for tests.

* **`cargo check`** generates no code. It is measured from nothing, and after an edit inside a line of a library. After the edit, "tuned" is 8% to 13% slower than the default settings in all four projects. The 8 threads are the reason (see below). The slowest check took at most 23% longer than the fastest of the same setup.
* **Building all tests** (`cargo test --no-run --workspace`) after the same edit makes every test program that contains the library.
  **These values are uncertain.** With rustc-brr, something waited for memory for 34% to 68% of the time in ruff and uv, and with "tuned" for at most 10%. The official compiler took 38 to 72 s in uv, and something waited for the disk for 54% to 69% of that, so the values above 5x there say more about this machine than about the compilers. With rustc-brr, there is little to compile first, so many linkers run at once: up to 25 in uv, and 8 with "tuned". Files that they need are then pushed out of memory and read again from the disk ([counts](../candidates/suite/results/waits.txt)). The huge memory pages that our wrapper asks for after an edit make it worse. Without them (`MALLOC_CONF= brr test`), these builds took 31% less time in ruff and 23% less in uv ([data](../candidates/suite/results/tests-why.jsonl), medians of 4). That is still 18% to 21% longer than with "tuned". rust-analyzer was not measured.
* **Without state:** in dev builds, rustc saves state for your own crates, so that the next build after an edit has less to do. If a build server starts with
  an empty build folder and throws it away afterwards, this is wasted, and `CARGO_INCREMENTAL=0` switches it off. In that table it is off on both sides. The last column compares rustc-brr
  with itself. ripgrep was not measured. A new build server with fewer cores will gain less, and Cargo knew from earlier builds how long each crate takes.
* While you develop, leave the state on: without it, our first build after an edit took 1.6 to 1.8 times as long in an older series ([data](../candidates/suite/results/noinc.jsonl)).

## What we see in them

* **For full builds, rustc-brr has the best value in all four projects**, 1.51x to 2.8x. The settings and Cranelift alone, without
  any of our work, already give 1.24x to 1.69x. On top of that, rustc-brr, which includes Headstart, is 1.4x as fast in ripgrep, 1.7x in rust-analyzer, 1.3x in ruff and 1.2x in uv. The series does not
  show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time, not because there is less work.** All this was measured with 20 cores.
  Compared with the official compiler, rustc-brr needs 0.6 to 1.1 times the processor time, and with LLVM 1.1 to 1.3 times, about the same as
  "tuned". Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the
  three larger projects hardly get shorter from that. The exception is ruff, where most of the gain with Cranelift is less work. With fewer cores,
  expect less from our work and more from Cranelift.
* With LLVM, our full build of ruff is no faster than the tuned compiler. Both need the same processor time. We do not know why yet.
* **All values for processor time leave out the linker mold**, so they are too low for "tuned" and rustc-brr, which use it, and right for the official compiler, which
  uses another one. mold works in a process that our harness did not count. We are measuring them again. In full builds the linker is a small part, but after an edit it can be most of the work.
* **After an edit, there is less work to do.** For an edit inside a line, rustc-brr needs 10% to 53% of the processor time of the official compiler, without its linker. It is 2.4x as fast as "tuned" in ripgrep, 3.3x in rust-analyzer, 1.6x in ruff and 4.2x in uv.
* **The 8 threads cost "tuned" time after an edit.** After an edit inside a line, "tuned" takes 5% to 13% less time for a check with one thread than with 8, and 5% to 12% less for a build. With one thread, its checks are 0.98x to 1.08x as fast as with the default settings. We compare with 8 threads everywhere, so for such an edit "tuned" could be a little better than our tables show: rustc-brr would then be 1.5x to 3.8x as fast as "tuned", not 1.6x to 4.3x. rustc-brr itself keeps its 8 threads: fewer save at most 5% of a check, and builds after the edit take up to 26% longer.
  ([data](../candidates/suite/results/threads-edits.jsonl), medians of 6)
* **Lines that move cost us more than others.** Compared with an edit inside a line, an edit that adds a line takes longer with rustc-brr: 92% in ripgrep, 19% in rust-analyzer, 7% in ruff and 55% in uv. With "tuned" it is at most 13%. Crates that use
  generic or inline functions from the edited file are compiled again, because their debug information contains the lines. That is still 1.4x to 2.9x as fast as "tuned".
* **In an edit of the program itself, no other crate has to be compiled**, so there is nothing to leave out. rustc-brr is still 1.1x as fast as "tuned" in ripgrep, 1.3x in rust-analyzer and 1.3x in ruff. In uv, "tuned" is faster: a build takes 7% longer with rustc-brr. The edited
  crate has only 14 lines there, so the build is almost only the linker, and mold is much faster than the default one. rustc-brr also writes down what the program has used, for the next build.
* After an edit, Cranelift makes little difference with our work: in rust-analyzer and uv, rustc-brr with LLVM and with Cranelift differ by at most 3%. In ripgrep, LLVM takes 5% to 11% longer. In ruff, it takes up to 37% longer, except for an edit inside a line, where LLVM is 4% faster.
* **After an edit, our wrapper asks for huge memory pages**, for each crate that was compiled in the same build folder before. With an older version and
  Cranelift, that saved 5% to 15% of the time after an edit in one library, and 3% to 15% if all crates of the project are compiled again
  ([data](../candidates/suite/results/again.jsonl)). It needed more memory: after an edit inside a function 8% to 11%, about 80 to 125 MB, and
  up to 150 MB if all are compiled again ([data](../candidates/suite/results/memory-again.jsonl), medians of 3 rounds, without ripgrep). The
  official compiler has the same allocator, so an environment variable (`MALLOC_CONF`) would give it huge pages as well. "Tuned" does not
  have that, so a part of our lead after an edit is this setting.
* In full builds, the wrapper does not ask for them, because huge pages can make those much slower: 1.2x to 1.5x in two pairs of builds each
  of rust-analyzer and uv ([data](../candidates/suite/results/huge-pages.txt)). Free memory was in small pieces, and many compilers at once
  looked in vain for blocks of 2 MB. With enough free blocks they can help: in a single round a few hours earlier, full builds of the tuned
  compiler were 5% to 9% faster with them.
  A first series had full builds 3% to 4% slower with the new wrapper in three projects, and 5% faster in uv, although it does almost
  nothing there. By our limit of 3%, that refuted the idea (H-135c471e), so we repeated it with a control and a balanced order. There, the
  medians differ by at most 0.7%, and those of two identical copies of the old wrapper by up to 2.4%
  ([data](../candidates/suite/results/full.jsonl)). So we found no slowdown, but one of a few percent is not excluded.

Measured on a small workstation with 20 Arm cores (a GX10). Before each build, the files of all other setups are taken out of memory, and its own
are read in, as on a machine with a single setup. The raw data, in seconds, are in [brr.jsonl](../candidates/suite/results/brr.jsonl) for builds,
[brr-check.jsonl](../candidates/suite/results/brr-check.jsonl), [brr-tests.jsonl](../candidates/suite/results/brr-tests.jsonl) and
[brr-state.jsonl](../candidates/suite/results/brr-state.jsonl).
[speedups.py](../candidates/suite/speedups.py) makes the tables from them.
