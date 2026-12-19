"""The app's pure-Python Ed25519 check must agree with RFC 8032 and with the cryptography library."""

import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from crispclip.licensing import ed25519

# RFC 8032 section 7.1, tests 1-3
VECTORS = [
    ("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a", "",
     "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b"),
    ("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c", "72",
     "92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00"),
    ("fc51cd8e6218a1a38da47ed00230f0580816ed13ba3303ac5deb911548908025", "af82",
     "6291d657deec24024827e69c3abe01a30ce548a284743a445e3680d7db5ac3ac18ff9b538d16f290ae67f760984dc6594a7c15e9716ed28dc027beceea1ec40a"),
]


def test_rfc8032_vectors():
    for pub, msg, sig in VECTORS:
        pub, msg, sig = bytes.fromhex(pub), bytes.fromhex(msg), bytes.fromhex(sig)
        assert ed25519.verify(pub, msg, sig)
        assert not ed25519.verify(pub, msg + b"\x00", sig)
        bad = bytearray(sig)
        bad[5] ^= 1
        assert not ed25519.verify(pub, msg, bytes(bad))


def test_matches_cryptography_on_random_keys():
    for i in range(200):
        private = Ed25519PrivateKey.generate()
        pub = private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        msg = os.urandom(i % 40)
        sig = private.sign(msg)
        assert ed25519.verify(pub, msg, sig)
        other = Ed25519PrivateKey.generate().public_key().public_bytes(serialization.Encoding.Raw,
                                                                       serialization.PublicFormat.Raw)
        assert not ed25519.verify(other, msg, sig)


def test_rejects_malformed_input():
    pub, _, sig = (bytes.fromhex(x) for x in VECTORS[0])
    assert not ed25519.verify(pub[:31], b"", sig)
    assert not ed25519.verify(pub, b"", sig[:63])
    high_s = sig[:32] + (int.from_bytes(sig[32:], "little") + ed25519.L).to_bytes(32, "little")
    assert not ed25519.verify(pub, b"", high_s)  # non-canonical S
