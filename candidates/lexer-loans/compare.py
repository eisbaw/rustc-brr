"""Align active loans and origins without using stock MIR as compiler input."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import re
import runpy
import struct
import sys

HERE = Path(__file__).resolve().parent
diagnostic = runpy.run_path(str(HERE/"run.py"))
lower = diagnostic["module"]["lower"]
stock = lower.stock
from image import Image
from inputs import require


def read(d, q, mode):
    table, masks, stats = {}, defaultdict(list), {}
    for defid, event, a, b, c, e in struct.iter_unpack("<6I", (d/(mode+".bin")).read_bytes()):
        stage = event//3
        if event%3 == 0:
            stats[defid,stage] = a,b,c,e
        elif event%3 == 1:
            table[defid,stage,a] = (b,c,e)
        else:
            masks[defid,a].append((stage, b | c<<32))
    require(len(stats) == 2*len(q.bodies) and sum(r[1] for r in stats.values()) == len(table), d)
    active = {}
    for (owner,pc),rows in masks.items():
        active[owner,pc] = sorted(table[owner,stage,j] for stage,bits in rows
                                  for j in range(bits.bit_length()) if bits>>j&1)
    loans = defaultdict(list)
    for (owner,stage,j),record in table.items():
        loans[owner].append(record)
    return stats, {k: sorted(v) for k,v in loans.items()}, active


def span(q, d, site):
    lo, hi = q.nodes[site][3:5]
    start, _, name, _ = max((x for x in q.files if x[0]<=lo), key=lambda x:x[0])
    path = d/"src"/Path(q.text(name)).name
    data = path.read_bytes()
    def coord(n):
        txt=data[:n-start].decode()
        return f"{1+txt.count(chr(10))}:{1+len(txt.rsplit(chr(10),1)[-1])}"
    return f"{path.name}:{coord(lo)}: {coord(hi)}"


def scopes(dump):
    result = {}
    for m in re.finditer(r"^    bb(\d+)(?: \(cleanup\))?: \{\n(.*?)^    }", dump.read_text(), re.M|re.S):
        lines=[s for s in m[2].splitlines() if not s.strip().startswith("//")]
        for j,s in enumerate(lines):
            result[int(m[1]),j] = s
    return result


def compare(d):
    q = Image(d/"typed/input.qin")
    lir = lower.verify.Module(d/"typed.lir")
    full = d.name=="original"
    if full:
        require((d/"stock-thir.out").is_file(), "missing original stock THIR")
    refs = stock.thir(d, q) if full else {}
    if not full:
        # Pristine THIR dumping fails when borrow checking fails. Align
        # only the changed function by its HIR identity and unique spans.
        owner, = [f[0] for f in q.bodies if q.text(q.nodes[f[3]][8])=="unescape_char"]
        refs[owner] = dict(path="unescape::unescape_char")
    stats, loans, active = read(d,q,"gpu")
    require((stats,loans,active)==read(d,q,"cpu"),"native replay disagreement")
    totals = Counter()
    diffs = []
    for fn in lir.functions:
        owner = fn.owner
        if owner not in refs:
            continue
        ref = refs[owner]
        name = ref["path"].replace("::","-")
        if name=="cursor-EOF_CHAR":
            continue
        dump = d/"nll"/("rustc_lexer."+name+".-------.nll.0.mir")
        blocks=stock.read_mir(dump)
        if full:
            summary=stock.summarize(blocks, ref)
        else:
            calls=defaultdict(list)
            for x in lir.ops:
                if x.op==1 and x.body==owner:
                    calls[span(q,d,x.site)].append(x.site)
            summary=dict(calls={bb: dict(sites=calls[r["span"].split("/")[-1]])
                                for bb,r in blocks.items() if r["kind"]=="call"})
        orig=diagnostic["oracle"](dump.with_name(dump.name.replace("nll.0.mir","borrows.borrowck.dot")))
        lines=scopes(dump)
        require(lines.keys()==orig.keys(),(name,lines.keys()^orig.keys()))
        origins, issued = {}, {}
        for _,id_,at in diagnostic["fact"](d/"facts"/name,"loan_issued_at"):
            pt=diagnostic["point"](at)
            stmt=lines[pt]
            issued[int(id_[2:])]=pt
            origins[int(id_[2:])]=(stock.span(stmt).split("/")[-1], "fake" if "&fake" in stmt else "mut" if "&mut" in stmt else "shared")
        def key(record):
            pc,site,cause=record
            x=lir.ops[pc]
            modes={c[3] for c in q.captures[x.first:x.first+x.count]} if cause==1 else set()
            require(cause!=1 or len(modes)==1, "ambiguous mixed capture modes")
            mut=x.b>1 if cause==0 else modes=={2}
            return span(q,d,site), ("fake" if cause==2 else "mut" if mut else "shared")
        issue=Counter(origins.values())
        observed=Counter(map(key,loans.get(owner,[])))
        totals.update(stock=len(origins), native=observed.total(), matched=(issue&observed).total(),
                      points=len(orig), pcs=stats[owner,0][0])
        if issue!=observed:
            diffs.append((name,"origins",list((issue-observed).elements()),list((observed-issue).elements())))
        # Simultaneous capture and guard loans share one native issue site.
        # Compare the other active regions at that frontier. For a guard
        # use its entry, before testing the condition.
        groups = defaultdict(list)
        for record in loans.get(owner,[]):
            pc,site,cause=record
            groups[pc].append(record)
        stock_at, native_at = Counter(), Counter()
        for pc, group in groups.items():
            first=group[0]
            cut=pc
            if first[2] in (2,3):
                cut=3*q.children(lir.ops[pc].site)[1]+1
            rest=tuple(sorted(key(x) for x in active.get((owner,cut),[]) if x not in group))
            for record in group:
                native_at[key(record),rest]+=1
        for loanid,pt in issued.items():
            other=orig[pt][1] & ~(1<<loanid)
            # Derive sibling groups independently from stock. Guard
            # bindings directly precede a fake read. Closure captures
            # initialize consecutive operands of the same constructor.
            bb,index=pt
            for j,(block,i) in issued.items():
                if bb!=block or i>=index:
                    continue
                guard=origins[loanid][1]=="fake" and i+1==index
                capture=origins[j]==origins[loanid] and " = {closure@" in lines.get((bb,index+1),"")
                if guard or capture:
                    other &= ~(1<<j)
            rest=tuple(sorted(v for j,v in origins.items() if other>>j&1))
            stock_at[origins[loanid],rest]+=1
        totals.update(at_issue=(native_at & stock_at).total())
        if native_at!=stock_at:
            diffs.append((name,"issue sets",list((stock_at-native_at).elements())[:4],list((native_at-stock_at).elements())[:4]))
        totals.update(bodies=1, native_issue_pcs=len(groups),
                      repeated=sum(c-1 for c in issue.values()))
        for bb, call in summary["calls"].items():
            site,=call["sites"]
            pc=3*site+2
            require(lir.ops[pc].op==1 and lir.ops[pc].body==owner,call)
            point=(bb,len(blocks[bb]["code"])-1)
            mask=orig[point][1]
            expected=sorted(value for j,value in origins.items() if mask>>j&1)
            actual=sorted(map(key, active.get((owner,pc),[])))
            totals.update(calls=1,equal=int(expected==actual),stock_live=len(expected),native_live=len(actual))
            if expected!=actual: diffs.append((name,site,expected,actual))
    totals["stock_other_locations"]=totals["points"]-totals["calls"]-totals["stock"]
    totals["native_other_locations"]=totals["pcs"]-totals["calls"]-totals["native_issue_pcs"]
    if full:
        require((totals["bodies"],totals["calls"],totals["stock"],totals["points"]) ==
                (73,417,310,6054), ("incomplete original stock oracle", totals))
    else:
        require(totals["bodies"] == 1 and totals["calls"] > 3 and totals["stock"] > 4,
                ("missing edited borrow sites", d))
    return dict(totals=totals, differences=diffs)


def check(root):
    inputs = json.loads((root/"measurements.json").read_text())
    report = {}
    for case, measurement in inputs.items():
        if not isinstance(measurement, dict) or "projection" not in measurement.get("typed", {}):
            continue
        d = root/case
        row = compare(d)
        report[case] = row
        print(case, dict(row["totals"]), flush=True)
    require(set(report)=={"original","mutable","shared","last","reborrow","sibling",
                          "parent","branch","join","backedge","loop"},report.keys())
    (root/"aligned.json").write_text(json.dumps(report,indent=2)+"\n")
    for case, row in report.items():
        require(not row["differences"], (case, row["differences"][:1]))


if __name__=="__main__":
    check(Path(sys.argv[1]))
