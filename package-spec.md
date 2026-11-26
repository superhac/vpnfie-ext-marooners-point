# Marooners Point: package spec

How to build an add-on package that VPinFE's Marooner's Point extension can install. For
the registry that lists packages, see `client-spec.md`.

## 1. The archive

- Format: `.zip`, `.tar`, `.tar.gz` or `.tgz`. The format is taken from the end of
  `package_url`.
- It must contain `install.py`, either at the root or inside a single top-level folder.
- No member may unpack outside the archive's own folder: no absolute paths, no `..`, and
  no links pointing out. An archive that breaks this rule is refused before anything runs.
- The registry has no package checksum yet. If an entry has a `sha256` field (64
  lowercase hex characters), the download is checked against it and refused if it differs.

## 2. How `install.py` is run

After unpacking into a temporary folder, VPinFE runs:

```
<python3> install.py
```

- The working directory is the folder holding `install.py`.
- It runs as the user who runs VPinFE.
- It is not run through a shell. The arguments are a list, so paths with spaces in them
  are safe.
- The time limit is 10 minutes.
- `<python3>` is VPinFE's own interpreter in a source install. In a frozen build it is
  `python3` or `python` from `PATH`.
- Use only the Python standard library. Nothing is installed for you.

The script is told where things are through these environment variables:

| Variable | Value |
|---|---|
| `MP_ADDON_ID` | The entry's `name` |
| `MP_ADDON_VERSION` | The entry's `version` |
| `MP_PACKAGE_DIR` | The unpacked package (also the working directory) |
| `MP_PLATFORM` | `linux`, `windows` or `macos` |
| `MP_ARCH` | `x64`, `arm64`, or whatever the machine reports |
| `MP_VPINFE_VERSION` | The VPinFE version doing the install |

## 3. Results

- Exit status `0` means success. VPinFE then records `name` at `version` as installed.
- Any other status is a failure. The last five lines of the script's output (stdout and
  stderr) are shown as the reason.
- Everything the script prints goes to VPinFE's log under `vpinfe.ext.marooners_point`.
- The temporary folder is deleted afterwards, so copy what you need out of it.

## 4. Example

```
hello_plugin-0.1.0.tar.gz
└── hello_plugin/
    ├── install.py
    └── files/
        └── ... the plugin's files
```

```python
import os
import shutil
import sys
from pathlib import Path


def plugins_dir() -> Path:
    # Finding the VPX plugins folder is the installer's job. Adjust for real VPX layouts.
    if os.environ.get("MP_PLATFORM") == "windows":
        return Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "VPinball" / "plugins"
    return Path.home() / ".local" / "share" / "vpinball" / "plugins"


def main() -> int:
    addon_id = os.environ["MP_ADDON_ID"]
    source = Path(os.environ["MP_PACKAGE_DIR"]) / "files"
    target = plugins_dir() / addon_id
    if not source.is_dir():
        print(f"package has no files/ folder at {source}", file=sys.stderr)
        return 1
    target.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, target, dirs_exist_ok=True)
    print(f"installed {addon_id} {os.environ['MP_ADDON_VERSION']} to {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```
