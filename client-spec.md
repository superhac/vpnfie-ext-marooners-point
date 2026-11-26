# Marooners Point registry: client spec

How to read `registry.json` and decrypt its encrypted addon entries.

## 1. File structure

`registry.json` is UTF-8 JSON:

```json
{
  "schema_version": 1,
  "updated": "2026-10-12T23:56:44Z",
  "addons": [ <entry>, ... ]
}
```

- `schema_version`: integer, currently `1`. Refuse or warn on any value you don't support.
- `updated`: UTC timestamp in ISO-8601 format, ending in `Z`.
- `addons`: array of entries. `name` is unique within it.

## 2. Entry fields

| Field | Type | Encrypted when `encrypted` is true? | Notes |
|---|---|---|---|
| `name` | string | no | Unique ID. Also selects the decryption key (§4) |
| `description` | string | **yes** | |
| `version` | string | no | `MAJOR.MINOR.PATCH`, digits only. Compare numerically, not as strings |
| `os_support` | string[] | no | Values are `"Linux"`, `"Windows"`, `"Darwin"`, as returned by Python's `platform.system()` |
| `last_change_note` | string | **yes** | What changed in this version |
| `package_url` | string | **yes** | http(s) download URL ending in `.zip`, `.tar`, `.tar.gz` or `.tgz` |
| `author` | string | no | |
| `encrypted` | boolean | no | JSON `true` / `false` |
| `encrypted_sha256` | string | no | 64 lowercase hex chars when `encrypted` is `true`; empty string `""` when `false` |

When `encrypted` is `false`, all fields are plaintext and `encrypted_sha256` is `""`.

## 3. Encryption

Only `description`, `last_change_note` and `package_url` are encrypted, and each one separately.

| Parameter | Value |
|---|---|
| Algorithm | AES-128-GCM |
| Key | 16 bytes |
| Nonce | 12 bytes, random, different for each field |
| Auth tag | 16 bytes |
| Associated data (AAD) | none |
| Plaintext encoding | UTF-8 |

Each encrypted field's JSON value is a **standard base64 string (RFC 4648, with `=` padding)** of:

```
nonce (12 bytes) || ciphertext (same length as the plaintext) || tag (16 bytes)
```

To decrypt one field:
1. Base64-decode the string into `raw`.
2. Split it: `nonce = raw[0:12]`, `ciphertext_and_tag = raw[12:]`.
3. Decrypt with AES-128-GCM using the addon's key, that nonce and no AAD. The last 16 bytes of `ciphertext_and_tag` are the GCM tag.
4. UTF-8-decode the result.

Some libraries take the tag separately; for those, pass `tag = raw[-16:]` and `ciphertext = raw[12:-16]`. A failed tag check means a wrong key or corrupted data. Never use the output of a failed decryption.

Ciphertext changes every time the registry is rewritten, because the nonces are new each time. Don't use ciphertext to tell whether an entry changed. Compare `version` instead.

## 4. Keys

- **One key per addon.** Each addon has its own key, so a key for one addon can't decrypt another.
- **No key ID in the registry.** The client chooses the key by the entry's `name`.
- **Format:** 32 hex characters, which decode to 16 bytes. Strip surrounding whitespace before parsing. Key files from the maintainer end with a newline.
- **Delivery:** keys are given to clients separately and are never published with the registry. A client that has no key for an encrypted entry can still show `name`, `version`, `os_support` and `author`, but must treat the entry as unavailable to install.

## 5. Integrity hash: `encrypted_sha256`

```
encrypted_sha256 = lowercase_hex( SHA-256( UTF-8( description + last_change_note + package_url ) ) )
```

- The three **plaintext** values are joined in exactly that order, with no separator, no whitespace and no JSON encoding.
- After decrypting all three fields, recompute the hash and compare it to `encrypted_sha256`. If they differ, reject the entry.
- It applies only to encrypted entries. For `encrypted: false` the field is `""`. Don't try to verify it.

## 6. Client algorithm

```
for entry in registry.addons:
    if platform_os() not in entry.os_support: skip
    if entry.encrypted:
        key = lookup_key(entry.name)            # absent → not installable
        for f in [description, last_change_note, package_url]:
            entry[f] = aes128gcm_decrypt(key, entry[f])   # failure → reject entry
        if sha256_hex(description + last_change_note + package_url) != entry.encrypted_sha256:
            reject entry
    use entry
```

## 7. Python reference

```python
import base64, hashlib, platform
from cryptography.hazmat.primitives.ciphers.aead import AESGCM   # pip install cryptography

FIELDS = ("description", "last_change_note", "package_url")

def decrypt_entry(entry: dict, key_hex: str) -> dict:
    if not entry["encrypted"]:
        return entry
    aes = AESGCM(bytes.fromhex(key_hex.strip()))
    out = dict(entry)
    for f in FIELDS:
        raw = base64.b64decode(entry[f], validate=True)
        out[f] = aes.decrypt(raw[:12], raw[12:], None).decode("utf-8")  # raises InvalidTag on failure
    digest = hashlib.sha256("".join(out[f] for f in FIELDS).encode("utf-8")).hexdigest()
    if digest != entry["encrypted_sha256"]:
        raise ValueError(f"{entry['name']}: encrypted_sha256 mismatch")
    return out

def supported_here(entry: dict) -> bool:
    return platform.system() in entry["os_support"]

def version_key(v: str) -> tuple:
    return tuple(int(p) for p in v.split("."))
```

## 8. Test vector

These use a fixed key and fixed nonces so the result is reproducible. Real entries always use random nonces. A correct implementation must decrypt these exactly.

```
key (hex):  000102030405060708090a0b0c0d0e0f
```

```json
{
  "name": "Example",
  "description": "AQEBAQEBAQEBAQEBLM6sk62ZHXU0NRXEBOEpqoLP6zDYKbA81iQBOjo=",
  "version": "1.0.0",
  "os_support": ["Linux", "Windows", "Darwin"],
  "last_change_note": "AgICAgICAgICAgICgIVOsXlABtIGoUQKMh87gH64gfuyhVjqLTVfI7zbwg==",
  "package_url": "AwMDAwMDAwMDAwMDFIFk5xV0fL1oQgKeAwYv1pNZO5HjT/+6fb42oJIO8UhB7dpvHuZ7xBhUVDwxQbGStttS",
  "author": "example",
  "encrypted": true,
  "encrypted_sha256": "9e208bb0a931bbb0fcd9ba0ef6d954044139a23b261d63b57857add4ce531a91"
}
```

Expected plaintext:

| Field | Nonce (hex) | Plaintext |
|---|---|---|
| description | `010101010101010101010101` | `Example addon` |
| last_change_note | `020202020202020202020202` | `Initial release` |
| package_url | `030303030303030303030303` | `https://example.com/addon-1.0.0.zip` |

Hash input: `Example addonInitial releasehttps://example.com/addon-1.0.0.zip` → `9e208bb0a931bbb0fcd9ba0ef6d954044139a23b261d63b57857add4ce531a91`

Negative test: decrypting with key `000102030405060708090a0b0c0d0e0e` (last byte changed) must fail the GCM tag check.
