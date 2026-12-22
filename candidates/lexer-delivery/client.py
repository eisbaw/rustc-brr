#!/usr/bin/env python3
"""One request to the local, serial, trusted measurement service."""
import os
import socket
import sys
import json

src, obj, repeats = sys.argv[1:]
if repeats != "1":
    raise ValueError(repeats)
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(45)
    s.connect(os.environ["TOKEN_SOCKET"])
    s.sendall(json.dumps([os.environ["LEXER_NONCE"], src, obj,
                          [os.environ["LEXER_XID_" + k] for k in ("LOW", "HIGH", "SVH")]]).encode() + b"\n")
    response = s.makefile("rb").readline()
    if not response:
        raise RuntimeError("no response from lexer service")
    sys.stdout.buffer.write(response)
