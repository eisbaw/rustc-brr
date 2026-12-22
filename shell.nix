{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = with pkgs; [
    just git rsync openssh python3 curl cacert xz zstd
    cmake ninja pkg-config openssl zlib patchelf
    rustc cargo
  ];
  # Rust bootstrap and Cargo write to ordinary, persistent build directories.
  shellHook = ''
    # Prebuilt CI LLVM needs zlib when loaded by the stage 1 compiler.
    export LD_LIBRARY_PATH="${pkgs.lib.makeLibraryPath [ pkgs.zlib ]}''${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    if [ -x /usr/local/cuda/bin/nvcc ]; then
      export PATH="/usr/local/cuda/bin:$PATH"
    fi
  '';
}
