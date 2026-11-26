"""The list of add-ons the registry offers, read and checked.

`client-spec.md` beside this file is the format. In short, one JSON document:

    {
      "schema_version": 1,
      "updated": "2026-10-13T00:01:35Z",
      "addons": [
        {
          "name": "Test-Candy",
          "description": "One line about it",
          "version": "1.0.0",
          "os_support": ["Linux", "Windows", "Darwin"],
          "last_change_note": "Initial release",
          "package_url": "https://example.com/candy.zip",
          "author": "superhac",
          "encrypted": false,
          "encrypted_sha256": ""
        }
      ]
    }

`name` is the add-on's identity: what is recorded as installed, what an update is matched
by, and what picks an encrypted entry's key. `version` is `MAJOR.MINOR.PATCH`, compared
as numbers. `os_support` uses Python's `platform.system()` names; empty means every one.

An encrypted entry carries `description`, `last_change_note` and `package_url` sealed
(`sealed.py`). It is listed by name until `unlock` opens it with the add-on's key; an
entry whose key does not open it, or whose hash does not match, is refused.

An add-on with no package for this machine is still listed, said to be unavailable here,
rather than left out: somebody reading the list on a cabinet should not wonder where it
went.
"""

from __future__ import annotations

import dataclasses
import json
import platform
import re
import sys
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass, field

from . import sealed as sealing

SCHEMA_VERSION = 1
NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")
ARCHIVE_SUFFIXES = (".zip", ".tar", ".tar.gz", ".tgz")

_PLATFORMS = {"linux": "linux", "win32": "windows", "darwin": "macos"}
_ARCHES = {"x86_64": "x64", "amd64": "x64", "aarch64": "arm64", "arm64": "arm64"}
# What `os_support` says, as `platform.system()` spells it, to what this extension says.
_OS_SUPPORT = {"linux": "linux", "windows": "windows", "darwin": "macos"}


def this_machine() -> tuple[str, str]:
    """(`linux` | `windows` | `macos`, `x64` | `arm64` | whatever the machine says)."""
    machine = platform.machine().lower()
    return _PLATFORMS.get(sys.platform, sys.platform), _ARCHES.get(machine, machine)


def version_key(version: str) -> tuple[int, ...]:
    """`1.10.0` after `1.9.0`. A version that is not digits and dots sorts first, so it
    never reads as newer than a real one."""
    try:
        return tuple(int(part) for part in str(version).strip().split("."))
    except ValueError:
        return ()


@dataclass(frozen=True)
class Download:
    url: str
    # Empty where the registry gives none, which it does not yet for a package.
    sha256: str = ""


@dataclass(frozen=True)
class Addon:
    id: str
    name: str
    version: str
    author: str = ""
    description: str = ""
    change_note: str = ""
    platforms: tuple[str, ...] = ()
    # Still sealed: no key, or a key that did not open it.
    encrypted: bool = False
    # Opened with its key, so its words and package are the maintainer's.
    unlocked: bool = False
    # Why an entry was refused, `error.<refused>` in this extension's words; empty for
    # one that was not.
    refused: str = ""
    package: Download | None = None
    sealed: Mapping[str, str] = field(default_factory=dict)
    encrypted_sha256: str = ""

    def runs_here(self) -> bool:
        return not self.platforms or this_machine()[0] in self.platforms

    def download_here(self) -> Download | None:
        """What to download on this machine, or None: not for it, still sealed,
        refused, or no usable package URL."""
        if self.encrypted or self.refused or not self.runs_here():
            return None
        return self.package


def fetch(url: str, timeout: float = 15) -> list[Addon]:
    """Every add-on the registry at `url` lists, still sealed. Raises urllib's errors as
    they are, so the caller can word them with `ctx.why`, and `ValueError` for a
    document that is not a registry."""
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as answer:
        raw = json.load(answer)
    return parse(raw)


def parse(raw: object) -> list[Addon]:
    if not isinstance(raw, dict):
        raise ValueError(type(raw).__name__)
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise ValueError(f"schema_version={raw.get('schema_version')!r}")
    found: dict[str, Addon] = {}
    for one in raw.get("addons") or []:
        addon = _addon(one)
        # A broken entry costs itself, not the registry.
        if addon is not None and addon.id not in found:
            found[addon.id] = addon
    return sorted(found.values(), key=lambda one: one.name.lower())


def unlock(addons: list[Addon], keys: Mapping[str, str]) -> list[Addon]:
    """Each encrypted add-on opened with its key from `keys`, by name. One with no key
    stays sealed; one its key does not open is refused, with why."""
    return [unlock_one(one, keys[one.id]) if one.encrypted and one.id in keys else one
            for one in addons]


def unlock_one(addon: Addon, key_text: str) -> Addon:
    try:
        opened = sealing.open_fields(addon.sealed, addon.encrypted_sha256,
                                     sealing.parse_key(key_text))
    except sealing.SealError as exc:
        return dataclasses.replace(addon, refused=exc.key)
    return dataclasses.replace(
        addon, encrypted=False, unlocked=True,
        description=opened["description"].strip(),
        change_note=opened["last_change_note"].strip(),
        package=_package(opened["package_url"], None))


def _addon(raw: object) -> Addon | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    version = str(raw.get("version") or "").strip()
    if not (NAME_PATTERN.match(name) and version):
        return None
    encrypted = raw.get("encrypted") is True
    expected = str(raw.get("encrypted_sha256") or "").strip().lower()
    if encrypted and not SHA256_PATTERN.match(expected):
        return None
    platforms = tuple(sorted({_OS_SUPPORT[key] for key in
                              (str(one).strip().lower() for one in raw.get("os_support") or [])
                              if key in _OS_SUPPORT}))
    common = {"id": name, "name": name, "version": version, "platforms": platforms,
              "author": str(raw.get("author") or "").strip()}
    if encrypted:
        return Addon(**common, encrypted=True, encrypted_sha256=expected,
                     sealed={one: str(raw.get(one) or "") for one in sealing.FIELDS})
    return Addon(**common,
                 description=str(raw.get("description") or "").strip(),
                 change_note=str(raw.get("last_change_note") or "").strip(),
                 package=_package(raw.get("package_url"), raw.get("sha256")))


def _package(url: object, sha256: object) -> Download | None:
    found = str(url or "").strip()
    if not (found.startswith(("https://", "http://"))
            and found.lower().split("?", 1)[0].endswith(ARCHIVE_SUFFIXES)):
        return None
    # A package checksum, for when the registry starts carrying one as `sha256`.
    checksum = str(sha256 or "").strip().lower()
    return Download(found, checksum if SHA256_PATTERN.match(checksum) else "")
