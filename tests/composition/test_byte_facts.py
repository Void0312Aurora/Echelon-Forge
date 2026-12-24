"""Exact raw bytes are distinct from owner semantic validation."""

from echelon_forge_sdk.composition.byte_facts import matches_raw_bytes, raw_sha256


def test_raw_byte_facts_keep_exact_digest_and_optional_size():
    # FIPS-style SHA-256 known-answer, including the zero-length byte domain.
    empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    digest = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    assert raw_sha256(b"") == empty
    assert matches_raw_bytes(b"", sha256=empty, size=0)
    assert raw_sha256(b"abc") == digest
    assert matches_raw_bytes(b"abc", sha256=digest)
    assert matches_raw_bytes(b"abc", sha256=digest, size=3)
    assert not matches_raw_bytes(b"abc", sha256=digest, size=4)
    assert not matches_raw_bytes(b"abc", sha256=digest.upper())
    assert not matches_raw_bytes(b"abd", sha256=digest, size=3)
    assert not matches_raw_bytes(b"abc\n", sha256=digest)
