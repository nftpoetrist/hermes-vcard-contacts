"""What the tools answer: finding contacts, and the birthdays and anniversaries coming up."""
from __future__ import annotations

import datetime as dt
import json
import os
import stat
import time as clock
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from . import vcard
from .vcard import Card, Property

SUFFIXES = (".vcf", ".vcard")
MAX_FILES = 2_000  # CardDAV folders keep one file per contact
WALK_BUDGET = 20_000
MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_CALL_BYTES = 256 * 1024 * 1024  # of all files one call reads
MAX_SECONDS = 60  # for reading the files in one call
MAX_LIST = 20  # e-mail addresses, numbers and so on shown for one contact
MAX_PROPERTIES_SHOWN = 300  # properties of one contact shown with details
MAX_VALUE = 2_000  # characters of one value in a result
MAX_RESULT = 120_000  # characters of one answer

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
KINDS = ("birthday", "anniversary", "other")
ANNIVERSARIES = ("ANNIVERSARY", "X-ANNIVERSARY", "X-MS-ANNIVERSARY", "X-EVOLUTION-ANNIVERSARY")


class SettingsError(ValueError):
    """The plugin settings are unusable."""


class LookupFailed(ValueError):
    """A file asked for does not exist."""


def configured_paths(value: Any) -> list[Path]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(p, str) and p.strip() for p in value):
        raise SettingsError("settings.paths must be a list of .vcf files or folders holding them")
    return [Path(p.strip()).expanduser() for p in value]


def discover(paths: list[Path], problems: list[str]) -> dict[str, Path]:
    """The files under *paths* by the name the tools use: the file name, numbered when it repeats."""
    found: dict[str, Path] = {}
    seen: set[str] = set()
    for root in paths:
        if root.is_file():
            files: Iterator[Path] = iter([root])
        elif root.is_dir():
            files = _walk(root, problems)
        else:
            problems.append(f"{root}: no such file or folder")
            continue
        for path in files:
            real = os.path.realpath(path)
            if real in seen:
                continue
            seen.add(real)
            if len(found) >= MAX_FILES:
                problems.append(f"only the first {MAX_FILES} files are used")
                return found
            name, number = path.name, 2
            while name in found:
                name, number = f"{path.stem} ({number}){path.suffix}", number + 1
            found[name] = path
    return found


def _walk(root: Path, problems: list[str]) -> Iterator[Path]:
    looked = 0
    for folder, names, files in os.walk(root, onerror=lambda exc: problems.append(str(exc))):
        looked += 1
        if looked > WALK_BUDGET:
            problems.append(f"{root}: stopped looking after {WALK_BUDGET} folders")
            return
        names[:] = sorted(n for n in names if not n.startswith("."))
        for name in sorted(files):
            path = Path(folder, name)
            if name.lower().endswith(SUFFIXES) and not name.startswith(".") and not path.is_symlink():
                yield path


# --- What a card says -----------------------------------------------------------------------------------

def fold(text: str) -> str:
    """For comparing: case and accents ignored, so that Muller finds Müller."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def _name_parts(card: Card) -> list[list[str]]:
    prop = card.first("N")
    return (vcard.structured(prop.value) + [[]] * 5)[:5] if prop else [[]] * 5


def name(card: Card) -> str:
    """FN; else the name from N (prefix, given, additional, family, suffix); else the organization; else the
    first e-mail address or number."""
    if (fn := card.first("FN")) and vcard.unescape(fn.value).strip():
        return " ".join(vcard.unescape(fn.value).split())
    family, given, additional, prefix, suffix = _name_parts(card)
    built = " ".join(" ".join(part) for part in (prefix, given, additional, family) if part)
    if built:
        return built + (", " + ", ".join(suffix) if suffix else "")
    if org := organization(card):
        return org
    for kind in ("EMAIL", "TEL"):
        if prop := card.first(kind):
            return vcard.unescape(prop.value).strip()
    return ""


def organization(card: Card) -> str:
    prop = card.first("ORG")
    return ", ".join(part.strip() for part in vcard.components(prop.value) if part.strip()) if prop else ""


def text(card: Card, kind: str) -> str:
    prop = card.first(kind)
    return " ".join(vcard.unescape(prop.value).split()) if prop else ""


def types(card: Card, prop: Property) -> list[str]:
    """TYPE values without the ones every entry has (INTERNET, VOICE), and Apple's label."""
    found = [t.lower() for t in prop.params.get("TYPE", []) if t not in ("INTERNET", "VOICE", "X400")]
    if "PREF" in prop.params:
        found.append("pref")
    label = card.label(prop)
    if label:
        found.append(label)
    return list(dict.fromkeys(found))


def _with_types(card: Card, kind: str) -> list[dict[str, Any]]:
    out = []
    for prop in card.all(kind):
        value = " ".join(vcard.unescape(prop.value).split())
        if value:
            out.append({"value": value, **({"type": t} if (t := types(card, prop)) else {})})
    return out


def addresses(card: Card) -> list[dict[str, Any]]:
    out = []
    for prop in card.all("ADR"):
        box, extended, street, city, region, code, country = (vcard.structured(prop.value) + [[]] * 7)[:7]
        place = ", ".join(" ".join(part) for part in (city, region) if part)
        lines = [", ".join(p for part in (box, extended, street) for p in part), " ".join(x for x in (
            " ".join(code), place) if x), ", ".join(country)]
        value = "; ".join(" ".join(line.split()) for line in lines if line.strip())
        if value:
            out.append({"value": value, **({"type": t} if (t := types(card, prop)) else {})})
    return out


def dates(card: Card) -> list[tuple[str, tuple[int | None, int, int], str]]:
    """(birthday, anniversary or other, (year, month, day), label) for each date the card has. Apple keeps
    anniversaries and other dates as X-ABDATE with a label."""
    out = []
    for prop in card.properties:
        if prop.name == "BDAY":
            kind = "birthday"
        elif prop.name in ANNIVERSARIES:
            kind = "anniversary"
        elif prop.name == "X-ABDATE":
            label = card.label(prop)
            kind = "anniversary" if label.lower() == "anniversary" else "other"
        else:
            continue
        found = vcard.date(prop)
        if found:
            out.append((kind, found, card.label(prop) if kind == "other" else ""))
    return out


def _date_text(when: tuple[int | None, int, int]) -> str:
    year, month, day = when
    return f"{year:04d}-{month:02d}-{day:02d}" if year is not None else f"--{month:02d}-{day:02d}"


def _searchable(card: Card) -> str:
    parts = [name(card)]
    for prop in card.properties:
        # The value of a photo, logo, sound or key is empty: it is never kept.
        if not prop.name.startswith("X-AB") and prop.name not in ("UID", "REV", "PRODID"):
            parts.append(vcard.unescape(prop.value))
    return fold(" ".join(parts))


def _phone_match(wanted: str, phone: str) -> bool:
    """The digits asked for appear in the number, or a number written without its country code is the end of
    the one asked for (+1 905 555 1234 finds 905-555-1234; +44 20 ... finds 020 ...)."""
    number = vcard.digits(phone)
    if not number:
        return False
    if wanted in number:
        return True
    local = number.lstrip("0")
    return len(local) >= 6 and wanted.endswith(local)


def matcher(wanted: dict[str, str]) -> Callable[[Card], bool]:
    """A test for one card from the filters given; each filter keeps its own words."""
    tests: list[Callable[[Card], bool]] = []
    if name_words := fold(wanted.get("name", "")).split():
        def by_name(card: Card) -> bool:
            names = fold(" ".join([name(card), *(" ".join(p) for p in _name_parts(card)),
                                   *(vcard.unescape(p.value) for p in card.all("NICKNAME"))]))
            return all(word in names for word in name_words)
        tests.append(by_name)
    if email := wanted.get("email", "").casefold():
        tests.append(lambda card: any(email in p.value.casefold() for p in card.all("EMAIL")))
    if phone := wanted.get("phone"):
        number = vcard.digits(phone)
        number = number[2:] if phone.strip().startswith("00") else number
        tests.append(lambda card: any(_phone_match(number, p.value) for p in card.all("TEL")))
    if org_words := fold(wanted.get("organization", "")).split():
        tests.append(lambda card: all(w in fold(f"{organization(card)} {text(card, 'TITLE')}") for w in org_words))
    if place_words := fold(wanted.get("place", "")).split():
        tests.append(lambda card: all(w in fold(" ".join(a["value"] for a in addresses(card))) for w in place_words))
    if category := fold(wanted.get("category", "")):
        tests.append(lambda card: any(category == fold(c) for p in card.all("CATEGORIES")
                                      for c in vcard.text_list(p.value)))
    if text_words := fold(wanted.get("text", "")).split():
        tests.append(lambda card: all(w in _searchable(card) for w in text_words))
    return lambda card: all(test(card) for test in tests)


# --- The tools -------------------------------------------------------------------------------------------

class AddressBook:
    """The configured files for one call."""

    def __init__(self, paths: list[Path], wanted: str | None):
        self.problems: list[str] = []
        self.files_read: list[dict[str, Any]] = []
        self.files = discover(paths, self.problems)
        if wanted is not None:
            if wanted not in self.files:
                raise LookupFailed(f"no configured file is named {wanted!r}; the files are: "
                                   + (", ".join(list(self.files)[:20]) or "none"))
            self.files = {wanted: self.files[wanted]}

    def cards(self) -> list[tuple[str, Card]]:
        left = MAX_CALL_BYTES
        end = clock.monotonic() + MAX_SECONDS
        found: list[tuple[str, Card]] = []
        for file, path in self.files.items():
            if clock.monotonic() > end:
                self.problems.append(f"{file} and the files after it were not read: more than {MAX_SECONDS} s")
                break
            try:
                info = path.stat()
                if not stat.S_ISREG(info.st_mode):  # opening a named pipe would wait for a writer, maybe for ever
                    self.problems.append(f"{file}: not a regular file, not read")
                    continue
                size = info.st_size
                if size > MAX_FILE_BYTES:
                    self.problems.append(f"{file}: larger than {MAX_FILE_BYTES // 2**20} MB, not read")
                    continue
                left -= size
                if left < 0:
                    self.problems.append(f"{file} and the files after it were not read: more than "
                                         f"{MAX_CALL_BYTES // 2**20} MB in all; pass file")
                    break
                with open(path, "rb") as handle:
                    data = handle.read(MAX_FILE_BYTES + 1)
            except OSError as exc:
                self.problems.append(f"{file}: {exc.strerror or exc}")
                continue
            content, encoding = vcard.decode(data)
            cards, problems = vcard.parse(content)
            row: dict[str, Any] = {"file": file, "contacts": len(cards)}
            if encoding != "utf-8":
                row["read_as"] = encoding
            if not cards:
                self.problems.append(f"{file}: no vCards in it")
            self.files_read.append(row)
            for problem in problems[:5]:
                self.problems.append(f"{file} line {problem.line}: {problem.message}")
            found.extend((file, card) for card in cards)
        return found

    def finish(self, out: dict[str, Any]) -> dict[str, Any]:
        files = self.files_read
        if len(files) > 50:  # a CardDAV folder: one file per contact
            files = [{"files": len(files), "contacts": sum(f["contacts"] for f in files)}]
        out = {"files": files, **out}
        if self.problems:
            out["problems"] = self.problems[:50]
        for most in (100, 50, 20, 10, 5, 2):
            if len(json.dumps(out, ensure_ascii=False)) <= MAX_RESULT:
                break
            out = _shorten(out, most)
            out["shortened"] = f"too long: only the first {most} entries of each list, and long texts are cut"
        return out


def _shorten(value: Any, most: int) -> Any:
    if isinstance(value, dict):
        return {key: _shorten(item, most) for key, item in list(value.items())[:most]}
    if isinstance(value, list):
        return [_shorten(item, most) for item in value[:most]]
    return value[:most * 10] + "…" if isinstance(value, str) and len(value) > most * 10 else value


def _cut(value: Any, most: int = MAX_LIST) -> Any:
    if isinstance(value, str):
        return value if len(value) <= MAX_VALUE else value[:MAX_VALUE] + "…"
    if isinstance(value, list):
        return [_cut(item) for item in value[:most]] + ([f"and {len(value) - most} more"]
                                                        if len(value) > most else [])
    if isinstance(value, dict):
        return {key: _cut(item) for key, item in value.items()}
    return value


def _row(file: str, card: Card, details: bool) -> dict[str, Any]:
    row: dict[str, Any] = {"file": file, "name": name(card), "organization": organization(card),
                           "title": text(card, "TITLE"), "email": _with_types(card, "EMAIL"),
                           "phone": _with_types(card, "TEL"), "address": addresses(card)}
    card_dates = dates(card)
    for kind in ("birthday", "anniversary"):
        row[kind] = next((_date_text(when) for k, when, _ in card_dates if k == kind), "")
    row["other_dates"] = [f"{_date_text(when)} ({label})".replace(" ()", "") for k, when, label in card_dates
                          if k == "other"]
    row["nickname"] = [n for p in card.all("NICKNAME") for n in vcard.text_list(p.value)]
    row["categories"] = [c for p in card.all("CATEGORIES") for c in vcard.text_list(p.value)]
    row["url"] = [" ".join(vcard.unescape(p.value).split()) for p in card.all("URL")]
    if details:
        # Apple's X-ABLabel lines are already shown as the type of the property they label.
        row["properties"] = [_property(card, prop) for prop in card.properties if prop.name != "X-ABLABEL"]
    else:
        note = text(card, "NOTE")
        row["note"] = note if len(note) <= 300 else note[:300] + "…"
    return {key: _cut(value, MAX_PROPERTIES_SHOWN if key == "properties" else MAX_LIST)
            for key, value in row.items() if value}


def _property(card: Card, prop: Property) -> dict[str, Any]:
    out: dict[str, Any] = {"name": prop.name[:100]}
    if prop.withheld:
        kind = " ".join([*prop.params.get("TYPE", []), prop.name.lower()])
        out["value"] = f"[{kind[:100]}, {prop.withheld} characters, not shown]"
    else:
        out["value"] = vcard.unescape(prop.value)
    if t := types(card, prop):
        out["type"] = t
    return out


def search(book: AddressBook, wanted: dict[str, str], details: bool, limit: int, offset: int) -> dict[str, Any]:
    matches = matcher(wanted)
    found = [(file, card) for file, card in book.cards() if matches(card)]
    found.sort(key=lambda row: fold(name(row[1])))
    out: dict[str, Any] = {"total": len(found),
                           "contacts": [_row(file, card, details) for file, card in found[offset:offset + limit]]}
    if len(found) > offset + limit:
        out["next_offset"] = offset + limit
    return book.finish(out)


def _occurrences(month: int, day: int, first: dt.date, last: dt.date) -> list[dt.date]:
    """Each time month/day comes between *first* and *last*. 29 February falls on 28 February in other years."""
    found = []
    for year in range(first.year, last.year + 1):
        try:
            when = dt.date(year, month, day)
        except ValueError:
            if (month, day) != (2, 29):
                return []
            when = dt.date(year, 2, 28)
        if first <= when <= last:
            found.append(when)
    return found


def birthdays(book: AddressBook, start: dt.date, days: int, kinds: set[str], limit: int,
              offset: int) -> dict[str, Any]:
    last = start + dt.timedelta(days=days - 1)
    found: list[dict[str, Any]] = []
    without = 0
    for file, card in book.cards():
        card_dates = dates(card)
        if "birthday" in kinds and all(kind != "birthday" for kind, _, _ in card_dates):
            without += 1
        for kind, (year, month, day), label in card_dates:
            if kind not in kinds:
                continue
            for when in _occurrences(month, day, start, last):
                row: dict[str, Any] = {"date": when.isoformat(), "weekday": WEEKDAYS[when.weekday()],
                                       "name": name(card), "kind": kind, "file": file}
                if label:
                    row["label"] = label
                if year is not None:
                    row["since"] = year
                    row["turns" if kind == "birthday" else "years"] = when.year - year
                found.append(row)
    found.sort(key=lambda row: (row["date"], fold(row["name"])))
    out: dict[str, Any] = {"from": start.isoformat(), "to": last.isoformat(), "total": len(found),
                           "dates": found[offset:offset + limit]}
    if without:
        out["contacts_without_a_birthday"] = without
    if len(found) > offset + limit:
        out["next_offset"] = offset + limit
    return book.finish(out)
