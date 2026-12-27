# All numbers, and what they mean

The [README](../README.md) has the short version. This page has every compared setup, how certain the values are, and what we read out of them.

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold, and so are all
within 10% of it. In each table, all setups come from one series, in which they took turns, so no value compares builds of different days.

For builds, each value compares medians of 6, and each setup took each place in the order equally often. Differences below about 10% mean little.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory. None of the 864 builds had to be left out for that.
Little memory is left for files on their way to the disk, and the disk is slow at times. In 14 of 36 full builds of rust-analyzer, 9 of 36 full builds of ruff and 25 of 36 full builds of uv,
something waited for it for more than 3% of the time, and after edits in none. The slowest full build of the official compiler took at most 6%
longer than its fastest, but with rustc-brr it was 20% in ruff. So the values for full builds of ruff are the least certain
ones: single builds of rustc-brr were 1.60x to 1.91x as fast there. After an edit, the slowest build with rustc-brr took up to 22% longer than the fastest in
ripgrep, whose builds take a fraction of a second, and up to 18% in the others.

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
| ripgrep | 1.15x | 1.60x | 1.68x | 2.2x | **2.4x** |
| rust-analyzer | 1.01x | 1.75x | 1.71x | 2.6x | **2.9x** |
| ruff | 1.04x | 1.16x | 1.47x | 1.10x | **1.86x** |
| uv | 1.06x | 1.19x | 1.25x | **1.40x** | **1.54x** |

### First edit after a full build

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.29x | 2.0x | 2.2x | **2.9x** | **2.9x** |
| rust-analyzer | 1.11x | 1.87x | 1.87x | **5.6x** | **5.8x** |
| ruff | 0.97x | 1.44x | 1.46x | 2.3x | **3.2x** |
| uv | 1.18x | 2.5x | 2.4x | **6.8x** | **6.9x** |

### Edit that adds a line in a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.30x | 2.0x | 2.2x | **2.7x** | **2.9x** |
| rust-analyzer | 1.11x | 1.88x | 1.85x | **5.7x** | **5.7x** |
| ruff | 0.89x | 1.36x | 1.37x | 2.2x | **3.0x** |
| uv | 1.15x | 2.5x | 2.5x | **7.4x** | **7.5x** |

### Edit inside a line of a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.35x | 2.2x | 2.2x | **4.9x** | **5.1x** |
| rust-analyzer | 1.14x | 1.89x | 1.88x | **6.7x** | **7.1x** |
| ruff | 0.92x | 1.42x | 1.38x | **3.3x** | **3.4x** |
| uv | 1.13x | 2.7x | 2.6x | **11.6x** | **11.9x** |

### New function at the end of a library file

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.37x | 2.1x | 2.2x | 5.2x | **5.7x** |
| rust-analyzer | 1.15x | 1.94x | 1.89x | **6.9x** | **7.1x** |
| ruff | 1.02x | 1.36x | 1.58x | 2.5x | **3.1x** |
| uv | 1.14x | 2.5x | 2.4x | **12.1x** | **12.0x** |

### Edit in the program itself

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.35x | **2.6x** | **2.6x** | **2.7x** | **2.8x** |
| rust-analyzer | 1.20x | 3.8x | 3.7x | **6.1x** | **6.0x** |
| ruff | 0.81x | 3.1x | 3.2x | **4.2x** | **4.6x** |
| uv | 1.29x | 10.5x | **10.8x** | **11.7x** | **11.9x** |

### `cargo check` from nothing

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.40x | **1.76x** |
| rust-analyzer | 1.59x | **2.3x** |
| ruff | 1.22x | **1.39x** |
| uv | 0.98x | **1.08x** |

### `cargo check` after an edit inside a line

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 0.90x | **1.05x** |
| rust-analyzer | 0.92x | **3.1x** |
| ruff | 0.91x | **2.3x** |
| uv | 0.91x | **2.7x** |

### Building all tests after an edit

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.90x | **3.5x** |
| ruff | **1.59x** | 1.37x |
| uv | 6.8x | **11.8x** |

### Full build without state for later edits

| Project | rustc-brr | Time that it saves without the state |
| --- | ---: | ---: |
| rust-analyzer | 2.8x | 16% |
| ruff | 1.92x | 9% |
| uv | 1.52x | 13% |

The edits:

* **First edit after a full build:** the function gets a line with a new text. The compiler saves some state only then, so it can take a little longer than the same edit later.
* **Edit that adds a line:** the same later. All lines below it move, by another number each time.
* **Edit inside a line:** the text in that line gets other characters, and nothing moves.
* **New function at the end of a library file:** it is public, and the function above calls it. No line moves, so this is a best case for us, too. In the middle of a file, expect less.
* **Edit in the program itself:** as inside a line, but in the topmost crate.

## Checks, tests, and builds without state

These have series of their own, in which their setups took turns: 6 builds for each value, and 10 for the tests.

* **`cargo check`** generates no code. It is measured from nothing, and after an edit inside a line of a library. After the edit, "tuned" is 8% to 11% slower than the default settings in all four projects. The 8 threads are the reason (see below). The slowest check took at most 22% longer than the fastest of the same setup.
* **Building all tests** (`cargo test --no-run --workspace`) after the same edit makes every test program that contains the library.
  **These values are uncertain.** With rustc-brr there is little to compile first, so many linkers run at once and need more memory than this machine has free. In ruff, its slowest build took 18.8 s and its
fastest 5.9 s, so "tuned" was faster in 8 of 10 rounds. In uv, rustc-brr was faster than "tuned" in 9 of 10 rounds, and in ripgrep in all 10. The official compiler took 39 to 65 s
in uv, and for 42% to 64% of that something waited for the disk, so the values above 5x there say more about this machine than about the compilers. In the version of
rustc-brr that we published before, "tuned" was faster in uv, too: mold then asked for huge memory pages in these builds, as it does by default
([data](../candidates/suite/results/linkers-pages.jsonl)). rust-analyzer was not measured.
* **Without state:** in dev builds, rustc saves state for your own crates, so that the next build after an edit has less to do. If a build server starts with
  an empty build folder and throws it away afterwards, this is wasted, and `CARGO_INCREMENTAL=0` switches it off. In that table it is off on both sides. The last column compares rustc-brr
  with itself. ripgrep was not measured. A new build server with fewer cores will gain less, and Cargo knew from earlier builds how long each crate takes.
* **Small projects:** not everything that we added since the last published version helps them. In ripgrep, edits take 5% to 9% longer than with a build of rustc-brr from a few hours
  before, that we have not published and that had macros ahead and only new results already, but no parallel parsing. That is 9 to 24 ms, in medians of 40 builds
  ([data](../candidates/suite/results/small-edits.jsonl), where it is "+prev"). It was faster in 34 of 40 rounds after a new function, in 30 after an edit in the program itself, and in 23
  after an edit inside a line, which could be chance. We do not know the reason yet: switching off parallel parsing did not help. Compared with the version that was published before,
  edits in ripgrep take between 8% less and 1% more time, in medians of 6.
* While you develop, leave the state on: without it, our first build after an edit took 1.6 to 1.8 times as long in an older series ([data](../candidates/suite/results/noinc.jsonl)).

## What we see in them

* **For full builds, rustc-brr has the best value in all four projects**, 1.54x to 2.9x. The settings and Cranelift alone, without
  any of our work, already give 1.25x to 1.71x. On top of that, rustc-brr, which includes Headstart, is 1.4x as fast in ripgrep, 1.7x in rust-analyzer, 1.3x in ruff and 1.2x in uv. The series does not
  show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time, not because there is less work.** All this was measured with 20 cores.
  Compared with the official compiler, rustc-brr needs 0.7 to 1.2 times the processor time, and with LLVM 1.1 to 1.4 times, about the same as
  "tuned". Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the
  three larger projects hardly get shorter from that. The exception is ruff, where most of the gain with Cranelift is less work. With fewer cores,
  expect less from our work and more from Cranelift.
* With LLVM, our full build of ruff is no faster than the tuned compiler. Both need the same processor time. We do not know why yet.
* **After an edit, there is less work to do.** For an edit inside a line, rustc-brr needs 30% to 75% of the processor time of the official compiler. It is 2.3x as fast as "tuned" in ripgrep, 3.8x in rust-analyzer, 2.4x in ruff and 4.4x in uv.
* **The 8 threads cost "tuned" time after an edit.** After an edit inside a line, "tuned" takes 5% to 13% less time for a check with one thread than with 8, and 5% to 12% less for a build. With one thread, its checks are 0.98x to 1.08x as fast as with the default settings. We compare with 8 threads everywhere, so for such an edit "tuned" could be a little better than our tables show: rustc-brr would then be 1.5x to 3.8x as fast as "tuned", not 1.6x to 4.3x. rustc-brr itself keeps its 8 threads: fewer save at most 5% of a check, and builds after the edit take up to 26% longer.
  ([data](../candidates/suite/results/threads-edits.jsonl), medians of 6)
* **Lines that move cost us more than others.** Compared with an edit inside a line, an edit that adds a line takes longer with rustc-brr: 88% in ripgrep, 31% in rust-analyzer, 15% in ruff and 57% in uv. With "tuned" it is at most 16%. Crates that use
  generic or inline functions from the edited file are compiled again, because their debug information contains the lines. That is still 1.4x to 3.0x as fast as "tuned".
* **In an edit of the program itself, no other crate has to be compiled**, so there is nothing to leave out. rustc-brr is still 1.08x as fast as "tuned" in ripgrep, 1.6x in rust-analyzer, 1.5x in ruff and 1.13x in uv. The edited
  crate has only 14 lines there, so the build is almost only the linker, and mold is much faster than the default one. rustc-brr also writes down what the program has used, for the next build.
* After an edit, Cranelift makes little difference with our work: in rust-analyzer and uv, rustc-brr with LLVM and with Cranelift differ by at most 6%. In ripgrep, LLVM takes up to 11% longer, and in ruff 3% to 37%.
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
