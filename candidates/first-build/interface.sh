D=/tmp/eo-passes; rm -rf $D; mkdir -p $D/out; export RUSTC_BOOTSTRAP=1
cat > $D/w <<'W'
#!/usr/bin/env bash
n=x; p=; for a in "$@"; do [ "$p" = --crate-name ] && n=$a; p=$a; done
case $n in x|___|build_script*) exec "$@";; esac
"$@" -Ztime-passes 2> >(tee >(grep '^time:' > /tmp/eo-passes/out/$n) | grep -v '^time:' >&2)
W
chmod +x $D/w; cd ~/topics/tenfold/ripgrep
for i in 1 2; do rm -rf $D/t; CARGO_TARGET_DIR=$D/t RUSTC_WRAPPER=$D/w RUSTC=~/topics/tenfold/official/root/bin/rustc RUSTFLAGS=-Clink-arg=-fuse-ld=mold MALLOC_CONF=thp:always,metadata_thp:always cargo build --offline -q || exit 1; sleep 0.3; mv $D/out $D/out$i; mkdir $D/out; done
python3 - <<'P'
import glob, os, re, statistics as st
def load(f):
    d = {}
    for l in open(f):
        m = re.match(r'time:\s+([\d.]+);.*\s(\S+)$', l); d[m[2]] = d.get(m[2], 0) + float(m[1]) if m else 0
    return d
I = ['expand_crate', 'resolver', 'resolve_crate', 'coherence_checking', 'misc_checking_1', 'generate_crate_metadata', 'parse_crate']
rows = {}
for r in (1, 2):
    for f in glob.glob(f'/tmp/eo-passes/out{r}/*'):
        d = load(f); back = max(d.get('codegen_crate', 0), 0) + d.get('link', d.get('link_crate', 0)); inter = sum(d.get(k, 0) for k in ('expand_crate', 'resolve_crate', 'coherence_checking', 'misc_checking_1', 'generate_crate_metadata', 'parse_crate')); bodies = d.get('type_check_crate', 0) - d.get('coherence_checking', 0) + d.get('MIR_borrow_checking', 0) + d.get('MIR_effect_checking', 0) + d.get('misc_checking_2', 0) + d.get('misc_checking_3', 0)
        rows.setdefault(os.path.basename(f), []).append((d.get('total', 0), inter, bodies, back))
print(f'{"crate":18}{"total":>8}{"interface":>11}{"bodies":>8}{"backend":>9}{"interface / to metadata":>26}')
A = [0, 0]
for n, v in sorted(rows.items(), key=lambda x: -x[1][0][0]):
    t, i, b, c = [st.mean(x) for x in zip(*v)]; A[0] += i; A[1] += b
    if n in ('regex_syntax', 'regex_automata', 'bstr', 'globset', 'ignore', 'rg', 'serde_core', 'encoding_rs', 'aho_corasick', 'libc'): print(f'{n:18}{t:8.3f}{i:11.3f}{b:8.3f}{c:9.3f}{100 * i / (i + b):25.0f}%')
print(f'all crates: interface {A[0]:.2f} s, bodies {A[1]:.2f} s, share {100 * A[0] / sum(A):.0f}%')
P
rm -rf $D/t
