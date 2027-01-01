"""vCard address books for Hermes: find contacts and see birthdays coming up, offline and read-only.

Configure ``plugins.entries.vcard-contacts.settings.paths`` with .vcf files or folders holding them (see
README.md). The plugin declares two fixed tools, offered to the model only while a path is configured.
Everything is read locally with the standard library; nothing is written and nothing goes over the network.
"""
from __future__ import annotations

import datetime as dt
import functools
import logging

from hermes_sdk import Plugin, Services, ToolCall, ToolError

from . import contacts, schemas, vcard

logger = logging.getLogger(__name__)
plugin = Plugin()

TOOLSET = "vcard_contacts"


class _BadArgument(ValueError):
    pass


def _paths(services: Services):
    return contacts.configured_paths(services.settings.get("paths", []))


def _configured(services: Services) -> bool:
    try:
        return bool(_paths(services))
    except contacts.SettingsError:
        return False


def _book(services: Services, file: str | None) -> contacts.AddressBook:
    chosen = _paths(services)
    if not chosen:
        raise contacts.SettingsError("no paths are configured (plugins.entries.vcard-contacts.settings.paths)")
    return contacts.AddressBook(chosen, file)


def _day(value: str | None) -> dt.date:
    if value is None:
        return dt.date.today()
    try:
        if len(value) != 10:
            raise ValueError
        return dt.date.fromisoformat(value)
    except ValueError:
        raise _BadArgument("from must be a date like 2026-12-23") from None


def _tool(summary: str):
    """Declare a tool that answers with what went wrong instead of raising it."""
    def declare(work):
        @functools.wraps(work)
        def answer(ctx, args):
            try:
                return work(ctx, args)
            except (_BadArgument, contacts.SettingsError, contacts.LookupFailed) as exc:
                return ToolError(str(exc))
            except Exception as exc:
                logger.warning("%s failed: %s", work.__name__, exc)
                return ToolError(f"{work.__name__} failed: {exc}")
        return plugin.tool(answer, available=_configured, toolset=TOOLSET, summary=summary)
    return declare


@_tool("Find contacts in vCard address books")
def contact_search(ctx: ToolCall, args: schemas.Search) -> dict:
    """Find people and organizations in the user's address book (vCard .vcf files exported from Apple Contacts, Google
    Contacts, Outlook, Android, Thunderbird, Nextcloud and others), by name: their e-mail addresses, phone numbers,
    postal addresses, organization, birthday and notes. All filters given must match; words match regardless of case
    and accents.
    """
    if args.phone and len(vcard.digits(args.phone)) < 3:
        raise _BadArgument("phone must have at least 3 digits")
    wanted = args.model_dump(exclude={"details", "file", "limit", "offset"}, exclude_none=True)
    return contacts.search(_book(ctx.services, args.file), wanted, args.details, args.limit, args.offset)


@_tool("Birthdays and anniversaries coming up")
def contact_birthdays(ctx: ToolCall, args: schemas.Birthdays) -> dict:
    """Birthdays and anniversaries in the user's address book that come up in a period, in date order, with the age
    someone turns when the year is known. 29 February falls on 28 February in other years.
    """
    day, kinds = _day(args.start), set(args.kinds or contacts.KINDS)
    return contacts.birthdays(_book(ctx.services, args.file), day, args.days, kinds, args.limit, args.offset)
