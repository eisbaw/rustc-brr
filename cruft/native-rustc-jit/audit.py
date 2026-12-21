"""Independent checks for the pinned, already validated rustc module."""
import struct
import re
from io import BytesIO

def require(ok, message):
    if not ok:
        raise RuntimeError(message)

class Reader(BytesIO):
    def number(self):
        value=0
        for shift in range(0,35,7):
            byte=self.read(1)[0]
            value|=(byte&127)<<shift
            if byte<128:return value
        raise ValueError("LEB128")
    def block(self):
        return self.read(self.number())
    def vec(self):
        return range(self.number())

def audit(wasm,folder):
    stream=Reader(wasm.read_bytes())
    require(stream.read(8)==b"\0asm\1\0\0\0","Wasm version")
    sections={}
    while kind:=stream.read(1):
        block=stream.block()
        if kind!=b"\0": sections[kind[0]]=Reader(block)
    with (folder/"layout.bin").open("rb") as layout:
        start,count,slots,globals_,pages,limit=struct.unpack("<6I",layout.read(24))
        imports=sections[2]
        types=[]
        for _ in imports.vec():
            require(imports.block()==b"wasi_snapshot_preview1","unexpected import")
            imports.block()
            require(imports.number()==0,"expected function")
            types.append(imports.number())
        host=len(types)
        functions=sections[3]
        types += [functions.number() for _ in functions.vec()]
        require(len(types)==count and start<count,"function count")
        code=sections[10]
        sizes=[len(code.block()) for _ in code.vec()]
        require(len(sizes)==count-host and min(sizes)>0 and not code.read(1),"function bodies")
        tokens=set()
        for i,typ in enumerate(types):
            token,num,service=struct.unpack("<III",layout.read(12))
            require(typ==num and bool(service)==(i<host),"signature")
            if i>=host:
                require(token>=4096 and token not in tokens,"missing native entry")
                tokens.add(token)
        tables=sections[4]
        require(tables.number()==1 and tables.read(1)==b"\x70","one funcref table")
        tables.number()
        require(tables.number()==slots,"table size")
        table=[0xffffffff]*slots
        elements=sections[9]
        for _ in elements.vec():
            require(elements.number()==0 and elements.read(1)==b"\x41","active segment")
            pos=elements.number()
            require(elements.read(1)==b"\x0b","offset")
            for j in elements.vec():table[pos+j]=elements.number()
        for i in table:
            typ=types[i] if i<count else 0xffffffff
            require(struct.unpack("<II",layout.read(8))==(i,typ),"table mismatch")
        require(len(layout.read())==globals_*8+pages*65536 and pages<=limit,"layout")
    declared=set()
    for part in folder.glob("part*.ptx"):
        text=part.read_text()
        for region,branches in re.findall(r"\.visible \.func .*? region(\d+)\(.*?start: \.branchtargets ([^;]+);",text,re.S):
            declared.update((1+int(region))*4096+i for i,_ in enumerate(branches.split(",")))
    require(tokens<=declared,"missing PTX entry")
    return dict(imports=host,definitions=len(tokens),slots=slots,body_bytes=sum(sizes),continuations=len(declared))
