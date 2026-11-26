# Marooner's Point

An extension for [VPinFE](https://github.com/vpinfe/vpinfe) that finds plugins for Visual Pinball and installs them on this device.

It reads the add-ons listed in the [Marooner's Point registry](https://github.com/superhac/marooners-point), shows which ones you have and which have updates, and installs the one you pick.

## What it does

- Adds a **Marooner's Point** list under **Community** in the Manager. It shows every add-on in the registry with its author, version, description, last change and status: **Not installed**, **Installed**, **Update available**, **Not for this device** or **Encrypted**.
- **Get Add-Ons** downloads an add-on, unpacks it and runs the installer it carries. It also installs updates.
- **Add a Key** unlocks an encrypted add-on with the key its maintainer gave you.

## Install it

Copy this folder into VPinFE's `extensions` folder in your config directory as `marooners_point`. On Linux that is `~/.config/vpinfe/extensions/marooners_point`. Restart VPinFE. Because it isn't on the Extension List, VPinFE marks it **Unofficial** and asks you to trust it before it starts.

## Using it

1. Open **Community > Marooner's Point**.
2. Pick an add-on marked **Not installed** or **Update available**, and choose **Install** from its menu or from **Get Add-Ons** in the title menu.
3. The install runs as a job. When it finishes, the row shows **Installed**. If it fails, the row says why, and hovering shows the last lines the installer printed.

### Encrypted add-ons

Some add-ons are listed with their description and download hidden. You can see the name, version and author, but you need the add-on's key to install it.

1. Get the key from the add-on's maintainer. It is 32 hexadecimal characters, often sent as a `.key` file.
2. Choose **Unlock** on the row, or **Add a Key** from the title menu.
3. Paste the key, or pick the key file, and press **Unlock**. A key is kept only if it opens the entry and matches its checksum.

Each add-on has its own key, so one key never unlocks another add-on.

## What it asks for, and why

| Capability | Why |
|---|---|
| `ui:mount` | Draws the add-on list and the Get Add-Ons and Add a Key dialogs |
| `config:own` | Remembers which add-ons are installed, at which version, and the keys you added |
| `net:outbound` | Downloads the registry and the add-on packages |
| `proc:spawn` | Runs each package's `install.py`, which puts the plugin's files where Visual Pinball expects them |

**Installing an add-on runs its installer with your permissions.** Only install add-ons you trust. A download is checked against a SHA-256 only when the registry provides one.

## Common problems

- **"Not for this device"**: the add-on doesn't support this operating system.
- **"No Python 3 was found to run the installer"**: packaged VPinFE builds run installers with the `python3` or `python` on your `PATH`. Install Python 3.
- **"This key does not open that add-on"**: the key belongs to a different add-on, or the add-on was re-keyed. Ask its maintainer for the current key.
- **The list doesn't load**: the registry couldn't be reached. Check the network and try again.

## Where to ask

Open an [issue](https://github.com/superhac/vpnfie-ext-marooners-point/issues) in this repository.

## For add-on authors

- [package-spec.md](package-spec.md) explains how to build a package this extension can install: the archive layout, how `install.py` is run and the environment variables it gets.
- [client-spec.md](client-spec.md) describes the registry format and how encrypted entries are opened.

To get an add-on listed, contact the registry's maintainer.
