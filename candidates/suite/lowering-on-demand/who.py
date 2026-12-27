"""who.py: reads `perf script`; which queries ask for the HIR of an item (samples inside lower_to_hir, by the nearest queries above it)"""
import sys,re,collections
near=collections.Counter(); path=collections.Counter(); stack=[]; total=low=0
def done():
    global total,low
    if not stack: return
    total+=1
    i=next((i for i,f in enumerate(stack) if 'invoke_provider_fn' in f and '::lower_to_hir::' in f),None)
    if i is None: return
    low+=1; q=[m[1] for f in stack[i+1:] for m in [re.search(r'query_vtables(?:\[\w+\])?::(\w+)::invoke_provider_fn',f)] if m]
    q=[x for j,x in enumerate(q) if j==0 or q[j-1]!=x]; near[next((x for x in q if x not in ('lower_to_hir','hir_owner','hir_attr_map')),'-')]+=1; path[' < '.join(q[:6])]+=1
for l in sys.stdin:
    if l.startswith(('\t',' ')) and l.strip(): stack.append(l.strip())
    elif not l.strip(): done(); stack=[]
done(); print(f'{low} of {total} samples are inside lower_to_hir'); [print(f'{c/low:6.1%} {q}') for q,c in near.most_common(14)]; print(); [print(f'{c/low:6.1%} {q}') for q,c in path.most_common(16)]
