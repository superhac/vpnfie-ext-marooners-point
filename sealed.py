"""Opening an encrypted registry entry, as `client-spec.md` says.

Three fields are sealed separately with AES-128-GCM: `description`, `last_change_note`
and `package_url`. Each is standard base64 of `nonce(12) || ciphertext || tag(16)`, with
no associated data. The key is the add-on's own, 32 hex characters, chosen by the entry's
`name`. Once all three are open, `encrypted_sha256` - SHA-256 of the three plaintexts
joined in that order - has to match. That match is what proves the key: a key that
opens all three fields but does not give back that hash is the wrong key.

Decryption is `aesgcm.py`, pure Python, so this needs no package installed.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re

from . import aesgcm

FIELDS = ("description", "last_change_note", "package_url")
KEY_PATTERN = re.compile(r"^[0-9a-fA-F]{32}$")
NONCE_BYTES = 12
TAG_BYTES = 16


class SealError(ValueError):
    """An entry could not be opened. `key` names why, `error.<key>` in this
    extension's words."""

    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def parse_key(text: str) -> bytes:
    """A key as the maintainer hands it over: 32 hex characters, whitespace around it
    (a key file ends with a newline) ignored."""
    found = str(text or "").strip()
    if not KEY_PATTERN.match(found):
        raise SealError("key_format")
    return bytes.fromhex(found)


def open_fields(sealed: dict[str, str], expected_sha256: str, key: bytes) -> dict[str, str]:
    """The three fields in plaintext. Raises `SealError` for a wrong key, a damaged
    field or a hash that does not match - never answers with a half-opened entry."""
    opened = {}
    for name in FIELDS:
        try:
            raw = base64.b64decode(sealed.get(name) or "", validate=True)
        except (binascii.Error, ValueError) as exc:
            raise SealError("sealed_damaged") from exc
        if len(raw) < NONCE_BYTES + TAG_BYTES:
            raise SealError("sealed_damaged")
        try:
            plain = aesgcm.decrypt(key, raw[:NONCE_BYTES], raw[NONCE_BYTES:])
        except aesgcm.InvalidTag as exc:
            raise SealError("wrong_key") from exc
        try:
            opened[name] = plain.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise SealError("sealed_damaged") from exc

    digest = hashlib.sha256("".join(opened[name] for name in FIELDS)
                            .encode("utf-8")).hexdigest()
    if digest != str(expected_sha256 or "").strip().lower():
        raise SealError("wrong_key")
    return opened
