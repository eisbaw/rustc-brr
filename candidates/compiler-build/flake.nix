{
  description = "Our rustc in several variants: which flags is the compiler itself built with?";

  # The tools are pinned here. What the compiler is linked with is not: see README.md.
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/b25309931cfda5f0b8805f462a29897eeae50168";

  outputs = { self, nixpkgs }:
    let
      each = f: nixpkgs.lib.genAttrs [ "aarch64-linux" ] /* the only one that we tried */ (system: f nixpkgs.legacyPackages.${system});
    in {
      # The settings as data: nix eval --json path:.#variants
      variants = import ./variants.nix { inherit (nixpkgs) lib; };

      packages = each (pkgs: rec {
        # nix run path:. -- VARIANT SOURCE WORK OUT
        build = pkgs.writeShellApplication {
          name = "build-rustc";
          runtimeInputs = with pkgs; [ git jq python3 cmake ninja rsync gnutar xz gawk patch llvmPackages_21.bolt ];
          runtimeEnv = {
            VARIANTS = pkgs.writeText "variants.json" (builtins.toJSON self.variants);
            MIMALLOC = pkgs.mimalloc.src;
            OPENSSL_INCLUDE_DIR = "${pkgs.openssl.dev}/include";
            OPENSSL_LIB_DIR = "${pkgs.lib.getLib pkgs.openssl}/lib";
          };
          text = builtins.readFile ./build.sh;
        };
        default = build;
      });

      checks = each (pkgs: {
        # Unknown settings in variants.nix stop the evaluation, and shellcheck reads build.sh when this is built.
        build = self.packages.${pkgs.stdenv.hostPlatform.system}.build;
      });
    };
}
