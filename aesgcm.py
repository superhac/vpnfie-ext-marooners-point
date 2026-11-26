"""AES-128-GCM decryption in pure Python, so opening a registry entry needs no package.

Decrypt only, 96-bit nonce, no associated data - exactly what `client-spec.md` uses and
nothing more. Slow, which does not matter for a few short fields. Follows FIPS-197 for the
block cipher and NIST SP 800-38D for GCM. The test vector in `client-spec.md` section 8
is the check that it does.
"""

from __future__ import annotations

import hmac


class InvalidTag(ValueError):
    """The tag did not match: a wrong key or damaged data. Nothing was answered."""


def _sbox() -> list[int]:
    box, p, q = [0x63] * 256, 1, 1
    while True:
        p ^= ((p << 1) ^ (0x1B if p & 0x80 else 0)) & 0xFF      # p *= 3
        q ^= q << 1
        q ^= q << 2
        q ^= q << 4
        q &= 0xFF
        if q & 0x80:
            q ^= 0x09                                             # q /= 3
        rot = lambda v, n: ((v << n) | (v >> (8 - n))) & 0xFF     # noqa: E731
        box[p] = q ^ rot(q, 1) ^ rot(q, 2) ^ rot(q, 3) ^ rot(q, 4) ^ 0x63
        if p == 1:
            return box


SBOX = _sbox()


def _xtime(b: int) -> int:
    return ((b << 1) ^ 0x1B) & 0xFF if b & 0x80 else b << 1


def _expand(key: bytes) -> list[list[int]]:
    words = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        word = list(words[i - 1])
        if i % 4 == 0:
            word = [SBOX[b] for b in word[1:] + word[:1]]
            word[0] ^= rcon
            rcon = _xtime(rcon)
        words.append([a ^ b for a, b in zip(words[i - 4], word)])
    return [sum(words[r * 4:r * 4 + 4], []) for r in range(11)]


def _encrypt_block(keys: list[list[int]], block: bytes) -> bytes:
    s = [a ^ b for a, b in zip(block, keys[0])]
    for rnd in range(1, 11):
        s = [SBOX[b] for b in s]
        # Column-major: byte r + 4c is row r, column c. Row r shifts left by r.
        s = [s[r + 4 * ((c + r) % 4)] for c in range(4) for r in range(4)]
        if rnd < 10:
            mixed = []
            for c in range(4):
                a = s[4 * c:4 * c + 4]
                t = a[0] ^ a[1] ^ a[2] ^ a[3]
                mixed += [a[i] ^ t ^ _xtime(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
            s = mixed
        s = [a ^ b for a, b in zip(s, keys[rnd])]
    return bytes(s)


def _gmul(x: int, y: int) -> int:
    z = 0
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= y
        y = (y >> 1) ^ (0xE1 << 120) if y & 1 else y >> 1
    return z


def decrypt(key: bytes, nonce: bytes, data: bytes) -> bytes:
    """`data` is ciphertext followed by its 16-byte tag. Raises `InvalidTag`."""
    if len(key) != 16 or len(nonce) != 12 or len(data) < 16:
        raise InvalidTag()
    keys = _expand(key)
    ciphertext, tag = data[:-16], data[-16:]
    h = int.from_bytes(_encrypt_block(keys, bytes(16)), "big")

    ghash = 0
    padded = ciphertext + bytes(-len(ciphertext) % 16)
    for i in range(0, len(padded), 16):
        ghash = _gmul(ghash ^ int.from_bytes(padded[i:i + 16], "big"), h)
    ghash = _gmul(ghash ^ (len(ciphertext) * 8), h)          # len(A)=0 || len(C) in bits

    j0 = nonce + b"\x00\x00\x00\x01"
    expected = (int.from_bytes(_encrypt_block(keys, j0), "big") ^ ghash).to_bytes(16, "big")
    if not hmac.compare_digest(expected, tag):
        raise InvalidTag()

    out = bytearray()
    for n, i in enumerate(range(0, len(ciphertext), 16), start=2):
        stream = _encrypt_block(keys, nonce + n.to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(ciphertext[i:i + 16], stream))
    return bytes(out)
