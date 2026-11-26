"""Marooner's Point: an add-on store for Visual Pinball plugins.

The registry lists the add-ons on offer (`catalog.py`). Its Community list shows them, with
whether each is installed, has an update, or is encrypted. Two actions do the rest, drawn
by core on this extension's page: Get Add-Ons installs one, and Add a Key unlocks an
encrypted one. Everything here is the extension contract as core offers it: this extension
hands core functions and dialogs, and core serves them.

An install runs as a job: the archive is downloaded, checked against a sha256 where the
registry gives one, unpacked, and the `install.py` it carries is run to put its files where
they belong (`installer.py`, `package-spec.md`). What was installed, and at which version,
is kept in this extension's own store so the list can say what has an update.

An encrypted entry is opened with the add-on's own key (`sealed.py`, `client-spec.md`).
Keys are handed out by the maintainer, never published with the registry. A key is kept
only when it opens all three fields and they give back the entry's `encrypted_sha256`.

A draft. Not yet: uninstall, a registry signature, per-add-on VPX version checks.
"""

from __future__ import annotations

import json
import urllib.error
from typing import Any

from common.extensions.contract import Unavailable

from . import catalog, installer

# What is installed, as {id: version}, and add-on keys, as {name: 32 hex}: JSON, each in
# one value of this extension's own store.
INSTALLED_KEY = "installed"
KEYS_KEY = "keys"

REGISTRY_URL = ("https://raw.githubusercontent.com/superhac/marooners-point/"
                "refs/heads/master/registry.json")

LIST_KEY = "addons"
LIST_ICON = "download"
JOB_KIND = "install"
ADDON_FIELD, KEY_FIELD, KEY_FILE_FIELD = "addon", "key", "key_file"

NEW, INSTALLED, UPDATE = "new", "installed", "update"
UNAVAILABLE, LOCKED, REFUSED = "unavailable", "locked", "refused"

# How each status is drawn: a tier is the Manager's own colour, an icon a Material icon,
# and None a plain word. Its word is `list.addons.column.status.state.<value>`.
STATUS_LOOKS: dict[str, dict | None] = {
    NEW: None,
    INSTALLED: {"tier": "on"},
    UPDATE: {"tier": "warn"},
    UNAVAILABLE: {"tier": "off"},
    LOCKED: {"icon": "lock"},
    REFUSED: {"tier": "bad"},
}

# What an encrypted entry's About and Last Change hold in place of words it cannot show.
# Those two are state columns for this one state: core draws any other value as the plain
# text it is, and this one as the lock, with `...state.locked.why` as its tooltip.
SEALED = "locked"
SEALED_LOOKS: dict[str, dict | None] = {SEALED: {"icon": "lock"}}

COLUMNS = [
    {"field": "name", "under": ["author", "version"]},
    {"field": "description", "kind": "state", "states": SEALED_LOOKS},
    {"field": "change_note", "kind": "state", "states": SEALED_LOOKS},
    {"field": "status", "kind": "state", "states": STATUS_LOOKS},
]

# Row fields the verbs are offered on, true or false. Not columns: core reads them for
# `needs`, and a person sees the verb dimmed on a row where its field is false.
LOCKED_FIELD, INSTALLABLE_FIELD = "locked", "installable"

# What a row can be done to, in its right-click menu and the selection bar. Each opens the
# dialog its title-menu act opens, already pointed at the row.
VERBS = [
    {"key": "unlock", "action": "add_key", "needs": LOCKED_FIELD, "one": True},
    {"key": "install", "action": "install", "needs": INSTALLABLE_FIELD, "one": True},
]

# The title menu: the same two dialogs, for no row in particular.
ACTS = {"install": {"action": "install"}, "add_key": {"action": "add_key"}}



def register(ctx: Any) -> None:
    def installed() -> dict[str, str]:
        try:
            return dict(json.loads(ctx.config.get(INSTALLED_KEY, "") or "{}"))
        except ValueError:
            return {}

    def keys() -> dict[str, str]:
        try:
            return dict(json.loads(ctx.config.get(KEYS_KEY, "") or "{}"))
        except ValueError:
            return {}

    def keep_key(name: str, key_text: str) -> None:
        held = keys()
        held[name] = key_text.strip().lower()
        ctx.config.set(KEYS_KEY, json.dumps(held, sort_keys=True))

    def remember(addon: catalog.Addon) -> None:
        held = installed()
        held[addon.id] = addon.version
        ctx.config.set(INSTALLED_KEY, json.dumps(held, sort_keys=True))

    def status_of(addon: catalog.Addon, held: dict[str, str]) -> str:
        if addon.refused:
            return REFUSED
        if addon.encrypted:
            return LOCKED
        if addon.download_here() is None:
            return UNAVAILABLE
        if addon.id not in held:
            return NEW
        newer = catalog.version_key(addon.version) > catalog.version_key(held[addon.id])
        return UPDATE if newer else INSTALLED

    def read_catalog() -> list[catalog.Addon]:
        """The registry, each entry with a key opened."""
        opened = catalog.unlock(read_sealed(), keys())
        for one in opened:
            if one.refused:
                ctx.logger.warning("Refused %s: %s", one.id, one.refused)
        return opened

    def read_sealed() -> list[catalog.Addon]:
        """The registry as published. A registry that cannot be reached or read raises
        `Unavailable`, which core shows as the service's failure, with the line given."""
        url = REGISTRY_URL
        try:
            return catalog.fetch(url)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise Unavailable(ctx.why(exc, at=url)) from exc
        except ValueError as exc:
            ctx.logger.warning("Registry at %s is not one: %s", url, exc)
            raise Unavailable(ctx.t("error.registry_unreadable")) from exc

    # -- the Community list --------------------------------------------------

    def rows() -> list[dict]:
        held = installed()
        found = []
        for one in read_catalog():
            status = status_of(one, held)
            sealed = status in (LOCKED, REFUSED)
            found.append({
                "id": one.id, "name": one.name, "author": one.author,
                "version": one.version,
                "description": SEALED if sealed else one.description,
                "change_note": SEALED if sealed else one.change_note,
                "status": status,
                LOCKED_FIELD: sealed,
                INSTALLABLE_FIELD: status in (NEW, UPDATE),
            })
        return found

    def status() -> str:
        """The line over the list."""
        held = installed()
        statuses = [status_of(one, held) for one in read_catalog()]
        # Out of every add-on the list shows, encrypted and not-for-here ones included,
        # so the count matches the rows below it.
        locked = sum(1 for one in statuses if one in (LOCKED, REFUSED))
        said = [ctx.t("about.installed", count=len(statuses),
                      installed=sum(1 for one in statuses if one in (INSTALLED, UPDATE)))]
        if locked:
            said.append(ctx.t("about.locked", count=locked))
        return " · ".join(said)

    # -- Get Add-Ons ---------------------------------------------------------

    def installable() -> list[catalog.Addon]:
        held = installed()
        return [one for one in read_catalog() if status_of(one, held) in (NEW, UPDATE)]

    def row_of(values: dict) -> str:
        """The add-on a verb opened the dialog over, or "" for one opened from the title
        menu. Only ever one: both verbs are `one`."""
        picked = values.get("rows") or []
        return str(picked[0]) if picked else ""

    def install_step(errors: dict | None = None, row: str = "") -> dict:
        """With `row`, the step for that add-on alone: no choosing, only Install."""
        offered = installable()
        if row:
            addon = next((one for one in offered if one.id == row), None)
            step = {
                "step": "install",
                "title": ctx.t("install.title_one", name=addon.name if addon else row),
                "help": ctx.t("install.help_one"),
                "notes": [ctx.t("install.unverified"), ctx.t("install.runs_code")],
                "confirm": ctx.t("install.confirm"),
            }
            if addon is None:
                step.update(ready=False, reason=ctx.t("error.unavailable"))
            elif errors:
                step.update(ready=False, reason=next(iter(errors.values())))
            return step
        choices = [[one.id, f"{one.name} {one.version}", one.description or one.change_note]
                   for one in offered]
        # A `confirm` with no `summary`: pressing it installs, with nothing to show first.
        step = {
            "step": "install",
            "title": ctx.t("install.title"),
            "help": ctx.t("install.help"),
            "fields": [{"key": ADDON_FIELD, "type": "select",
                        "label": ctx.t("install.addon.label"),
                        "value": choices[0][0], "choices": choices}] if choices else [],
            "notes": [ctx.t("install.unverified"), ctx.t("install.runs_code")],
            "confirm": ctx.t("install.confirm"),
        }
        if errors:
            step["errors"] = errors
        if not choices:
            step.update(ready=False, reason=ctx.t("install.nothing"))
        return step

    def start_install(addon: catalog.Addon) -> dict:
        settings = installer.Settings(host_version=str(getattr(ctx, "host_version", "") or ""))

        def work(job: Any) -> dict:
            job.progress(0, 1, addon.name)
            try:
                said = installer.install(addon, settings, job.log)
            except installer.InstallError as exc:
                text = ctx.t(f"error.{exc.key}")
                row = {"name": addon.name,
                       "error": {"text": text, "detail": exc.detail} if exc.detail else text}
            except Exception as exc:  # a network or disk failure
                ctx.logger.exception("Installing %s failed", addon.id)
                row = {"name": addon.name, "error": {"text": ctx.t("error.install_failed"),
                                                     "detail": ctx.why(exc)}}
            else:
                remember(addon)
                row = {"name": addon.name, "version": addon.version, "output": said}
            job.progress(1, 1, "")
            job.problems = 1 if row.get("error") else 0
            job.detail = (ctx.t("job.failed", name=addon.name, version=addon.version)
                          if job.problems else
                          ctx.t("job.installed", name=addon.name, version=addon.version))
            return {"rows": [row]}

        job = ctx.jobs.submit(JOB_KIND, work, keep_result=True)
        return {"job_id": job.id}

    class GetAddOns:
        """One step: choose an add-on, press Install, and it installs as a job. Opened
        from a row's Install, the add-on is that row's and there is nothing to choose."""

        def ask(self, step: str, rows: list[str] = ()) -> dict:
            return install_step(row=str(rows[0]) if rows else "")

        def check(self, values: dict) -> dict:
            return install_step(row=row_of(values))

        def run(self, values: dict) -> dict:
            row = row_of(values)
            wanted = row or str(values.get(ADDON_FIELD) or "")
            addon = next((one for one in installable() if one.id == wanted), None)
            if addon is None:
                return install_step({ADDON_FIELD: ctx.t("error.unavailable")}, row=row)
            return start_install(addon)

    # -- Add a Key -----------------------------------------------------------

    def locked_ones() -> list[catalog.Addon]:
        """Encrypted entries this install cannot open: no key, or a key that no longer
        opens them."""
        return [one for one in catalog.unlock(read_sealed(), keys())
                if one.encrypted or one.refused]

    def key_step(values: dict | None = None, errors: dict | None = None,
                 row: str = "") -> dict:
        """With `row`, the step for that add-on alone: only the key, and its name in the
        title."""
        values = values or {}
        locked = locked_ones()
        choices = [[one.id, one.name,
                    ctx.t("list.addons.column.status.state.refused") if one.refused else ""]
                   for one in locked]
        if row:
            addon = next((one for one in locked if one.id == row), None)
            choices = [[row, addon.name, ""]] if addon else []
        pick = [] if row else [
            {"key": ADDON_FIELD, "type": "select", "label": ctx.t("keys.addon.label"),
             "value": values.get(ADDON_FIELD) or (choices[0][0] if choices else ""),
             "choices": choices}]
        # A `confirm` with no `summary`: pressing it keeps the key, and a key that does
        # not open the entry comes back as this step, with the reason under its field.
        step = {
            "step": "key",
            "title": (ctx.t("keys.title_one", name=choices[0][1]) if row and choices
                      else ctx.t("keys.title")),
            "help": ctx.t("keys.help_one") if row else ctx.t("keys.help"),
            "fields": [
                *pick,
                {"key": KEY_FIELD, "type": "string", "label": ctx.t("keys.key.label"),
                 "help": ctx.t("keys.key.help"), "value": values.get(KEY_FIELD) or ""},
                {"key": KEY_FILE_FIELD, "type": "path", "wants": "file",
                 "label": ctx.t("keys.key_file.label"),
                 "help": ctx.t("keys.key_file.help"),
                 "value": values.get(KEY_FILE_FIELD) or ""},
            ] if choices else [],
            "confirm": ctx.t("keys.confirm"),
        }
        if errors:
            # The add-on field is not drawn for a row, so an error about it is the reason.
            if row and ADDON_FIELD in errors:
                step.update(ready=False, reason=errors.pop(ADDON_FIELD))
            if errors:
                step["errors"] = errors
        if not choices:
            step.update(fields=[], ready=False,
                        reason=ctx.t("keys.row_open") if row else ctx.t("keys.nothing"))
        return step

    def key_text(values: dict) -> str:
        """What was pasted, else what the key file holds."""
        typed = str(values.get(KEY_FIELD) or "").strip()
        if typed:
            return typed
        path = str(values.get(KEY_FILE_FIELD) or "").strip()
        if not path:
            return ""
        with open(path, encoding="utf-8") as found:
            return found.read(256).strip()

    def given(values: dict) -> bool:
        return any(str(values.get(one) or "").strip() for one in (KEY_FIELD, KEY_FILE_FIELD))

    def tried(values: dict) -> tuple[catalog.Addon | None, str, dict]:
        """(the entry opened, the key, {}) or (None, "", errors by field). A key counts
        only when the three fields it opens give back `encrypted_sha256`."""
        wanted = row_of(values) or str(values.get(ADDON_FIELD) or "")
        addon = next((one for one in read_sealed() if one.id == wanted and one.encrypted),
                     None)
        if addon is None:
            return None, "", {ADDON_FIELD: ctx.t("keys.not_encrypted")}
        try:
            text = key_text(values)
        except OSError as exc:
            return None, "", {KEY_FILE_FIELD: ctx.why(
                exc, at=str(values.get(KEY_FILE_FIELD) or ""))}
        if not text:
            return None, "", {KEY_FIELD: ctx.t("keys.say_key")}
        opened = catalog.unlock_one(addon, text)
        if opened.refused:
            where = KEY_FIELD if str(values.get(KEY_FIELD) or "").strip() else KEY_FILE_FIELD
            return None, "", {where: ctx.t(f"error.{opened.refused}")}
        return opened, text, {}

    class AddAKey:
        """One step: choose the add-on, paste its key or pick its key file, press Unlock.
        Opened from a row's Unlock, the add-on is that row's and only the key is asked."""

        def ask(self, step: str, rows: list[str] = ()) -> dict:
            return key_step(row=str(rows[0]) if rows else "")

        def check(self, values: dict) -> dict:
            """Asked as values change: nothing typed yet holds Unlock without scolding, and
            a key that does not open its entry says why under its field."""
            row = row_of(values)
            if not given(values):
                step = key_step(values, row=row)
                if step.get("fields"):
                    step.update(ready=False, reason=ctx.t("keys.say_key"))
                return step
            return key_step(values, tried(values)[2], row=row)

        def run(self, values: dict) -> dict:
            opened, text, errors = tried(values)
            if opened is None:
                return key_step(values, errors, row=row_of(values))
            keep_key(opened.id, text)
            ctx.logger.info("Key kept for %s", opened.id)
            return {"message": ctx.t("keys.kept", name=opened.name)}

    # -- wiring --------------------------------------------------------------

    ctx.ui.action("install", GetAddOns())
    ctx.ui.action("add_key", AddAKey())
    ctx.ui.list(LIST_KEY, rows, area="community", title=ctx.manifest.display_name,
                icon=LIST_ICON, columns=COLUMNS, status=status, verbs=VERBS, acts=ACTS)
    ctx.logger.info("Registry: %s", REGISTRY_URL)
