# All numbers, and what they mean

The [README](../README.md) has the short version. This page has every compared setup, how certain the values are, and what we read out of them.

How many times as fast as the official compiler? 2x is half the time, and below 1x is slower. The best value of each row is bold, and so are all
within 10% of it.

**These series are from before all parts were in one place, [candidates/rustc-brr](../candidates/rustc-brr/README.md).** "Ours + Cranelift" is what `brr build` runs now, and "Ours" is
`BRR_BACKEND=llvm brr build`, with two differences: today, the output of macros is only kept if you ask for it (`BRR_MACROS`), and a program that is not affected by an edit is only linked again.
Without the output of macros, edits in ruff are slower: 2.4x for the first one, 2.2x inside a function, and 2.3x for the interface, instead of the 2.6x, 2.6x and 2.7x below
([data](../candidates/suite/results/macros-ruff.jsonl), medians of 4 rounds, compared with the official compiler in the series below). Linking only saves 45% after an edit in a library of
ripgrep and 21% to 26% in uv, and costs 8% to 9% in both for edits in the program itself ([data](../candidates/suite/results/link.jsonl), medians of 3 rounds).

**Which of our setups to use:** for full builds, "ours + Cranelift". After an edit, both take about the same time, except in ruff, where
Cranelift is faster when the interface changes, and in the first edit after a full build. So if you run tests or the program after each
edit, use "ours" with LLVM: dev builds of ripgrep and rust-analyzer made with Cranelift took 1.4 to 1.9 times as long for the same work
(medians of 3 rounds).

The values in the first three tables are medians and come from two series. "Tuned" and both of ours have 4 rounds from the newest one, in which
the official compiler was measured again. "Official + Cranelift" and "Tuned + Cranelift" have 3 rounds from an older one, and 7 for full builds of
ruff and uv, because the first three varied a lot there. Each value compares with the official compiler in the same series. "Tuned" is in both, and
differs by up to 4% between them. Between other series, we have seen 9%, so differences below about 10% mean nothing if one of the two values has
Cranelift without our work. One build of the official compiler in uv is left out because a file search ran beside it.

Another program holds most of the memory of this machine and uses its GPU. Builds only count if the GPU was idle, because it shares the memory.
Little memory is left for files on their way to the disk, and the disk is slow at times. In 27 of the 64 full builds of the newest series, and in
14 of 16 of those of uv, something waited for it for more than 3% of the time. The slowest full build of the official compiler took at most 4%
longer than its fastest, but with ours in uv it was 25%, and with ours + Cranelift 11%. So the values for full builds of uv are the least certain
ones: single builds of ours were 1.16x to 1.46x as fast there. After an edit, the slowest round took up to 16% longer than the fastest in
ripgrep, and up to 8% in the others.

## Full build from nothing

No build folder exists. Everything is compiled, dependencies included.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.15x | 1.57x | 1.67x | **2.1x** | **2.3x** |
| rust-analyzer | 0.99x | 1.70x | 1.69x | **2.5x** | **2.5x** |
| ruff | 1.03x | 1.16x | 1.45x | 1.07x | **1.79x** |
| uv | 1.01x | 1.22x | 1.27x | **1.39x** | **1.47x** |

## Edit inside a function of a library

A text inside a function of a library that many crates use gets other characters, then the program is built again. No line moves, which is
the best case for us: see [below](#edits-that-are-harder-for-us). The first edit after a full build
takes longer, because some state is only written then, and because it adds a line, so that all lines below it move. For it, ours and ours + Cranelift are 2.7x and 2.8x as fast in ripgrep, 5.4x and 5.3x
in rust-analyzer, 2.0x and 2.6x in ruff, and 5.1x and 5.3x in uv.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.32x | 2.1x | 2.3x | **2.7x** | **2.8x** |
| rust-analyzer | 1.16x | 1.86x | 1.85x | **5.8x** | **6.1x** |
| ruff | 0.90x | 1.41x | 1.35x | **2.5x** | **2.6x** |
| uv | 1.14x | 2.6x | 2.5x | **8.0x** | **8.0x** |

## Change of the interface of a library

The library gets a new public function, and uses it. Without our wrapper, Cargo compiles all crates above it again.

| Project | Official + Cranelift | Tuned | Tuned + Cranelift | Ours | Ours + Cranelift |
| --- | ---: | ---: | ---: | ---: | ---: |
| ripgrep | 1.36x | 2.2x | 2.2x | **2.7x** | **2.9x** |
| rust-analyzer | 1.12x | 2.0x | 1.83x | **5.9x** | **6.2x** |
| ruff | 1.03x | 1.38x | 1.60x | 2.2x | **2.7x** |
| uv | 1.10x | 2.5x | 2.3x | **8.1x** | **8.1x** |

## Edits that are harder for us

These values come from our first series with all four projects, with an older version of ours, with LLVM, and **one build each**. So they show a
direction, not a size. "Tuned" also asked for huge memory pages then.

| | Other text in a line | Lines added, so all below move | Other text, but in the topmost crate |
| --- | ---: | ---: | ---: |
| ripgrep: ours | 2.8x | 2.7x | 2.7x |
| ripgrep: tuned | 2.4x | 2.2x | 2.8x |
| rust-analyzer: ours | 6.2x | 5.0x | 4.1x |
| rust-analyzer: tuned | 2.2x | 2.0x | 4.0x |
| ruff: ours | 2.5x | 2.0x | 3.6x |
| ruff: tuned | 1.49x | 1.48x | 3.3x |
| uv: ours | 7.7x | 5.7x | not measured |
| uv: tuned | 2.7x | not measured | not measured |

* **Lines that move cost us 9% to 45% more time** in this series, and the official compiler at most 8%. Crates that use generic or inline functions from the edited
  file are then compiled again, because their debug information contains the lines.
* Three other series, only of rust-analyzer, had 0% to 13% more time for moved lines.
* **In an edit of the topmost crate, nothing can be left out**, because no crate depends on it. So "tuned" was about as fast. The current version is
  not measured.

## Full build without state for later edits

In dev builds, rustc saves state for your own crates, so that the next build after an edit has less to do. If a build server starts with an empty
build folder and throws it away afterwards, this is wasted, and `CARGO_INCREMENTAL=0` switches it off. Here it is off on both sides.

| Project | Ours + Cranelift | Time that this setup saves without the state |
| --- | ---: | ---: |
| rust-analyzer | 2.6x | 18% |
| ruff | 1.90x | 13% |
| uv | 1.38x | 3% |

The official compiler gains 6% to 17%. While you develop, leave the state on: without it, our first build after an edit took 1.6 to 1.8 times as
long. The values are medians of 5 rounds from two other series, both without ripgrep. In uv, one of them has 3% and the other 9%, so that value is
uncertain. All of this was measured with 20 cores, and Cargo knew from earlier builds how long each crate takes. A new build server with fewer
cores will gain less from our setup.

## What the setups are

* **Official**, which is 1x: Rust 1.100.0 with default settings.
* **Tuned**: the same compiler with the mold linker, 8 frontend threads, and only line tables as debug information, so a debugger shows lines
  but no variables. This needs none of our work, only a nightly compiler or `RUSTC_BOOTSTRAP=1`. On x86-64 Linux, Rust already uses a faster
  linker (lld) by default, so mold will give less there than here on 64-bit Arm.
* **Ours**: our compiler, wrapper and Cargo with the settings of "tuned", and huge memory pages after an edit. This includes
  [Headstart](https://github.com/PowderworksCode/headstart), which is not our work. Cargo also knows from earlier builds how long each crate
  takes, even for a full build. And the output of macros is reused for a list of crates that we have checked by hand
  ([setups.py](../candidates/suite/setups.py)); see [macros](../candidates/rustc-brr/README.md#macros).
* **+ Cranelift**: with Cranelift, also not our work, instead of LLVM. The stable release has no Cranelift, so the first two columns with it use
  the official build of a newer commit. In an earlier and less careful series, that commit was 2% to 9% slower in full builds with LLVM, so
  its Cranelift may be a little better than it looks here. On the other hand, it cannot unwind: a panic always ends the program, even inside
  `catch_unwind`. In ours, panics work as usual, which costs time.

What we see in them:

* For full builds, our setup with Cranelift has the best value in all four projects, 1.5x to 2.5x. The settings and Cranelift alone, without
  any of our work, already give 1.3x to 1.7x. On top of that, our setup, which includes Headstart, is 1.5x as fast in rust-analyzer, 1.4x in
  ripgrep, and 1.2x in ruff and uv. These factors compare two series, so give or take 10%, and in uv little is certain. The series do not
  show how much of that is Headstart.
* **Full builds are mostly faster because more runs at the same time, not because there is less work.** All this was measured with 20 cores.
  Compared with the official compiler, ours needs 1.1 to 1.3 times the processor time with LLVM, about the same as "tuned", and 0.6 to 1.2 times
  with Cranelift. Cranelift alone saves 11% to 46% of the processor time in the official compiler, but with this many cores, full builds of the
  three larger projects hardly get shorter from that. The exception is ruff, where most of the gain with Cranelift is less work. With fewer cores,
  expect less from our setup and more from Cranelift.
* Without Cranelift, our full build of ruff is slower than the tuned compiler, although both need the same processor time. We do not know why yet.
* After an edit, there is less work to do. "Tuned" already helps a lot: inside a function, it saves more seconds than all that comes after
  it, except in ruff. In the three larger projects, both of ours, with Headstart and huge pages, are then 1.8x to 3.3x as fast as "tuned"
  with LLVM (without Cranelift, up to 3.1x), and 1.6x to 3.2x when the edit changes the interface. In ripgrep it is 1.25x to 1.35x.
* After an edit, Cranelift alone makes the official compiler 1.10x to 1.16x as fast in rust-analyzer and uv. In ruff, it is slower when the edit
  is inside a function.
* **After an edit, our wrapper asks for huge memory pages**, for each crate that was compiled in the same build folder before. With ours +
  Cranelift, that saves 5% to 15% of the time after an edit in one library, and 3% to 15% if all crates of the project are compiled again
  ([data](../candidates/suite/results/again.jsonl)). It needs more memory: after an edit inside a function 8% to 11%, about 80 to 125 MB, and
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
are read in, as on a machine with a single setup. The raw data, in seconds, are in [readme.jsonl](../candidates/suite/results/readme.jsonl), for
the two columns with Cranelift but without our work in [final.jsonl](../candidates/suite/results/final.jsonl), and for builds without state in
[state.jsonl](../candidates/suite/results/state.jsonl). [speedups.py](../candidates/suite/speedups.py) makes the tables from these three.
The time of the first edit without state is in [noinc.jsonl](../candidates/suite/results/noinc.jsonl).

