"""Probe one actual AArch64 symbol in a private executable copy."""
from pathlib import Path
import signal
import struct
import subprocess


def patch(binary, clone, symbol, *, trap):
    binary, clone = Path(binary), Path(clone)
    symbols = subprocess.check_output(["nm", "-S", binary], text=True)
    (address, size, kind, _) = next(line.split() for line in symbols.splitlines()
                                    if line.split()[-1] == symbol)
    assert kind in ("t", "T") and int(size, 16) >= 8
    sections = subprocess.check_output(["objdump", "-h", binary], text=True)
    (text,) = [row.split() for row in sections.splitlines() if row.split()[1:2] == [".text"]]
    relative = int(address, 16) - int(text[3], 16)
    if not 0 <= relative <= int(text[2], 16) - 8:
        raise RuntimeError(f"symbol outside .text {symbol}")
    offset = int(text[5], 16) + relative
    data = bytearray(binary.read_bytes())
    # BRK #0 or mov w0,#0 followed by RET. Do not edit the measured ELF.
    struct.pack_into("<II", data, offset, 0xD4200000 if trap else 0x52800000, 0xD65F03C0)
    with clone.open("xb") as f:
        f.write(data)
    clone.chmod(0o700)
    return offset


def require_trap(binary, clone, symbol, args=(), **kwargs):
    offset = patch(binary, clone, symbol, trap=True)
    # Disable core dumps for this intentional trap only.
    test = subprocess.run(["/bin/bash", "-c", 'ulimit -c 0; exec "$@"', "probe", clone, *args],
                          capture_output=True, timeout=30, **kwargs)
    if test.returncode != -signal.SIGTRAP:
        raise RuntimeError(f"did not execute {symbol}: {test.returncode} {test.stderr}")
    return dict(symbol=symbol, offset=offset, exit=test.returncode)
