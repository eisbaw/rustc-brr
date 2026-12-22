"""Diagnostic solver for the pinned upstream CFG. No native compiler consumes this data."""
import html
import json
from pathlib import Path
import re
import runpy
import shutil
import struct
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"lexer-module"))
module = runpy.run_path(str(HERE.parent/"lexer-module/run.py"))
from inputs import STOCK, invoke, require, sha, unicode_source, write

regions = module["regions"]


def oracle(path):
    # The AfterOnly graph prints the block entry and one delta per location.
    rows = {}
    for tr in re.findall("<tr>(.*?)</tr>", path.read_text()):
        cols = [html.unescape(re.sub("<.*?>","",s)) for s in re.findall("<td .*?>(.*?)</td>",tr)]
        if len(cols)==1 and re.fullmatch(r"bb\d+",cols[0]):
            block, index = int(cols[0][2:]), 0
        elif len(cols)==3 and cols[1]=="(on start)":
            state = sum(1<<int(i) for i in re.findall(r"bw(\d+)",cols[2]))
        elif len(cols)==3 and cols[0]:
            require(cols[0] in ("T",str(index)),cols)
            before = state
            for sign, bw in re.findall(r"([+-])bw(\d+)",cols[2]):
                mask = 1<<int(bw)
                state = state|mask if sign=="+" else state&~mask
            require((block,index) not in rows, path)
            rows[block,index] = before,state
            index += 1
    return rows


def fact(folder, name):
    for line in (folder/(name+".facts")).read_text().splitlines():
        yield [s.strip('"') for s in line.split("\t")]


def point(s):
    return tuple(map(int,re.search(r"bb(\d+)\[(\d+)\]",s).groups()))


def words(values):
    return struct.pack(f"<{len(values)}I", *values)


def packet(folder):
    paths = sorted((folder/"nll").glob("*.nll.0.mir"))
    require(len(paths)==73,paths)
    header = [len(paths)]
    payload, owners = [], {}
    total = 0
    for path in paths:
        owner, counts, width, subset, seeds, _, loans = regions.table(path)
        # Match the column order in table() using the unsolved liveness seeds.
        points = sorted(set.union(*(regions.points(x) for x in re.findall(
            r"^\| '\?(?:\d+) live at \{(.*)\}", path.read_text(),re.M))))
        positions = {p:i for i,p in enumerate(points)}
        require(width == (len(points)+31)//32,owner)
        facts = folder/"facts"/owner
        cfg, starts = [], set()
        for a,b in fact(facts,"cfg_edge"):
            u,v = positions[point(a)],positions[point(b)]
            if a.startswith("Start"):
                require(u==v and b.startswith("Mid"), (a,b))
                starts.add(u)
            else:
                require(a.startswith("Mid") and b.startswith("Start"), (a,b))
                cfg.append((u,v))
        require(starts==set(positions.values()),owner)
        effects = [[0,0,0] for _ in points]
        origins = []
        for bw,bb,i,r in sorted(loans):
            require(bw == len(origins) and bw < 64,bw)
            origins.append(r)
            effects[positions[bb,i]][0] |= 1<<bw
        for loan,at in fact(facts,"loan_killed_at"):
            effects[positions[point(at)]][1] |= 1<<int(loan[2:])
        for at,loan in fact(facts,"loan_invalidated_at"):
            effects[positions[point(at)]][2] |= 1<<int(loan[2:])
        header.extend([counts["regions"],len(points),len(origins),len(subset),len(cfg),
                       1+7*len(paths)+len(payload),total])
        total += len(points)
        payload.extend(v for edge in subset+cfg for v in edge)
        payload.extend(origins)
        payload.extend(v for row in effects for x in row for v in (x&0xffffffff,x>>32))
        payload.extend(seeds)
        require(owner not in owners,owner)
        owners[owner] = points
    return words(header+payload),owners


def compare(folder, owners, output):
    expected = {}
    for path in (folder/"nll").glob("*.borrows.borrowck.dot"):
        owner = path.name.split(".")[1]
        require(owner not in expected,owner)
        expected[owner] = oracle(path)
    require(expected.keys()==owners.keys(), "owner mismatch")
    states = iter(struct.iter_unpack("<QQQ",output))
    before = after = 0
    conflicts, mismatches = [], []
    for owner,points in owners.items():
        stock = expected[owner]
        require(set(points)==set(stock), (owner,set(points)^set(stock)))
        for p in points:
            entry,exit_,invalid = next(states)
            before += entry.bit_count()
            after += exit_.bit_count()
            if invalid:
                conflicts.append((owner,p,invalid))
            if (entry,exit_)!=stock[p]:
                mismatches.append((owner,p,entry,exit_,stock[p]))
    require(next(states,None) is None,"trailing results")
    return dict(entry=before,exit=after,conflicts=conflicts,differences=len(mismatches),
                first=mismatches[:1],sha=sha(output))


def exercise(root,dep,case):
    folder = root/case
    args = module["itr"].source(folder/"lexer","original",dep)
    args[args.index("-Cpanic=abort")] = "-Cpanic=unwind"
    bad = case=="loan"
    if bad:
        args[0] = shutil.copytree(args[0].parent, folder/"src")/"lib.rs"
        old = "let mut chars = literal_text.chars();"
        module["itr"].tokens.replace(args[0].with_name("unescape.rs"),old,
            old+" let held = &mut chars; let second = &mut chars; held.next(); second.next();")
    _,log = invoke(folder,"stock",[STOCK,*args,"-Znll-facts","-Znll-facts-dir="+str(folder/"facts"),
        "-Zdump-mir-dataflow=yes","-Zdump-mir=nll|borrows","-Zmir-include-spans=yes",
        "-Zdump-mir-dir="+str(folder/"nll"),"--emit=metadata","-o",folder/"stock.rmeta"],code=int(bad))
    require(("E0499" in log)==bad,log[-300:])
    data, owners = packet(folder)
    (folder/"input.bin").write_bytes(data)
    write(folder/"points.json", owners)
    result = dict(input=sha(data),bytes=len(data),points=sum(map(len,owners.values())))
    for tag in ("cpu","gpu","mutant"):
        mutant = tag=="mutant"
        obj = folder/(tag+".bin")
        cmd = [root/("gpu" if mutant else tag),folder/"input.bin",obj]
        if mutant:
            cmd.append("--omit-scope-kills")
        invoke(folder,tag,cmd)
        row = result[tag] = compare(folder,owners,obj.read_bytes())
        row.update(json.loads((folder/(tag+".out")).read_text()))
        require(row["points"]==result["points"] and bool(row["differences"])==mutant, row)
        if not mutant:
            require(row["conflicts"]==([("unescape-unescape_char",(1,6),1)] if bad else []),row)
    require(result["cpu"]["sha"]==result["gpu"]["sha"],case)
    print(case, result["gpu"], "mutant differences",result["mutant"]["differences"],flush=True)
    return result


def main():
    control = module["derive"]["control"]
    info = control.preflight()
    root = Path(tempfile.mkdtemp(prefix="lexer-loans-",dir=control.ROOT/"runs"))
    print(root,flush=True)
    info["workers"] = module["lower"].compile_workers(root,HERE/"flow.cu")
    dep = root/"libunicode_xid.rlib"
    invoke(root,"dep",[STOCK,"--edition=2015","--crate-name=unicode_xid","--crate-type=lib",
         "-O","-Cpanic=unwind","-Cembed-bitcode=no","--cfg",'feature="default"',
         unicode_source("unicode-xid","0.2.6"),"-o",dep])
    write(root/"identity.json",info)
    report = {case:exercise(root,dep,case) for case in ("original","loan")}
    write(root/"results.json",report)


if __name__=="__main__":
    main()
