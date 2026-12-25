"""folded.py FOLDED MAP PROGRAM UNFOLDED: from mold's --print-icf-sections and -Map, how many functions are equal to another one, and which are most common; and from the
sizes of .text in PROGRAM and in the same program linked without --icf, how many bytes that saves. Cranelift gives all functions of a file the same section name, so count lines, not names."""
import collections, re, subprocess, sys
folded, table, *programs = sys.argv[1:]; gone = 0; kept = None; groups = collections.Counter()
for l in open(folded, errors='replace'):
    if l.startswith('selected section '): kept = l.split(' ', 2)[2].strip()
    elif 'removing identical section' in l and ':(.text' in l: gone += 1; groups[kept] += 1
live = sum(bool(re.search(r':\(\.text[^)]*\)\s*$', l)) for l in open(table, errors='replace'))
assert gone and live, 'nothing found: has the format of mold changed?'
print(f'{gone} of {live + gone} functions are equal to another one that stays: {gone / (live + gone):.1%}')
a, b = (int(re.search(r' \.text +PROGBITS +\w+ +\w+ +(\w+)', subprocess.run(['readelf', '-SW', p], capture_output=True, text=True, check=True).stdout)[1], 16) for p in programs)
print(f'code: {a} instead of {b} bytes, {1 - a / b:.1%} less')
for k, c in groups.most_common(12): print(f'{c:6} equal to one in {k[-130:]}')
