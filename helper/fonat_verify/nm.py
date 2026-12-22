"""Chrome Native Messaging keretezés: 4 bájtos (natív bájtsorrendű) hossz + UTF-8 JSON."""

from __future__ import annotations

import json
import struct
from typing import Any, BinaryIO, Optional

MAX_OUT = 1024 * 1024  # Chrome felé egy üzenet legfeljebb 1 MB
MAX_IN = 64 * 1024 * 1024


def read_message(stream: BinaryIO) -> Optional[Any]:
    header = stream.read(4)
    if not header:
        return None
    if len(header) < 4:
        raise EOFError("Csonka Native Messaging fejléc.")
    (length,) = struct.unpack("=I", header)
    if length > MAX_IN:
        raise ValueError("Túl nagy bejövő üzenet.")
    body = stream.read(length)
    if len(body) < length:
        raise EOFError("Csonka Native Messaging üzenet.")
    return json.loads(body.decode("utf-8"))


def encode_message(message: Any) -> bytes:
    body = json.dumps(message, ensure_ascii=False).encode("utf-8")
    if len(body) > MAX_OUT:
        raise ValueError("A válasz meghaladja a Native Messaging 1 MB-os korlátját.")
    return struct.pack("=I", len(body)) + body


def write_message(stream: BinaryIO, message: Any) -> None:
    stream.write(encode_message(message))
    stream.flush()
