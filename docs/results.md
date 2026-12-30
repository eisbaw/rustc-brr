# All numbers, and what they mean

The [README](../README.md) has the short version. This page has every compared setup, how certain the values are, and what we read out of them.

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold, and so are all
within 10% of it. In each table, all setups come from one series, in which they took turns, so no value compares builds of different days.

For builds, each value compares medians of 6, and each setup took each place in the order equally often. Differences below about 10% mean little.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory. None of the 864 builds had to be left out for that.
Little memory is left for files on their way to the disk, and the disk is slow at times. In 6 of 36 full builds of rust-analyzer, 7 of 36 full builds of ruff and 9 of 36 full builds of uv,
something waited for it for more than 3% of the time, and after edits in none. The slowest full build of the official compiler took at most 11%
longer than its fastest, but with rustc-brr it was 29% in ruff. So the values for full builds of ruff are among the least certain
ones: single builds of rustc-brr were 1.92x to 2.5x as fast there. After an edit, the slowest build with rustc-brr took up to 23% longer than the fastest in
ripgrep, whose builds take a fraction of a second, and up to 29% in the others.

**We measured the full builds of uv three times**, with all six setups each time. The first series gave 2.31x ([data](../candidates/suite/results/ruff-uv-before.jsonl)). Then the front end for C changed (see below), and we
measured all of ruff and uv again. In this second series, builds with rustc-brr took between 18 and 32 s, only 1.60x as fast as the official compiler in the median, and something waited for the disk for 4% to 36% of
their time ([data](../candidates/suite/results/uv-slow-disk.jsonl)). We do not know why the disk was slow. Chance has a part in it: with LLVM, rustc-brr still reached 2.0x in the same series. When the version published on
2026-12-29 and this one took turns, both needed the same processor time, and only the older one had to wait for long, in four of its eight builds ([data](../candidates/suite/results/uv-control.jsonl)). So the new version is
not the reason. The tables have the third series as a whole, in which such waits took at most 4% of the time with rustc-brr. The builds of uv without state were measured three times in the same way, and the earlier series are in the same files.
If your disk is slow, expect less than the tables show.

The change in the front end for C was the number of forced inlinings that a C file needs before it is compiled with `-Og` instead of `-O0`. With the first value, a build script of uv compressed a file with
the C library zstd so slowly that builds after changing to another branch were only 2.25x as fast as with the official compiler (same data as the first series). No published version has had that value. ripgrep and rust-analyzer were measured
before the change. They compile no C code.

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
| ripgrep | 1.15x | 1.57x | 1.68x | 2.7x | **3.1x** |
| rust-analyzer | 0.99x | 1.72x | 1.68x | 3.5x | **3.9x** |
| ruff | 1.03x | 1.16x | 1.46x | 1.30x | **2.3x** |
| uv | 1.04x | 1.25x | 1.28x | 2.0x | **2.3x** |

### First edit after a full build

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.32x | 2.0x | 2.2x | **3.1x** | **3.3x** |
| rust-analyzer | 1.14x | 1.93x | 1.89x | **6.8x** | **7.1x** |
| ruff | 0.99x | 1.48x | 1.51x | 2.7x | **4.2x** |
| uv | 1.15x | 2.5x | 2.4x | **7.8x** | **8.2x** |

### Edit that adds a line in a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.34x | 2.0x | 2.2x | **3.0x** | **3.3x** |
| rust-analyzer | 1.14x | 1.88x | 1.86x | **6.9x** | **7.2x** |
| ruff | 0.90x | 1.37x | 1.35x | 2.5x | **3.8x** |
| uv | 1.14x | 2.6x | 2.5x | **9.9x** | **10.4x** |

### Edit inside a line of a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.34x | 2.2x | 2.2x | **5.0x** | **5.3x** |
| rust-analyzer | 1.14x | 1.90x | 1.91x | **8.2x** | **8.8x** |
| ruff | 0.89x | 1.40x | 1.35x | **3.9x** | **4.0x** |
| uv | 1.12x | 2.7x | 2.5x | **17.6x** | **17.5x** |

### New function at the end of a library file

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.34x | 2.2x | 2.2x | 5.7x | **6.6x** |
| rust-analyzer | 1.18x | 2.0x | 1.91x | **8.0x** | **8.5x** |
| ruff | 1.02x | 1.35x | 1.56x | 2.3x | **3.5x** |
| uv | 1.18x | 2.5x | 2.5x | **17.8x** | **18.1x** |

### Edit in the program itself

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.39x | 2.5x | 2.5x | **2.8x** | **3.0x** |
| rust-analyzer | 1.25x | 3.9x | 3.9x | **7.3x** | **7.2x** |
| ruff | 0.84x | 3.2x | 3.3x | 5.7x | **6.6x** |
| uv | 1.29x | 10.4x | 10.9x | **18.0x** | **18.6x** |

### `cargo check` from nothing

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.41x | **2.0x** |
| rust-analyzer | 1.59x | **2.8x** |
| ruff | 1.26x | **1.64x** |
| uv | 0.99x | **1.52x** |

### `cargo check` after an edit inside a line

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 0.96x | **1.87x** |
| rust-analyzer | 0.93x | **4.4x** |
| ruff | 0.93x | **2.6x** |
| uv | 0.91x | **5.2x** |

### Building all tests after an edit

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 2.0x | **4.0x** |
| ruff | 1.51x | **2.3x** |

### Full build without state for later edits

| Project | rustc-brr | Time that it saves without the state |
| --- | ---: | ---: |
| rust-analyzer | 4.0x | 13% |
| ruff | 2.4x | 11% |
| uv | 2.1x | 8% |

The edits:

* **First edit after a full build:** the function gets a line with a new text. The compiler saves some state only then, so it takes longer than the same edit later: 27% longer in uv, 0% to 4% in ruff and rust-analyzer, and not longer in ripgrep.
* **Edit that adds a line:** the same later. All lines below it move, by another number each time.
* **Edit inside a line:** the text in that line gets other characters, and nothing moves.
* **New function at the end of a library file:** it is public, and the function above calls it. No line moves, so this is a best case for us, too. In the middle of a file, expect less.
* **Edit in the program itself:** as inside a line, but in the topmost crate.

## What Cranelift gives, and what the rest

How much less time a build with rustc-brr takes with Cranelift than with LLVM:

| | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| Full build from nothing | 13% | 10% | 44% | 15% |
| First edit after a full build | 7% | 4% | 36% | 4% |
| Edit that adds a line in a library | 7% | 4% | 33% | 5% |
| Edit inside a line of a library | 5% | 7% | 2% | 0% |
| New function at the end of a library file | 13% | 6% | 35% | 2% |
| Edit in the program itself | 8% | -1% | 13% | 3% |

And how many times as fast rustc-brr is as "Tuned + Cranelift", so with Cranelift, mold and 8 frontend threads on both sides. This is what our patches, Headstart and huge memory pages give together:

| | ripgrep | rust-analyzer | ruff | uv |
| --- | ---: | ---: | ---: | ---: |
| Full build from nothing | 1.84x | 2.3x | 1.57x | 1.83x |
| First edit after a full build | 1.51x | 3.8x | 2.8x | 3.4x |
| Edit that adds a line in a library | 1.50x | 3.9x | 2.8x | 4.1x |
| Edit inside a line of a library | 2.4x | 4.6x | 2.9x | 7.0x |
| New function at the end of a library file | 3.0x | 4.4x | 2.3x | 7.4x |
| Edit in the program itself | 1.22x | 1.86x | 2.0x | 1.70x |

The same builds as in the tables above, so differences below about 10% mean little here, too.

## Checks, tests, branches, and builds without state

These have series of their own, in which their setups took turns: 6 builds for each value, and 8 for the tests.

* **`cargo check`** generates no code. It is measured from nothing, and after an edit inside a line of a library. After the edit, "tuned" is 5% to 10% slower than the default settings in all four projects. The 8 threads are the reason (see below). The slowest check took at most 29% longer than the fastest of the same setup.
* **Building all tests** (`cargo test --no-run --workspace`) after the same edit makes every test program that contains the library.
  **These values are uncertain.** With rustc-brr there is little to compile first, so many linkers run at once and need much memory. In ruff, something waited for memory for 4% to 15% of the time of its
builds, and in two of the eight it waited for the disk for 35% and 58%. With "tuned", it was 56% and 20% in two of eight. rustc-brr was faster than "tuned" in all 8 rounds in ripgrep, 2.05x in the median, and in 7 of 8 in ruff, 1.55x.
For test programs, rustc-brr tells mold not to ask for huge memory pages. "Tuned" with the same setting takes 6% less time in ruff, but only in 6 of 8 rounds, so that is not certain, and there is no difference in ripgrep.
uv was measured until 2026-12-29 and is left out now. With the official compiler, 19 linkers ran at once there and needed about 26 GB together, more than this machine has free. Those values ([data](../candidates/suite/results/uv-tests.jsonl)) said more about
the machine than about the compilers: the official compiler took 44.5 s in the median, and for about half of that something waited for the disk. "Tuned" took 7.6 s and rustc-brr 2.7 s, both mostly without such waits,
so rustc-brr was 2.9x as fast as "tuned", and faster in all 8 rounds. rust-analyzer was not measured.
* **After changing to another branch and back**, files that differ between the two have a new time and their old content. We imitate that by giving a new time to every source file, so a real change has less to compile. Cargo
  then compiles all crates of the project again. rustc-brr compares the content, and only compiles
  crates again whose build script ran again: in uv four of 88. One of these scripts compresses a file, which took 13 of the 21 s of such a build on another machine. rustc-brr is
  3.4x to 11.8x as fast as the official compiler, and 1.49x to 6.3x as fast as "tuned" ([data](../candidates/suite/results/brr-branch.jsonl), 6 builds for each value). This is the best case, without a build on the other branch.
* **Without state:** in dev builds, rustc saves state for your own crates, so that the next build after an edit has less to do. If a build server starts with
  an empty build folder and throws it away afterwards, this is wasted, and `CARGO_INCREMENTAL=0` switches it off. In that table it is off on both sides. The last column compares rustc-brr
  with itself. ripgrep was not measured. A new build server with fewer cores will gain less, and Cargo knew from earlier builds how long each crate takes.
* While you develop, leave the state on: without it, our first build after an edit took 1.6 to 1.8 times as long in an older series ([data](../candidates/suite/results/noinc.jsonl)).

## Speed of the programs

How long the programs take that were built with `cargo build` and `brr build`, for the same work. The first number is the time with the official compiler, and the others
say how many times as long it took: above 1x is slower. This is elapsed time. ruff works with several threads, and its processor time grew even more, to about 5 times. All setups took turns, medians of 8 rounds, and in brackets the lowest and the highest round. Short tasks vary a lot. Only those of more than 30 ms are listed. The shorter ones took 4.1 to 4.6 times as long in ruff, and 0.8 to 1.2 times in ripgrep and uv
([data](../candidates/suite/results/programs.jsonl), made by [speed.py](../candidates/suite/speed.py)).

| Project | Task | Official | rustc-brr | rustc-brr with LLVM |
| --- | --- | ---: | ---: | ---: |
| ripgrep | count | 0.82 s | 1.30x (1.24 to 1.33) | 0.71x (0.66 to 1.68) |
| ripgrep | ignore case | 1.89 s | 1.37x (1.35 to 1.40) | 0.75x (0.74 to 0.76) |
| ripgrep | multiline | 0.22 s | 1.20x (1.11 to 1.32) | 0.74x (0.71 to 0.82) |
| ripgrep | regex | 0.20 s | 1.08x (1.01 to 1.10) | 0.75x (0.69 to 0.83) |
| rust-analyzer | highlight | 0.35 s | 1.48x (1.39 to 1.56) | 1.02x (0.96 to 1.09) |
| rust-analyzer | parse | 0.06 s | 1.42x (1.18 to 1.76) | 1.01x (0.72 to 1.31) |
| rust-analyzer | symbols | 0.06 s | 1.35x (1.13 to 2.21) | 0.99x (0.65 to 1.46) |
| ruff | check | 0.06 s | 2.96x (2.69 to 4.20) | 0.85x (0.71 to 1.07) |
| ruff | format | 0.04 s | 3.91x (3.26 to 5.95) | 1.02x (0.61 to 1.24) |
| uv | resolve | 0.06 s | 0.90x (0.64 to 1.58) | 0.93x (0.57 to 1.28) |
| uv | versions | 0.04 s | 0.92x (0.67 to 1.40) | 0.89x (0.68 to 1.50) |

One more task of rust-analyzer, `diagnostics`, is in the data but not in the table: rust-analyzer ends it with a panic with all three compilers, at a different point each time, so it is not the same work.
It took 1.5 times as long with rustc-brr as with the official compiler, and 1.0 times with LLVM.
The longest task, `analysis`, was left out of this series. In an earlier one, it took 182 s with Cranelift and 120 s with LLVM, 1.5 times as long, both with our compiler ([data](../candidates/cranelift/results/speed.jsonl)).

In the four tasks of ripgrep in the table, the programs are even faster with rustc-brr and LLVM than with the official compiler, in all rounds but one. We do not know why. It may come from the newer commit of rustc that we start from; we have not timed programs that it builds without our patches.
With our compiler in both cases, programs from Cranelift take 1.4 to 1.8 times as long in ripgrep and rust-analyzer, 3.4 to 4.6 in ruff and 1.0 to 1.1 in uv, compared with those from LLVM.

## What we see in them

* **For full builds, rustc-brr has the best value in all four projects**, 2.3x to 3.9x. The settings and Cranelift alone, without
  any of our work, already give 1.28x to 1.68x. On top of that, rustc-brr, which includes Headstart, is 1.8x as fast in ripgrep, 2.3x in rust-analyzer, 1.6x in ruff and 1.8x in uv. The series does not
  show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time.** The exception is ruff, where rustc-brr with Cranelift does about half of the work. All this was
  measured with 20 cores. Compared with the official compiler, rustc-brr needs 0.5 to 1.0 times the processor time, and with LLVM 1.0 to 1.2 times, which is 11% to 21% less than
  "tuned" needs. Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the three larger projects hardly get shorter from that.
  With fewer cores, expect less from our work and more from Cranelift.
* With LLVM, our full build of ruff is only 1.12x as fast as "tuned". About half of the processor time there goes into LLVM, as the comparison with Cranelift shows.
* **After an edit, there is less work to do.** For an edit inside a line, rustc-brr needs 26% to 73% of the processor time of the official compiler. It is 2.4x as fast as "tuned" in ripgrep, 4.6x in rust-analyzer, 2.8x in ruff and 6.6x in uv.
* **The 8 threads cost "tuned" time after an edit.** After an edit inside a line, "tuned" takes 5% to 13% less time for a check with one thread than with 8, and 5% to 12% less for a build. With one thread, its checks are 0.98x to 1.08x as fast as with the default settings. We compare with 8 threads everywhere, so for such an edit "tuned" could be a little better than our tables show: rustc-brr would then be about 2.3x to 5.8x as fast as "tuned", not 2.4x to 6.6x. That is an estimate, because the series with one thread had an older rustc-brr. rustc-brr itself keeps its 8 threads. In that series, fewer saved at most 5% of a check, and builds after the edit took up to 26% longer.
  ([data](../candidates/suite/results/threads-edits.jsonl), medians of 6)
* **Lines that move cost us more than others.** Compared with an edit inside a line, an edit that adds a line takes longer with rustc-brr: 76% in ripgrep, 26% in rust-analyzer, 8% in ruff and 70% in uv. With "tuned" it is at most 16%. Crates that use
  generic or inline functions from the edited file are compiled again, because their debug information contains the lines. That is still 1.6x to 4.0x as fast as "tuned".
* **In an edit of the program itself, no other crate has to be compiled**, so there is nothing to leave out. rustc-brr is still 1.19x as fast as "tuned" in ripgrep, 1.9x in rust-analyzer, 2.1x in ruff and 1.8x in uv. The edited
  crate has only 14 lines there, so the build is almost only the linker, and mold is much faster than the default one. rustc-brr also writes down what the program has used, for the next build.
* After an edit, Cranelift makes little difference with our work: in rust-analyzer and uv, rustc-brr with LLVM and with Cranelift differ by at most 7%. In ripgrep, LLVM takes up to 15% longer, and in ruff 2% to 55%.
* **After an edit, our wrapper asks for huge memory pages**, for each crate that was compiled in the same build folder before. For an edit inside a function, that gives
  14% less in rust-analyzer, 13% in ruff, 5% in uv and nothing certain in ripgrep ([data](../candidates/suite/results/huge-body.jsonl), medians of 12). With an older version, it saved 3% to 15% if all crates of the project are compiled again
  ([data](../candidates/suite/results/again.jsonl)). It needed more memory: after an edit inside a function 8% to 11%, about 80 to 125 MB, and
  up to 150 MB if all are compiled again ([data](../candidates/suite/results/memory-again.jsonl), medians of 3 rounds, without ripgrep). The
  official compiler has the same allocator, so an environment variable (`MALLOC_CONF`) would give it huge pages as well. "Tuned" does not
  have that, so a part of our lead after an edit is this setting.
* **When few blocks of 2 MB are free, huge pages can make edits slower**, because the kernel looks in vain for more. That happens on a machine that has run for long. In ruff, an edit then took 17% longer with them
  than without. In rust-analyzer and uv, they still saved 15% and 6%. Our versions until 2026-12-27 had no limit. rustc now stops asking when fewer than 64 blocks are free. In that state of the machine, an edit in ruff took
  26% less time with the limit than without it, and nothing certain changed in rust-analyzer and uv ([data](../candidates/suite/results/huge-until.jsonl), medians of 12, with the limit in a library of its own and not yet in rustc).
* **In full builds, compilers hand huge pages on to one another** ([how](../candidates/rustc-brr/README.md#memory-for-the-next-compiler)). That gives 13% less in ripgrep, 9% in rust-analyzer, 9% in uv and nothing certain in ruff
  ([data](../candidates/suite/results/build-release.jsonl), medians of 12). After an edit there is no pool, because few compilers run then: with one, `cargo check` took 9% longer in ruff, 5% in rust-analyzer and 4% in uv ([data](../candidates/suite/results/build-after.jsonl), medians of 10).
* What did not help in full builds is to ask the kernel for new huge pages in each compiler. Without the limit, ruff took 1.9 times as long ([data](../candidates/suite/results/huge-until-clean.jsonl), medians of 8). With it, nothing certain changed: full builds took
  3.8% more in rust-analyzer, 1.8% more in uv, 0.1% less in ruff and 3.7% less in ripgrep ([data](../candidates/suite/results/huge-clean.jsonl), medians of 8, and 16 in uv). An earlier series, with the limit in a library of its own, had looked better:
  6% less in rust-analyzer and 7% in ripgrep, in all 8 rounds, 3% less in ruff, and 1% more in uv ([data](../candidates/suite/results/huge-until-clean.jsonl)). That did not come back, and we do not know why.
  A first series had full builds 3% to 4% slower with the new wrapper in three projects, and 5% faster in uv, although it does almost
  nothing there. By our limit of 3%, that refuted the idea (H-135c471e), so we repeated it with a control and a balanced order. There, the
  medians differ by at most 0.7%, and those of two identical copies of the old wrapper by up to 2.4%
  ([data](../candidates/suite/results/full.jsonl)). So we found no slowdown, but one of a few percent is not excluded.

Measured on a small workstation with 20 Arm cores (a GX10). Before each build, the files of all other setups are taken out of memory, and its own
are read in, as on a machine with a single setup. The raw data, in seconds, are in [brr.jsonl](../candidates/suite/results/brr.jsonl) for builds,
[brr-check.jsonl](../candidates/suite/results/brr-check.jsonl), [brr-tests.jsonl](../candidates/suite/results/brr-tests.jsonl) and
[brr-state.jsonl](../candidates/suite/results/brr-state.jsonl).
[speedups.py](../candidates/suite/speedups.py) makes the tables from them.
