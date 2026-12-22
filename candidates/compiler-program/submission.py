"""LPB1 library request to the current native compiler process."""

import os
import secrets
import socket
import struct
from time import monotonic_ns as clock

FRAME = struct.Struct("<65s3xIQqII")


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def submit(server, folder, cfg, row):
    tag = folder.name.encode()
    data = (
        struct.pack("<III", 0x3142504C, int(cfg["policy"] == "typed"), len(tag))
        + tag
        + b"\0" * (-len(tag) % 4)
    )
    require(24 <= len(data) <= 140, tag)
    nonce = row["library_nonce"] = secrets.randbits(64) or 1
    sent = clock() // 1000

    def header(n):
        return FRAME.pack(
            server.version.encode(), n, nonce, sent, 0, cfg.get("graph_id", 0)
        )

    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(45)
        s.connect(cfg["socket"])
        pid, uid, _ = struct.unpack(
            "3i", s.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        require((pid, uid) == (server.pid, os.geteuid()), "worker replaced")
        s.sendall(header(len(data)) + data)
        s.shutdown(socket.SHUT_WR)
        with s.makefile("rb") as f:
            reply = f.read(FRAME.size)
            n = FRAME.unpack(reply)[1]
            require(0 < n < 4096 and reply == header(n), "crossed library reply")
            body = f.read(n)
            require(len(body) == n and not f.read(1), "malformed library reply")
            return body
