"""Recover the files packed in an Installer VISE setup program (read only; nothing is run).

VISE stores each file as a raw deflate stream with every byte pair swapped, after an ``ESIV`` tag.
The stream directory is not decoded, so files come out numbered, named by content type.
"""

from __future__ import annotations

import zlib
from pathlib import Path
from typing import Iterator, Optional, Tuple, Union

_MAX_FILE = 80_000_000
_MAX_GAP = 2_000_000                            # give up this far past the last stream
_MAGIC = {b"BWD2": ".bwd2", b"RIFF": ".wav", b"ZFSF": ".zfs", b"DDS ": ".dds", b"\x89PNG": ".png"}


def _swap(data: bytes) -> bytes:
    out = bytearray(data[:len(data) & ~1])
    out[0::2], out[1::2] = out[1::2], out[0::2]
    return bytes(out)


def _inflate(buf: memoryview, pos: int) -> Optional[Tuple[bytes, int]]:
    z, chunks, total, step, at = zlib.decompressobj(-15), [], 0, 512, pos
    try:
        while not z.eof and at < len(buf):
            chunk = z.decompress(buf[at:at + step])
            chunks.append(chunk)
            total += len(chunk)
            at += step
            step = 65536
            if total > _MAX_FILE:
                return None
    except zlib.error:
        return None
    if not z.eof:
        return None
    return b"".join(chunks), min(at, len(buf)) - len(z.unused_data)


def iter_streams(data: bytes) -> Iterator[bytes]:
    """Every packed file of a VISE package, in order. Raises ``ValueError`` if it is not one."""
    base = data.find(b"ESIV")
    if base < 0:
        raise ValueError("not an Installer VISE package (no ESIV tag)")
    return _streams(data, base)


def _streams(data: bytes, base: int) -> Iterator[bytes]:
    swapped = [memoryview(_swap(data[base + parity:])) for parity in (0, 1)]
    q = last = 0
    while q < len(data) - base - 4 and q - last < _MAX_GAP:
        for parity in (0, 1):
            start = q - parity
            if start < 0:
                continue
            found = _inflate(swapped[parity], start)
            if found and len(found[0]) >= 16 and found[1] - start > 8:
                yield found[0]
                q = last = found[1] + parity
                break
        else:
            q += 1


def extract_vise(path: Union[str, Path], out_dir: Union[str, Path]) -> int:
    """Write each recovered file to ``out_dir`` as ``NNNNN.ext``; returns how many."""
    streams = iter_streams(Path(path).read_bytes())
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    count = 0
    for data in streams:
        (out / f"{count:05d}{_MAGIC.get(data[:4], '.bin')}").write_bytes(data)
        count += 1
    return count
