"""Bracket all four Cargo requests with one scoped worker allocation."""

import os
import secrets
import socket
import struct
import time

FRAME = struct.Struct("<65s3xIQqII")


def _control(srv, graph_id, action, parent=0, mask=0):
    body = struct.pack("<6I", 0x31505247, 6, action, parent, mask, 0)
    identity = secrets.randbits(64) or 1, time.monotonic_ns() // 1000, 0, graph_id
    version = srv.version.encode()
    with socket.socket(socket.AF_UNIX) as channel:
        channel.settimeout(45)
        channel.connect(srv.env["GPU_WHOLE_SOCKET"])
        pid, uid, _ = struct.unpack(
            "3i", channel.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
        )
        if (pid, uid) != (srv.pid, os.geteuid()):
            raise RuntimeError("graph worker replaced")
        channel.sendall(FRAME.pack(version, len(body), *identity) + body)
        channel.shutdown(socket.SHUT_WR)
        with channel.makefile("rb") as stream:
            if stream.read(FRAME.size + 1) != FRAME.pack(version, 0, *identity):
                raise RuntimeError(f"graph control rejected {action=} {graph_id=}")


def open_graph(srv, graph_id):
    _control(srv, graph_id, 1)


def inherit_graph(srv, graph_id, parent, mask):
    _control(srv, graph_id, 3, parent, mask)


def close_graph(srv, graph_id):
    _control(srv, graph_id, 2)
