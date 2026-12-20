import zlib

import pytest

from battlezone.archives.vise import extract_vise


def _packed(data):
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    stream = z.compress(data) + z.flush()
    stream += b"\0" * (len(stream) & 1)
    out = bytearray(stream)
    out[0::2], out[1::2] = stream[1::2], stream[0::2]
    return bytes(out)


def test_streams_are_recovered_and_named(tmp_path):
    files = [b"BWD2" + bytes(range(200)) * 3, b"classLabel = wingman\r\n" * 20]
    package = tmp_path / "setup.exe"
    package.write_bytes(b"MZ junk " + b"ESIV" + b"".join(_packed(f) for f in files))
    assert extract_vise(package, tmp_path / "out") == 2
    assert (tmp_path / "out" / "00000.bwd2").read_bytes() == files[0]
    assert (tmp_path / "out" / "00001.bin").read_bytes() == files[1]


def test_a_non_vise_file_is_refused(tmp_path):
    other = tmp_path / "a.exe"
    other.write_bytes(b"MZ nothing here")
    with pytest.raises(ValueError):
        extract_vise(other, tmp_path / "out")
    assert not (tmp_path / "out").exists()
