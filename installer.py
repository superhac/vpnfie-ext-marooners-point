"""Download one add-on, check it, unpack it, and run the installer it carries.

The package contract, which an add-on author builds to:

- The archive is `.zip`, `.tar`, `.tar.gz` or `.tgz`.
- It holds `install.py`, at its root or inside one top-level folder.
- `install.py` is run with a Python 3 interpreter, its working directory the unpacked
  package, and is told where things are through the environment:

    MP_ADDON_ID, MP_ADDON_VERSION   what is being installed
    MP_PACKAGE_DIR                  the unpacked package (also the working directory)
    MP_PLATFORM, MP_ARCH            e.g. linux / x64
    MP_VPINFE_VERSION               the host, for an installer that cares

- Exit status 0 is success. Anything else is a failure, and the last lines of what it
  printed are the reason shown.

The installer is somebody else's program running with this person's permissions. Where
the registry gives a sha256 it is what stands between a tampered archive and that, so a
download that does not match is never unpacked. Where it gives none, the download is only
as trustworthy as the registry and the host it names.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .catalog import Addon, Download, this_machine

INSTALLER_NAME = "install.py"
INSTALLER_TIMEOUT = 600
CHUNK = 1 << 16


class InstallError(RuntimeError):
    """One add-on did not install. `key` names the line under its row, `error.<key>`
    in this extension's words; `detail`, what the installer itself printed, shows on
    hover."""

    def __init__(self, key: str, detail: str = "") -> None:
        super().__init__(key)
        self.key, self.detail = key, detail


@dataclass
class Settings:
    host_version: str


def install(addon: Addon, settings: Settings, log) -> str:
    """Install one add-on. Answers the tail of what its installer printed."""
    download = addon.download_here()
    if download is None:
        raise InstallError("unavailable")
    with tempfile.TemporaryDirectory(prefix="marooners_point_") as work:
        work_dir = Path(work)
        archive = _download(download, work_dir, log)
        package = _unpack(archive, work_dir / "package")
        return _run(addon, package, settings, log)


def _download(download: Download, work_dir: Path, log) -> Path:
    name = download.url.rsplit("/", 1)[-1].split("?", 1)[0] or "package"
    target = work_dir / name
    digest = hashlib.sha256()
    log(f"Downloading {download.url}")
    with urllib.request.urlopen(download.url, timeout=60) as answer, \
            target.open("wb") as out:
        while chunk := answer.read(CHUNK):
            digest.update(chunk)
            out.write(chunk)
    # The registry gives no checksum for a plain package yet; one it gives is held to.
    if download.sha256 and digest.hexdigest() != download.sha256:
        raise InstallError("checksum")
    return target


def _unpack(archive: Path, into: Path) -> Path:
    """Unpack, refusing any member that would land outside `into`. Answers the folder
    holding `install.py`."""
    into.mkdir()
    lower = archive.name.lower()
    if lower.endswith(".zip"):
        with zipfile.ZipFile(archive) as zipped:
            root = into.resolve()
            for member in zipped.namelist():
                if not (into / member).resolve().is_relative_to(root):
                    raise InstallError("unsafe_archive")
            zipped.extractall(into)
    elif lower.endswith((".tar", ".tar.gz", ".tgz")):
        with tarfile.open(archive) as tarred:
            try:
                # The "data" filter refuses absolute paths, `..`, links out of the
                # folder and device files.
                tarred.extractall(into, filter="data")
            except tarfile.FilterError as exc:
                raise InstallError("unsafe_archive") from exc
    else:
        raise InstallError("unknown_archive")

    if (into / INSTALLER_NAME).is_file():
        return into
    children = [one for one in into.iterdir() if not one.name.startswith(".")]
    if len(children) == 1 and (children[0] / INSTALLER_NAME).is_file():
        return children[0]
    raise InstallError("no_installer")


def _run(addon: Addon, package: Path, settings: Settings, log) -> str:
    os_name, arch = this_machine()
    env = {**os.environ,
           "MP_ADDON_ID": addon.id, "MP_ADDON_VERSION": addon.version,
           "MP_PACKAGE_DIR": str(package),
           "MP_PLATFORM": os_name, "MP_ARCH": arch,
           "MP_VPINFE_VERSION": settings.host_version}
    # A list, never a shell string: a package path with a space in it stays one argument.
    command = [python_for(), INSTALLER_NAME]
    log(f"Running {' '.join(command)} in {package}")
    try:
        done = subprocess.run(command, cwd=package, env=env, capture_output=True,
                              text=True, timeout=INSTALLER_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        raise InstallError("installer_timeout") from exc
    output = (done.stdout or "") + (done.stderr or "")
    for line in output.splitlines():
        log(f"[{addon.id}] {line}")
    tail = "\n".join(output.strip().splitlines()[-5:])
    if done.returncode != 0:
        log(f"[{addon.id}] exit status {done.returncode}")
        raise InstallError("installer_failed", detail=tail)
    return tail


def python_for() -> str:
    """The interpreter an installer is run with.

    This one, from a source install; else whichever `python3` or `python` is on the
    PATH. A frozen build's `sys.executable` is VPinFE itself, which cannot run a script.
    """
    if not getattr(sys, "frozen", False):
        return sys.executable
    for name in ("python3", "python"):
        found = shutil.which(name)
        if found:
            return found
    raise InstallError("no_python")
