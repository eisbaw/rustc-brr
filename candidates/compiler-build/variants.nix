# What our compiler is built with. "base" is as close as possible to the official build for 64-bit Arm (dist-aarch64-linux in rustc's CI).
# The others say only what they change. The results are in README.md.
{ lib }:
let
  base = {
    # for bootstrap.toml of rustc
    bootstrap = {
      "build.allocator" = "jemalloc";
      "build.optimized-compiler-builtins" = true;
      "build.profiler" = true;
      "rust.incremental" = false;
      "rust.lto" = "thin";
      "rust.codegen-units" = 1;
      "rust.codegen-units-std" = 1;
      "rust.codegen-backends" = [ "llvm" "cranelift" ];
      "rust.lld" = true;
      "rust.bootstrap-override-lld" = true; # also makes symbols protected: otherwise, calls between the crates of the compiler go through the PLT
      "rust.frame-pointers" = false;
    };
    rustflags = [ ]; # for the compiler, after the flags of Cargo
    cflags = [ ]; # for C libraries in the compiler
    env = { }; # for the build, such as the settings of jemalloc
    profile = "llvm"; # which training: "llvm" is optimized.sh of ../rustc-brr, "setup" trains with the settings that we measure
    mimalloc = null; # not null: mimalloc in the place of jemalloc, built with these C flags
    bolt = false; # order the code of the finished compiler
    memory = "40G"; # stop the build if it needs more
    jobs = 14;
  };
  variant = changes:
    assert lib.assertMsg (lib.all (k: base ? ${k}) (lib.attrNames changes)) "unknown setting: ${toString (lib.attrNames changes)}";
    base // changes // { bootstrap = base.bootstrap // (changes.bootstrap or { }); };

  # The GX10 has Cortex-X925 and A725 cores. The smaller one is the common ground. With it, atomic operations are single instructions
  # and no longer calls of a function that first asks what the processor can do.
  native = {
    rustflags = [ "-Ctarget-cpu=cortex-a725" ];
    cflags = [ "-march=armv9-a" ];
  };
  page4k.env.JEMALLOC_SYS_WITH_LG_PAGE = "12"; # rustc sets 16, for kernels with pages of 64 KB
  small.mimalloc = [ "-DMI_DEFAULT_ALLOW_THP=0" ]; # mimalloc without huge pages
in lib.mapAttrs (_: variant) {
  base = { };
  inherit native page4k;
  mimalloc.mimalloc = [ ]; # turns on huge pages by itself
  inherit small;
  fat = { bootstrap."rust.lto" = "fat"; memory = "14G"; jobs = 4; };
  o2.rustflags = [ "-Copt-level=2" ];
  relr.rustflags = [ "-Clink-arg=-Wl,-z,pack-relative-relocs" ];
  trained.profile = "setup";
  bolt.bolt = true;
  native-bolt = native // { bolt = true; };
  # native, small and trained together; without BOLT
  best = native // { mimalloc = small.mimalloc ++ native.cflags; profile = "setup"; };
}
