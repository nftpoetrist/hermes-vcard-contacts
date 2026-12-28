"""Reading vCard files (2.1, 3.0 and 4.0): cards, properties, and what the address books write differently.

Lines are unfolded, quoted-printable values (vCard 2.1) are decoded in their own character set, and escapes are
undone. The values of photos, logos, sounds and keys are never kept, in any form: only their type and length are.
"""
from __future__ import annotations

import codecs
import re
from dataclasses import dataclass, field

MAX_PROPERTIES = 5_000  # of one card
MAX_VALUE_CHARS = 100_000  # of one property value

WITHHELD = {"PHOTO", "LOGO", "SOUND", "KEY"}
_MEDIA = re.compile(r"\s*data\\?:(?:image|audio|video|application|font)/", re.IGNORECASE)
_CARD = re.compile(r"BEGIN\\?:VCARD", re.IGNORECASE)
_CHARSET = re.compile(r"ascii|utf-(?:8|16|32)(?:-[bl]e)?|(?:iso|cp|koi8|mac|big5|gb|euc|shift|johab|hp|hz|kz|ptcp|tis)[a-z0-9_-]*")
_LINE = re.compile(r"\r\n|\n|\r")
_HEX = re.compile(r"=([0-9A-Fa-f]{2})")


@dataclass
class Property:
    name: str  # upper case
    params: dict[str, list[str]]  # upper-case name -> values; TYPE values upper case
    value: str  # decoded, escapes still in place
    group: str = ""  # upper case, as in Apple's item1.EMAIL
    withheld: int = 0  # for photos and the like: the length of the value, which is not kept


@dataclass
class Card:
    line: int
    version: str = ""
    properties: list[Property] = field(default_factory=list)

    def all(self, name: str) -> list[Property]:
        return [p for p in self.properties if p.name == name]

    def first(self, name: str) -> Property | None:
        return next((p for p in self.properties if p.name == name), None)

    def label(self, prop: Property) -> str:
        """Apple's label for a property of a group (item2.X-ABLabel:_$!<HomePage>!$_ is HomePage)."""
        if not prop.group:
            return ""
        for other in self.properties:
            if other.group == prop.group and other.name == "X-ABLABEL":
                found = re.fullmatch(r"_\$!<(.*)>!\$_", other.value)
                return found.group(1) if found else unescape(other.value)
        return ""


@dataclass
class Problem:
    line: int
    message: str


def decode(data: bytes) -> tuple[str, str]:
    """The text of a file, and the encoding it was read in: UTF-8 if it is valid, else Windows-1252."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "replace"), "utf-16"
    if data.startswith(b"\xef\xbb\xbf"):
        data = data[3:]
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace"), "windows-1252"


def _split(text: str, separator: str, quotes: bool = True) -> list[str]:
    """*text* split at *separator* outside double quotes."""
    if '"' not in text or not quotes:
        return text.split(separator)
    parts, current, quoted = [], [], False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char == separator and not quoted:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def _header_end(line: str) -> int:
    """The position of the colon that ends the name and parameters, outside quoted parameter values."""
    quoted = False
    for position, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            return position
    return -1


def _is_quoted_printable(line: str) -> bool:
    end = _header_end(line)
    return end > 0 and _header(line[:end])[2].get("ENCODING", [""])[0] == "QUOTED-PRINTABLE"


def logical_lines(text: str) -> list[tuple[int, str]]:
    """Unfolded lines with the number of the line they start on. A line starting with a space or tab continues
    the one before; in vCard 2.1, a quoted-printable value ending in = continues on the next line."""
    out: list[tuple[int, str]] = []
    start, parts, qp = 0, [], None  # the line being collected; pieces are joined once, at its end
    for number, line in enumerate(_LINE.split(text), 1):
        if parts and line[:1] in (" ", "\t"):
            if len(line) > 1:
                parts.append(line[1:])
            continue
        if parts and parts[-1].endswith("="):
            if qp is None:
                parts = ["".join(parts)]
                qp = _is_quoted_printable(parts[0])  # decided once per line
            if qp:
                parts[-1] = parts[-1][:-1]
                parts.append(line)
                continue
        if line.strip():
            if parts:
                out.append((start, "".join(parts)))
            start, parts, qp = number, [line], None
    if parts:
        out.append((start, "".join(parts)))
    return out


def _charset(name: str) -> str:
    """The character set a property names, or UTF-8 when Python has none of that name. Python's other codecs,
    such as zlib and punycode, are not character sets."""
    try:
        found = codecs.lookup(name).name
    except (LookupError, ValueError):
        return "utf-8"
    return found if _CHARSET.fullmatch(found) else "utf-8"


def quoted_printable(value: str, charset: str) -> str:
    """The bytes of =XX decoded in the CHARSET the property names; without one, UTF-8 if it is valid, else
    Windows-1252, which is what vCard 2.1 writers use."""
    codec = _charset(charset) if charset else "utf-8"
    raw, position = bytearray(), 0
    for found in _HEX.finditer(value):  # text that is not =XX stays itself, written in the same charset
        raw += value[position:found.start()].encode(codec, "replace") + bytes([int(found.group(1), 16)])
        position = found.end()
    raw += value[position:].encode(codec, "replace")
    if charset:
        return raw.decode(codec, "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


def parse_line(line: str) -> Property | None:
    end = _header_end(line)
    if end <= 0:
        return None
    name, group, params = _header(line[:end])
    value = line[end + 1:]
    prop = Property(name.upper(), params, "", group.upper())
    encodings, length = params.get("ENCODING", [""]), len(value.strip())
    if prop.name in WITHHELD or "B" in encodings or "BASE64" in encodings:
        prop.withheld = length
        return prop
    if encodings[0] == "QUOTED-PRINTABLE":
        value = quoted_printable(value, params.get("CHARSET", [""])[0])
    value = value[:MAX_VALUE_CHARS]
    if _is_media_or_card(prop.name, value):
        prop.withheld = length
    else:
        prop.value = value
    return prop


def _is_media_or_card(name: str, value: str) -> bool:
    """A data: URI of a picture or the like under any name, or a whole card written inside AGENT (vCard 3.0),
    which can hold a photo or key of its own."""
    return bool(_MEDIA.match(value) or (name == "AGENT" and _CARD.search(value)))


def _header(head: str) -> tuple[str, str, dict[str, list[str]]]:
    """The name, group and parameters before the colon."""
    name, *raw_params = _split(head, ";")
    group, _, name = name.strip().rpartition(".")
    params: dict[str, list[str]] = {}
    for raw in raw_params:
        key, has_value, values = raw.partition("=")
        if not has_value:  # vCard 2.1: TEL;WORK;VOICE, and ;QUOTED-PRINTABLE alone
            key, values = ("ENCODING" if raw.strip().upper() in ("QUOTED-PRINTABLE", "BASE64", "B") else "TYPE"), raw
        key = key.strip().upper()
        # TYPE=work,voice and TYPE="work,voice" are two types; a quoted value of another parameter is one value.
        items = values.replace('"', "").split(",") if key == "TYPE" else [values.strip().strip('"')]
        for item in items:
            item = item.strip()
            if item:
                params.setdefault(key, []).append(item.upper() if key in ("TYPE", "ENCODING", "VALUE") else item)
    return name, group, params


def parse(text: str) -> tuple[list[Card], list[Problem]]:
    cards: list[Card] = []
    problems: list[Problem] = []
    card: Card | None = None
    depth = 0  # vCard 2.1 can nest a card (AGENT); what is inside belongs to the outer card's AGENT
    for number, line in logical_lines(text):
        upper = line.strip().upper()
        if upper == "BEGIN:VCARD":
            depth += 1
            if depth == 1:
                card = Card(number)
            continue
        if upper == "END:VCARD":
            if depth == 1 and card is not None:
                cards.append(card)
                card = None
            elif depth == 0:
                problems.append(Problem(number, "END:VCARD without BEGIN:VCARD"))
            depth = max(0, depth - 1)
            continue
        if card is None or depth != 1:
            continue
        prop = parse_line(line)
        if prop is None:
            problems.append(Problem(number, "a line that is not a property (no colon)"))
            continue
        if prop.name == "VERSION":
            card.version = prop.value.strip()
            continue
        if prop.name == "AGENT" and upper.endswith(":BEGIN:VCARD"):  # the nested card starts on this line
            depth += 1
        if len(card.properties) >= MAX_PROPERTIES:
            if len(card.properties) == MAX_PROPERTIES:
                problems.append(Problem(number, f"a card with more than {MAX_PROPERTIES} properties; the rest are "
                                                "skipped"))
                card.properties.append(Property("X-SKIPPED", {}, ""))
            continue
        card.properties.append(prop)
    if card is not None:
        problems.append(Problem(card.line, "the last card has no END:VCARD"))
        cards.append(card)
    return cards, problems


# --- Values ---------------------------------------------------------------------------------------------

def unescape(value: str) -> str:
    """\\n is a line break, \\, \\; \\: and \\\\ are the characters themselves."""
    if "\\" not in value:
        return value
    out, i = [], 0
    while i < len(value):
        char = value[i]
        if char == "\\" and i + 1 < len(value):
            following = value[i + 1]
            out.append("\n" if following in "nN" else following)
            i += 2
        else:
            out.append(char)
            i += 1
    return "".join(out)


def components(value: str, separator: str = ";") -> list[str]:
    """The parts of a structured value such as ORG, split where the separator is not escaped."""
    return [unescape(part) for part in _raw_split(value, separator)]


def structured(value: str) -> list[list[str]]:
    """N and ADR: parts split at ;, and each part a list split at , (vCard 3.0 and 4.0: Richter,James)."""
    out = []
    for part in _raw_split(value, ";"):
        out.append([item for item in (unescape(x).strip() for x in _raw_split(part, ",")) if item])
    return out


def _raw_split(value: str, separator: str) -> list[str]:
    """*value* split where *separator* is not escaped; escapes stay in place."""
    parts, start, i = [], 0, 0
    while i < len(value):
        if value[i] == "\\":
            i += 2
            continue
        if value[i] == separator:
            parts.append(value[start:i])
            start = i + 1
        i += 1
    parts.append(value[start:])
    return parts


def text_list(value: str) -> list[str]:
    """A comma-separated value such as NICKNAME or CATEGORIES."""
    return [item.strip() for item in components(value, ",") if item.strip()]


_DATE = re.compile(r"(?:([0-9]{4})-?|--)([0-9]{2})-?([0-9]{2})(?:T.*)?")


def date(prop: Property) -> tuple[int | None, int, int] | None:
    """(year, month, day) of a birthday or anniversary; year is None when it is not known: vCard 4.0's --0412,
    and Apple's year 1604 with X-APPLE-OMIT-YEAR."""
    found = _DATE.fullmatch(prop.value.strip())
    if not found:
        return None
    year = int(found.group(1)) if found.group(1) else None
    month, day = int(found.group(2)), int(found.group(3))
    if not (1 <= month <= 12 and 1 <= day <= 31):
        return None
    if year is not None and str(year) in prop.params.get("X-APPLE-OMIT-YEAR", []):
        year = None
    return year, month, day


def digits(phone: str) -> str:
    return "".join(char for char in phone if char in "0123456789")
