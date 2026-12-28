# All numbers, and what they mean

The [README](../README.md) has the short version. This page has every compared setup, how certain the values are, and what we read out of them.

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold, and so are all
within 10% of it. In each table, all setups come from one series, in which they took turns, so no value compares builds of different days.

For builds, each value compares medians of 6, and each setup took each place in the order equally often. Differences below about 10% mean little.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory. None of the 864 builds had to be left out for that.
Little memory is left for files on their way to the disk, and the disk is slow at times. In 6 of 36 full builds of rust-analyzer, 4 of 36 full builds of ruff and 11 of 36 full builds of uv,
something waited for it for more than 3% of the time, and after edits in none. The slowest full build of the official compiler took at most 6%
longer than its fastest, but with rustc-brr it was 19% in uv. So the values for full builds of uv are the least certain
ones: single builds of rustc-brr were 1.41x to 1.69x as fast there. After an edit, the slowest build with rustc-brr took up to 21% longer than the fastest in
ripgrep, whose builds take a fraction of a second, and up to 17% in the others.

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
| ripgrep | 1.16x | 1.60x | 1.68x | 2.3x | **2.6x** |
| rust-analyzer | 0.97x | 1.74x | 1.68x | **2.9x** | **3.2x** |
| ruff | 1.03x | 1.13x | 1.43x | 1.14x | **1.94x** |
| uv | 1.03x | 1.24x | 1.27x | **1.49x** | **1.55x** |

### First edit after a full build

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.35x | 2.1x | 2.2x | **3.2x** | **3.2x** |
| rust-analyzer | 1.15x | 1.92x | 1.91x | **6.3x** | **6.3x** |
| ruff | 0.98x | 1.46x | 1.50x | 2.6x | **3.7x** |
| uv | 1.16x | 2.5x | 2.4x | **7.6x** | **7.3x** |

### Edit that adds a line in a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.33x | 2.1x | 2.1x | **3.1x** | **3.3x** |
| rust-analyzer | 1.15x | 1.94x | 1.89x | **6.3x** | **6.4x** |
| ruff | 0.92x | 1.38x | 1.39x | 2.4x | **3.4x** |
| uv | 1.14x | 2.5x | 2.5x | **8.7x** | **8.5x** |

### Edit inside a line of a library

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.39x | 2.3x | 2.3x | **5.5x** | **5.7x** |
| rust-analyzer | 1.12x | 1.90x | 1.87x | **7.2x** | **7.6x** |
| ruff | 0.88x | 1.40x | 1.35x | **3.6x** | **3.8x** |
| uv | 1.11x | 2.6x | 2.5x | **15.6x** | **15.5x** |

### New function at the end of a library file

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.31x | 2.2x | 2.2x | **5.4x** | **5.6x** |
| rust-analyzer | 1.15x | 1.92x | 1.87x | **7.0x** | **7.3x** |
| ruff | 1.00x | 1.34x | 1.57x | 2.5x | **3.2x** |
| uv | 1.12x | 2.4x | 2.4x | **15.6x** | **15.4x** |

### Edit in the program itself

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | rustc-brr with LLVM | rustc-brr |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.34x | 2.6x | 2.4x | 2.8x | **3.2x** |
| rust-analyzer | 1.23x | 3.8x | 3.7x | **6.6x** | **6.5x** |
| ruff | 0.80x | 3.1x | 3.3x | **5.4x** | **5.8x** |
| uv | 1.23x | 9.8x | 10.4x | **15.9x** | **16.1x** |

### `cargo check` from nothing

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.43x | **1.85x** |
| rust-analyzer | 1.62x | **2.4x** |
| ruff | 1.22x | **1.41x** |
| uv | 0.99x | **1.11x** |

### `cargo check` after an edit inside a line

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 0.88x | **2.1x** |
| rust-analyzer | 0.94x | **3.8x** |
| ruff | 0.90x | **2.6x** |
| uv | 0.92x | **4.9x** |

### Building all tests after an edit

| Project | Tuned | rustc-brr |
| --- | ---: | ---: |
| ripgrep | 1.88x | **3.8x** |
| ruff | 1.50x | **1.74x** |
| uv | 6.9x | **34.3x** |

### Full build without state for later edits

| Project | rustc-brr | Time that it saves without the state |
| --- | ---: | ---: |
| rust-analyzer | 2.9x | 10% |
| ruff | 2.1x | 10% |
| uv | 1.53x | 7% |

The edits:

* **First edit after a full build:** the function gets a line with a new text. The compiler saves some state only then, so it takes longer than the same edit later: 23% longer in uv and up to 5% in the others.
* **Edit that adds a line:** the same later. All lines below it move, by another number each time.
* **Edit inside a line:** the text in that line gets other characters, and nothing moves.
* **New function at the end of a library file:** it is public, and the function above calls it. No line moves, so this is a best case for us, too. In the middle of a file, expect less.
* **Edit in the program itself:** as inside a line, but in the topmost crate.

## Checks, tests, branches, and builds without state

These have series of their own, in which their setups took turns: 6 builds for each value, and 8 for the tests.

* **`cargo check`** generates no code. It is measured from nothing, and after an edit inside a line of a library. After the edit, "tuned" is 7% to 14% slower than the default settings in all four projects. The 8 threads are the reason (see below). The slowest check took at most 25% longer than the fastest of the same setup.
* **Building all tests** (`cargo test --no-run --workspace`) after the same edit makes every test program that contains the library.
  **These values are uncertain.** With rustc-brr there is little to compile first, so many linkers run at once and need more memory than this machine has free. In ruff, something waited for memory for 23% to 39% of the time of its
builds. They were still faster than those of "tuned", but by only 14%, in 7 of 8 rounds. In ripgrep and uv, rustc-brr was faster than "tuned" in all 8. The official compiler took 42 to 88 s
in uv, and for 48% to 65% of that something waited for the disk, so the values above 5x there say more about this machine than about the compilers.
For test programs, rustc-brr tells mold not to ask for huge memory pages. "Tuned" with the same setting takes 10% less time in uv (6 of 8 rounds) and at most 3% less in the others.
rustc-brr is still 4.4x as fast as that in uv. rust-analyzer was not measured.
* **After changing to another branch and back**, files that differ between the two have a new time and their old content. We imitate that by giving a new time to every source file, so a real change has less to compile. Cargo
  then compiles all crates of the project again. rustc-brr compares the content, and only compiles
  crates again whose build script ran again: in uv four of 88. One of these scripts compresses a file, which took 13 of the 21 s of such a build on another machine. rustc-brr is
  2.2x to 11.7x as fast as the official compiler, and 1.33x to 6.1x as fast as "tuned" ([data](../candidates/suite/results/brr-branch.jsonl), 6 builds for each value). This is the best case, without a build on the other branch.
* **Without state:** in dev builds, rustc saves state for your own crates, so that the next build after an edit has less to do. If a build server starts with
  an empty build folder and throws it away afterwards, this is wasted, and `CARGO_INCREMENTAL=0` switches it off. In that table it is off on both sides. The last column compares rustc-brr
  with itself. ripgrep was not measured. A new build server with fewer cores will gain less, and Cargo knew from earlier builds how long each crate takes.
* While you develop, leave the state on: without it, our first build after an edit took 1.6 to 1.8 times as long in an older series ([data](../candidates/suite/results/noinc.jsonl)).

## Compared with the version published before

Both versions of rustc-brr in turns, in the same series. "Not certain" means less than 2%, or not in at least 80% of the rounds.

| Less time | ripgrep | rust-analyzer | ruff | uv |
| --- | --- | --- | --- | --- |
| Full build | 8% | 9% | not certain | 3% |
| First edit after it | 20% | 7% | 9% | 6% |
| Edit inside a function | 20% | 8% | 11% | 28% |
| Edit that adds a line | 13% | 8% | 12% | 17% |
| New public function | 13% | 5% | 6% | 25% |
| Edit in the program itself | 16% | 12% | 29% | 36% |
| `cargo check` from nothing | not certain | not certain | not certain | not certain |
| `cargo check` after an edit | 56% | 19% | 14% | 46% |

Nothing in this table got slower by 2% or more. Medians of 8 builds for each value, and of 12 for edits inside a function and in the program itself
([data](../candidates/suite/results/next-published.jsonl), [functions](../candidates/suite/results/links-body.jsonl), [program](../candidates/suite/results/links-top.jsonl), where the new version is "+next").
Edits inside a function were measured shortly before the wrapper got its [lock](../candidates/rustc-brr/README.md), and so were edits in the program itself, except in uv.

The version published before also had three faults:

* If Cargo alone was killed (`kill -9`) and a build without state followed, a program could keep old code of a library until its own source changed.
* With Cranelift and mold, casts of floating-point numbers to `i128` and `u128` gave wrong results if the number did not fit:
  [43 of the 39,264 results](../candidates/rustc-brr/tests/numbers.py) of our test on 64-bit Arm, and 165 on x86-64. rustc's own Cranelift backend has this fault too, in the version that our patch starts from.
* On a machine that has run for long, edits could be slower than without huge pages.

### With the last fix

All other numbers on this page were measured with the version just before the casts were fixed. A control series compares that version with the one that is here now, with 10 builds
for each value ([data](../candidates/suite/results/cast-fix.jsonl), where the version before the fix is "+next"). Full builds and builds after an edit inside a function took 3% less to 2% more time, which is noise. `cargo check` after an edit took 1% to 2% longer in three projects, and 9% longer in uv, where it was slower in 7 of 10 rounds. 

## What we see in them

* **For full builds, rustc-brr has the best value in all four projects**, 1.55x to 3.2x. The settings and Cranelift alone, without
  any of our work, already give 1.27x to 1.68x. On top of that, rustc-brr, which includes Headstart, is 1.6x as fast in ripgrep, 1.9x in rust-analyzer, 1.4x in ruff and 1.2x in uv. The series does not
  show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time, not because there is less work.** All this was measured with 20 cores.
  Compared with the official compiler, rustc-brr needs 0.7 to 1.2 times the processor time, and with LLVM 1.1 to 1.4 times, about the same as
  "tuned". Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the
  three larger projects hardly get shorter from that. The exception is ruff, where most of the gain with Cranelift is less work. With fewer cores,
  expect less from our work and more from Cranelift.
* With LLVM, our full build of ruff is no faster than the tuned compiler. Both need the same processor time. We do not know why yet.
* **After an edit, there is less work to do.** For an edit inside a line, rustc-brr needs 31% to 84% of the processor time of the official compiler. It is 2.5x as fast as "tuned" in ripgrep, 4.0x in rust-analyzer, 2.7x in ruff and 5.9x in uv.
* **The 8 threads cost "tuned" time after an edit.** After an edit inside a line, "tuned" takes 5% to 13% less time for a check with one thread than with 8, and 5% to 12% less for a build. With one thread, its checks are 0.98x to 1.08x as fast as with the default settings. We compare with 8 threads everywhere, so for such an edit "tuned" could be a little better than our tables show: rustc-brr would then be about 2.3x to 5.2x as fast as "tuned", not 2.5x to 5.9x. That is an estimate, because the series with one thread had an older rustc-brr. rustc-brr itself keeps its 8 threads. In that series, fewer saved at most 5% of a check, and builds after the edit took up to 26% longer.
  ([data](../candidates/suite/results/threads-edits.jsonl), medians of 6)
* **Lines that move cost us more than others.** Compared with an edit inside a line, an edit that adds a line takes longer with rustc-brr: 82% in ripgrep, 26% in rust-analyzer, 16% in ruff and 80% in uv. With "tuned" it is at most 17%. Crates that use
  generic or inline functions from the edited file are compiled again, because their debug information contains the lines. That is still 1.6x to 3.3x as fast as "tuned".
* **In an edit of the program itself, no other crate has to be compiled**, so there is nothing to leave out. rustc-brr is still 1.2x as fast as "tuned" in ripgrep, 1.7x in rust-analyzer, 1.9x in ruff and 1.6x in uv. The edited
  crate has only 14 lines there, so the build is almost only the linker, and mold is much faster than the default one. rustc-brr also writes down what the program has used, for the next build.
* After an edit, Cranelift makes little difference with our work: in rust-analyzer and uv, rustc-brr with LLVM and with Cranelift differ by at most 5%. In ripgrep, LLVM takes up to 14% longer, and in ruff 5% to 44%.
* **After an edit, our wrapper asks for huge memory pages**, for each crate that was compiled in the same build folder before. For an edit inside a function, that gives
  14% less in rust-analyzer, 13% in ruff, 5% in uv and nothing certain in ripgrep ([data](../candidates/suite/results/huge-body.jsonl), medians of 12). With an older version, it saved 3% to 15% if all crates of the project are compiled again
  ([data](../candidates/suite/results/again.jsonl)). It needed more memory: after an edit inside a function 8% to 11%, about 80 to 125 MB, and
  up to 150 MB if all are compiled again ([data](../candidates/suite/results/memory-again.jsonl), medians of 3 rounds, without ripgrep). The
  official compiler has the same allocator, so an environment variable (`MALLOC_CONF`) would give it huge pages as well. "Tuned" does not
  have that, so a part of our lead after an edit is this setting.
* **When few blocks of 2 MB are free, huge pages can make edits slower**, because the kernel looks in vain for more. That happens on a machine that has run for long. In ruff, an edit then took 17% longer with them
  than without. In rust-analyzer and uv, they still saved 15% and 6%. The version that we published before had no limit. rustc now stops asking when fewer than 64 blocks are free. In that state of the machine, an edit in ruff took
  26% less time with the limit than without it, and nothing certain changed in rust-analyzer and uv ([data](../candidates/suite/results/huge-until.jsonl), medians of 12, with the limit in a library of its own and not yet in rustc).
* In full builds, the wrapper does not ask for them. Without the limit, ruff took 1.9 times as long ([data](../candidates/suite/results/huge-until-clean.jsonl), medians of 8). With it, nothing certain changed: full builds took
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
