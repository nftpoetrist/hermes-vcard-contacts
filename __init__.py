"""vCard address books for Hermes: find contacts and see birthdays coming up, offline and read-only.

Configure ``plugins.entries.vcard-contacts.settings.paths`` with .vcf files or folders holding them (see
README.md). The plugin registers two fixed tools, offered to the model only while a path is configured.
Everything is read locally with the standard library; nothing is written and nothing goes over the network.
"""
from __future__ import annotations

import datetime as dt
import json
import logging

from . import contacts, schemas, vcard

logger = logging.getLogger(__name__)

TOOLSET = "vcard_contacts"
MAX_ARGUMENT_CHARS = 200


class _BadArgument(ValueError):
    pass


def _text(args: dict, keys: tuple[str, ...]) -> dict[str, str]:
    out = {}
    for key in keys:
        value = args.get(key)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        if not isinstance(value, str) or len(value) > MAX_ARGUMENT_CHARS:
            raise _BadArgument(f"{key} must be text of at most {MAX_ARGUMENT_CHARS} characters")
        out[key] = value.strip()
    if "phone" in out and len(vcard.digits(out["phone"])) < 3:
        raise _BadArgument("phone must have at least 3 digits")
    return out


def _number(args: dict, key: str, default: int, low: int, high: int) -> int:
    value = args.get(key)
    if value is None:
        return default
    if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
        raise _BadArgument(f"{key} must be an integer from {low} to {high}")
    return value


def register(ctx):
    def paths():
        return contacts.configured_paths(ctx.get_config("paths", default=[]))

    def common(args):
        chosen = paths()
        if not chosen:
            raise contacts.SettingsError("no paths are configured (plugins.entries.vcard-contacts.settings.paths)")
        wanted = _text(args, ("file",))
        page = _number(args, "limit", 20, 1, 100), _number(args, "offset", 0, 0, 1_000_000)
        return contacts.AddressBook(chosen, wanted.get("file")), page

    def search(args):
        details = args.get("details")
        if details not in (None, True, False):
            raise _BadArgument("details must be true or false")
        wanted = _text(args, ("name", "email", "phone", "organization", "place", "category", "text"))
        book, page = common(args)
        return contacts.search(book, wanted, bool(details), *page)

    def birthdays(args):
        start = args.get("from")
        if start is None or start == "":
            day = dt.date.today()
        else:
            try:
                if not isinstance(start, str) or len(start) != 10:
                    raise ValueError
                day = dt.date.fromisoformat(start)
            except ValueError:
                raise _BadArgument("from must be a date like 2026-12-23") from None
        days = _number(args, "days", 30, 1, 366)
        kinds = args.get("kinds")
        if kinds in (None, []):
            kinds = list(contacts.KINDS)
        if not isinstance(kinds, list) or not all(kind in contacts.KINDS for kind in kinds):
            raise _BadArgument("kinds must be a list of: " + ", ".join(contacts.KINDS))
        book, page = common(args)
        return contacts.birthdays(book, day, days, set(kinds), *page)

    def handler(name, work):
        def handle(args: dict, **kwargs) -> str:
            try:
                result = work(args or {})
            except (_BadArgument, contacts.SettingsError, contacts.LookupFailed) as exc:
                result = {"error": str(exc)}
            except Exception as exc:
                logger.warning("%s failed: %s", name, exc)
                result = {"error": f"{name} failed: {exc}"}
            return json.dumps(result, ensure_ascii=False)
        return handle

    def available() -> bool:
        try:
            return bool(paths())
        except contacts.SettingsError:
            return False

    for name, schema, work, description in (
        ("contact_search", schemas.CONTACT_SEARCH, search, "Find contacts in vCard address books"),
        ("contact_birthdays", schemas.CONTACT_BIRTHDAYS, birthdays, "Birthdays and anniversaries coming up"),
    ):
        ctx.register_tool(name=name, toolset=TOOLSET, schema=schema, handler=handler(name, work),
                          check_fn=available, description=description)
