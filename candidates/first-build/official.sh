set -e; D=~/topics/tenfold/official; mkdir -p $D/dl; cd $D/dl; U=https://static.rust-lang.org/dist
for c in rustc rust-std; do f=$c-1.99.1-aarch64-unknown-linux-gnu.tar.xz; [ -f $f ] || curl -sSfO $U/$f; curl -sSf $U/$f.sha256 | sha256sum -c -; tar -xf $f; done
mkdir -p $D/root; for c in rustc rust-std; do for p in $c-1.99.1-aarch64-unknown-linux-gnu/*/; do case $p in *doc*) ;; *) cp -r $p/. $D/root/;; esac; done; done; rm -f $D/root/manifest.in
$D/root/bin/rustc -vV; readelf -d $D/root/bin/rustc | grep NEEDED; ls $D/root/lib/rustlib/*/codegen-backends 2>/dev/null || echo no other backends; du -sh $D
