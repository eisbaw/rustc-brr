{ pkgs ? import <nixpkgs> {} }:
pkgs.mkShell {
  packages = with pkgs; [
    just git rsync openssh python3 curl cacert xz
    cmake ninja pkg-config openssl zlib patchelf
    rustc cargo
  ];
  # Rust bootstrap and Cargo write to ordinary, persistent build directories.
  shellHook = ''
    if [ -x /usr/local/cuda/bin/nvcc ]; then
      export PATH="/usr/local/cuda/bin:$PATH"
    fi
  '';
}
