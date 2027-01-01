"""Tests on address books written here, in the ways Apple, Google, Outlook, Android and others write them.

Set ``VCARD_CONTACTS_REAL`` to .vcf files or folders (separated by the OS path separator) to also read real
files and compare them with the ``vobject`` package.
"""
import datetime as dt
import importlib
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

import pytest
from hermes_sdk import ToolError
from hermes_sdk.testing import FakeServices, TestHost
from hermes_sdk.tools import ArgumentError

ROOT = Path(__file__).resolve().parents[1]

APPLE = (
    "BEGIN:VCARD\r\nVERSION:3.0\r\nPRODID:-//Apple Inc.//macOS 15.0//EN\r\n"
    "N:M\u00fcller;Anna;Maria,Luise;Dr.;\r\nFN:Dr. Anna M\u00fcller\r\nNICKNAME:Annie\r\n"
    "ORG:Acme GmbH;Research\\, Labs\r\nTITLE:Chemist\r\n"
    "item1.EMAIL;type=INTERNET;type=pref:anna@acme.example\r\nitem1.X-ABLabel:_$!<Other>!$_\r\n"
    "EMAIL;type=INTERNET;type=HOME:anna.m@mail.example\r\n"
    "TEL;type=CELL;type=VOICE;type=pref:+49 170 1234567\r\nTEL;type=WORK;type=VOICE:(030) 555-0100\r\n"
    "item2.ADR;type=HOME:;;Hauptstra\u00dfe 5\\nHinterhaus;Berlin;;10115;Germany\r\nitem2.X-ABADR:de\r\n"
    "item3.URL;type=pref:https\\://anna.example\r\nitem3.X-ABLabel:_$!<HomePage>!$_\r\n"
    "BDAY;value=date:1988-02-29\r\n"
    "item4.X-ABDATE;type=pref:2015-06-20\r\nitem4.X-ABLabel:_$!<Anniversary>!$_\r\n"
    "item5.X-ABDATE:2020-12-24\r\nitem5.X-ABLabel:Met at the party\r\n"
    "NOTE:Allergic to nuts\\nPrefers Signal\r\nCATEGORIES:Work,Friends\r\n"
    "PHOTO;ENCODING=b;TYPE=JPEG:/9j/4AAQSkZJRgABAQAAAQABAAD\r\n MORE+BASE64+DATA\r\n"
    "END:VCARD\r\n"
)
GOOGLE = (
    "BEGIN:VCARD\nVERSION:3.0\nFN:Bob O'Brien\nN:O'Brien;Bob;;;\n"
    "EMAIL;TYPE=INTERNET;TYPE=WORK:bob@obrien.example\nTEL;TYPE=CELL:+1 905-555-1234\n"
    "ADR;TYPE=WORK:;;1 Main St;Toronto;ON;M5V 2T6;Canada\nBDAY:--0412\nCATEGORIES:myContacts\nEND:VCARD\n"
)
OUTLOOK = (
    "BEGIN:VCARD\r\nVERSION:2.1\r\nN;LANGUAGE=en-us:Ram\u00edrez;Jos\u00e9\r\n"
    "FN;CHARSET=ISO-8859-1;ENCODING=QUOTED-PRINTABLE:Jos=E9 Ram=EDrez\r\n"
    "TEL;WORK;VOICE:020 7946 0018\r\nEMAIL;PREF;INTERNET:jose@example.org\r\n"
    "NOTE;ENCODING=QUOTED-PRINTABLE:Line one=0D=0A=\r\nline two=0D=0A=\r\nline three\r\n"
    "X-MS-ANNIVERSARY:20100115\r\nBDAY:19750101\r\n"
    "AGENT:\r\nBEGIN:VCARD\r\nVERSION:2.1\r\nFN:The Assistant\r\nTEL:999\r\nEND:VCARD\r\n"
    "END:VCARD\r\n"
)
V4 = (
    "BEGIN:VCARD\nVERSION:4.0\nFN:Chen Wei\nN:Chen;Wei;;;\nTEL;VALUE=uri;TYPE=\"voice,home\":tel:+86-10-1234-5678\n"
    "EMAIL;PREF=1:wei@example.cn\nANNIVERSARY:20091220\nBDAY:19900101T000000Z\nORG:\nEND:VCARD\n"
    "BEGIN:VCARD\nVERSION:4.0\nORG:Plumbing Ltd\nTEL;TYPE=work:0800 123 456\nEND:VCARD\n"
    "BEGIN:VCARD\nVERSION:4.0\nEMAIL:nobody@example.net\nTEL:112\nANNIVERSARY:--0101\nEND:VCARD\n"
)


@pytest.fixture(scope="module")
def plugin():
    sys.path.insert(0, str(ROOT.parent))
    try:
        return importlib.import_module(ROOT.name)
    finally:
        sys.path.remove(str(ROOT.parent))


@pytest.fixture(scope="module")
def vcard(plugin):
    return sys.modules[f"{ROOT.name}.vcard"]


@pytest.fixture(scope="module")
def contacts(plugin):
    return sys.modules[f"{ROOT.name}.contacts"]


def _host(plugin, **settings):
    return TestHost(plugin.plugin, services=FakeServices(settings=settings))


def _call(host, name, args):
    """A tool's answer as the model gets it: an error, or a result that survives JSON."""
    try:
        out = host.call_tool(name, args)
    except ArgumentError as refused:
        return {"error": str(refused)}
    return {"error": out.message} if isinstance(out, ToolError) else json.loads(json.dumps(out, allow_nan=False))


def _tools(plugin, *paths):
    def caller(name):
        def call(**args):
            with _host(plugin, paths=[str(p) for p in paths]) as host:
                return _call(host, name, args)
        return call
    return {tool.name: caller(tool.name) for tool in plugin.plugin.tools}


def _write(path: Path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text if isinstance(text, bytes) else text.encode())
    return path


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / "contacts"
    _write(folder / "apple.vcf", APPLE)
    _write(folder / "google.vcf", GOOGLE)
    _write(folder / "outlook.vcf", OUTLOOK.encode("utf-8"))
    _write(folder / "v4.vcard", V4)
    return folder


@pytest.fixture
def tools(plugin, folder):
    return _tools(plugin, folder)


def test_declares_its_tools_and_offers_them_only_while_configured(plugin):
    names, declared = [tool.name for tool in plugin.plugin.tools], (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    assert names == ["contact_search", "contact_birthdays"]
    assert all(f"  - {name}\n" in declared for name in names)
    assert {tool.toolset for tool in plugin.plugin.tools} == {"vcard_contacts"}
    with _host(plugin) as host:
        settings = host.services.settings
        assert not any(map(host.is_tool_available, names))
        settings.set("paths", "/somewhere")
        assert all(map(host.is_tool_available, names))
        settings.set("paths", [""])
        assert not any(map(host.is_tool_available, names))
        assert "settings.paths" in _call(host, "contact_search", {})["error"]
        settings.set("paths", [])
        assert "no paths" in _call(host, "contact_search", {})["error"]


# --- Reading ---------------------------------------------------------------------------------------------

def test_parses_cards_of_each_version(vcard):
    cards, problems = vcard.parse(APPLE + GOOGLE + OUTLOOK + V4)
    assert [c.version for c in cards] == ["3.0", "3.0", "2.1", "4.0", "4.0", "4.0"]
    starts = [1, 1 + APPLE.count("\n"), 1 + (APPLE + GOOGLE).count("\n"), 1 + (APPLE + GOOGLE + OUTLOOK).count("\n")]
    assert [c.line for c in cards] == starts + [starts[3] + 10, starts[3] + 15] == [1, 28, 38, 56, 66, 71]
    assert problems == []
    apple = cards[0]
    assert apple.first("N").value == "M\u00fcller;Anna;Maria,Luise;Dr.;"
    assert vcard.structured(apple.first("N").value) == [["M\u00fcller"], ["Anna"], ["Maria", "Luise"], ["Dr."], []]
    assert vcard.components(apple.first("ORG").value) == ["Acme GmbH", "Research, Labs"]
    email = apple.first("EMAIL")
    assert (email.group, email.params["TYPE"], apple.label(email)) == ("ITEM1", ["INTERNET", "PREF"], "Other")
    photo = apple.first("PHOTO")
    assert photo.value == "" and photo.withheld == len("/9j/4AAQSkZJRgABAQAAAQABAADMORE+BASE64+DATA")
    assert vcard.unescape(apple.first("URL").value) == "https://anna.example"


def test_vcard_21_quoted_printable_charset_and_bare_types(vcard):
    card = vcard.parse(OUTLOOK)[0][0]
    assert card.first("FN").value == "Jos\u00e9 Ram\u00edrez"  # ISO-8859-1 bytes
    assert card.first("NOTE").value == "Line one\r\nline two\r\nline three"  # soft line breaks joined
    assert card.first("TEL").params["TYPE"] == ["WORK", "VOICE"]
    assert card.first("EMAIL").params["TYPE"] == ["PREF", "INTERNET"]
    # The nested card of AGENT belongs to the agent, not to the address book.
    assert [p.value for p in card.all("TEL")] == ["020 7946 0018"] and card.first("AGENT").value == ""


def test_a_nested_card_may_start_on_the_line_of_agent(vcard):
    text = OUTLOOK.replace("AGENT:\r\nBEGIN:VCARD", "AGENT:BEGIN:VCARD").replace("END:VCARD\r\nEND", "END:VCARD\r\nROLE:Boss\r\nEND")
    cards, problems = vcard.parse(text)
    assert len(cards) == 1 and problems == [] and cards[0].first("ROLE").value == "Boss"
    assert [p.value for p in cards[0].all("TEL")] == ["020 7946 0018"] and len(cards[0].all("FN")) == 1


def test_quoted_printable_without_charset_and_with_a_broken_byte(vcard):
    assert vcard.quoted_printable("=C3=91=20x", "") == "\u00d1 x"
    assert vcard.quoted_printable("=E9t=E9", "") == "\u00e9t\u00e9"  # not UTF-8: Windows-1252
    assert vcard.quoted_printable("=C3=91=80", "UTF-8") == "\u00d1\ufffd"
    assert vcard.quoted_printable("=E9", "no-such-charset") == "\ufffd"
    for codec in ("zlib", "hex", "rot13", "idna", "punycode", "undefined", "unicode_escape", "utf-7", "x\0y"):
        assert vcard.quoted_printable("=C3=91", codec) == "\u00d1", codec  # not character sets: read as UTF-8
    for charset, raw in (("ISO-8859-9", "=FD"), ("windows-1254", "=FD"), ("ascii", "i"), ("SHIFT_JIS", "=82=A0"),
                         ("GB2312", "=B0=A1"), ("Big5", "=A4=40"), ("KOI8-R", "=C1"), ("EUC-KR", "=B0=A1")):
        assert vcard.quoted_printable(raw, charset) == vcard._HEX.sub(
            lambda m: chr(int(m[1], 16)), raw).encode("latin-1").decode(charset)
    assert vcard.quoted_printable("=C3=91 \u4e2d=3D", "") == "\u00d1 \u4e2d="  # raw text kept as it is
    assert vcard.quoted_printable("=E9 \u00e9", "ISO-8859-1") == "\u00e9 \u00e9"


def test_vcard_4_quoted_type_list(vcard):
    card = vcard.parse(V4)[0][0]
    assert card.first("TEL").params["TYPE"] == ["VOICE", "HOME"] and card.first("TEL").params["VALUE"] == ["URI"]
    quoted = vcard.parse('BEGIN:VCARD\nX-A;X-B="a:b;c":value:with colon\nNOTE;QUOTED-PRINTABLE:a=3Db\n'
                         "PHOTO;BASE64:QUJD\nEND:VCARD")[0][0]
    assert quoted.first("X-A").params == {"X-B": ["a:b;c"]} and quoted.first("X-A").value == "value:with colon"
    assert quoted.first("NOTE").value == "a=b" and quoted.first("PHOTO").withheld == 4


def test_folding_and_line_ends(vcard):
    text = "BEGIN:VCARD\rVERSION:3.0\rFN:Long\r  Name\rNOTE:a\n\tb\r\n c\rEND:VCARD"
    card = vcard.parse(text)[0][0]
    assert vcard.unescape(card.first("FN").value) == "Long Name"
    assert card.first("NOTE").value == "abc"
    qp = vcard.parse("BEGIN:VCARD\nNOTE;ENCODING=QUOTED-PRINTABLE:a=\n \nb=3D=\nc\nURL:http://x/?a=\nEMAIL:e@x\n"
                     "X-A;Q=\"QUOTED-PRINTABLE:\":v=\nEMAIL:f@x\nEND:VCARD")[0][0]
    assert qp.first("NOTE").value == "ab=c" and qp.first("URL").value == "http://x/?a="
    assert [p.value for p in qp.all("EMAIL")] == ["e@x", "f@x"]


def test_damaged_files_are_reported(vcard):
    cards, problems = vcard.parse("END:VCARD\nBEGIN:VCARD\nFN:A\nno colon here\nBEGIN:VCARD\nFN:B\nEND:VCARD\nEND:VCARD\n"
                                  "BEGIN:VCARD\nFN:Cut off\n")
    assert [vcard.unescape(c.first("FN").value) for c in cards] == ["A", "Cut off"]
    assert [(p.line, p.message.split(" (")[0]) for p in problems] == [
        (1, "END:VCARD without BEGIN:VCARD"), (4, "a line that is not a property"), (9, "the last card has no END:VCARD")]


def test_properties_per_card_are_bounded(vcard, monkeypatch):
    monkeypatch.setattr(vcard, "MAX_PROPERTIES", 3)
    cards, problems = vcard.parse("BEGIN:VCARD\n" + "TEL:1\n" * 10 + "END:VCARD\n")
    assert len(cards[0].all("TEL")) == 3 and "more than 3 properties" in problems[0].message


def test_decodes_utf8_windows1252_and_utf16(vcard):
    assert vcard.decode("M\u00fcller".encode()) == ("M\u00fcller", "utf-8")
    assert vcard.decode(b"\xef\xbb\xbfM\xc3\xbcller") == ("M\u00fcller", "utf-8")
    assert vcard.decode("M\u00fcller \u20ac5".encode("cp1252")) == ("M\u00fcller \u20ac5", "windows-1252")
    assert vcard.decode("M\u00fcller".encode("utf-16")) == ("M\u00fcller", "utf-16")


@pytest.mark.parametrize("value, params, expected", [
    ("1988-02-29", {}, (1988, 2, 29)), ("19750101", {}, (1975, 1, 1)), ("--0412", {}, (None, 4, 12)),
    ("--04-12", {}, (None, 4, 12)), ("19900101T000000Z", {}, (1990, 1, 1)),
    ("1604-07-04", {"X-APPLE-OMIT-YEAR": ["1604"]}, (None, 7, 4)), ("1604-07-04", {}, (1604, 7, 4)),
    ("2001-13-01", {}, None), ("circa 1800", {}, None), ("", {}, None),
])
def test_dates(vcard, value, params, expected):
    assert vcard.date(vcard.Property("BDAY", params, value)) == expected


def test_escapes(vcard):
    assert vcard.unescape(r"a\nb\Nc\,d\;e\\f\:g") == "a\nb\nc,d;e\\f:g"
    assert vcard.components(r"a\;b;c") == ["a;b", "c"]
    assert vcard.text_list(r"x, y\,z ,,") == ["x", "y,z"]


# --- contact_search ---------------------------------------------------------------------------------------

def test_contacts_by_name_with_their_details(tools):
    out = tools["contact_search"](limit=2)
    assert out["files"] == [{"file": "apple.vcf", "contacts": 1}, {"file": "google.vcf", "contacts": 1},
                            {"file": "outlook.vcf", "contacts": 1}, {"file": "v4.vcard", "contacts": 3}]
    assert (out["total"], out["next_offset"]) == (6, 2)
    assert [c["name"] for c in out["contacts"]] == ["Bob O'Brien", "Chen Wei"]
    anna = tools["contact_search"](name="anna")["contacts"][0]
    assert anna == {
        "file": "apple.vcf", "name": "Dr. Anna M\u00fcller", "organization": "Acme GmbH, Research, Labs",
        "title": "Chemist",
        "email": [{"value": "anna@acme.example", "type": ["pref", "Other"]},
                  {"value": "anna.m@mail.example", "type": ["home"]}],
        "phone": [{"value": "+49 170 1234567", "type": ["cell", "pref"]},
                  {"value": "(030) 555-0100", "type": ["work"]}],
        "address": [{"value": "Hauptstra\u00dfe 5 Hinterhaus; 10115 Berlin; Germany", "type": ["home"]}],
        "birthday": "1988-02-29", "anniversary": "2015-06-20", "other_dates": ["2020-12-24 (Met at the party)"],
        "nickname": ["Annie"], "categories": ["Work", "Friends"], "url": ["https://anna.example"],
        "note": "Allergic to nuts Prefers Signal"}
    rest = tools["contact_search"](offset=4)
    assert [c["name"] for c in rest["contacts"]] == ["nobody@example.net", "Plumbing Ltd"]


def test_details_show_every_property_but_not_photos(tools):
    props = tools["contact_search"](name="muller", details=True)["contacts"][0]["properties"]
    assert {"name": "PHOTO", "value": "[JPEG photo, 43 characters, not shown]", "type": ["jpeg"]} in props
    assert {"name": "NOTE", "value": "Allergic to nuts\nPrefers Signal"} in props
    assert "/9j/" not in json.dumps(props) and "X-ABLABEL" not in [p["name"] for p in props]
    chen = tools["contact_search"](name="chen")["contacts"][0]
    assert chen["email"] == [{"value": "wei@example.cn", "type": ["pref"]}]


@pytest.mark.parametrize("line, shown", [
    ("PHOTO;VALUE=uri:https://x.example/SECRET.jpg", "[photo, 28 characters, not shown]"),
    ("PHOTO;VALUE=URL;TYPE=GIF:file:///home/me/SECRET.gif", "[GIF photo, 26 characters, not shown]"),
    ("PHOTO:data:image/png;base64,SECRETAA", "[photo, 30 characters, not shown]"),
    ("photo;encoding=B;type=jpeg:SECRETAA", "[JPEG photo, 8 characters, not shown]"),
    ("PHOTO:\r\n SECRET\r\n  text", "[photo, 11 characters, not shown]"),
    ("item1.LOGO;VALUE=uri:http://x.example/SECRET\r\nitem1.X-ABLabel:Work", "[logo, 23 characters, not shown]"),
    ("SOUND;X-IRMC-N:SECRET;Reading", "[X-IRMC-N sound, 14 characters, not shown]"),
    ("SOUND: SECRET ", "[sound, 6 characters, not shown]"),
    ("KEY;TYPE=PGP:SECRET key", "[PGP key, 10 characters, not shown]"),
    ("KEY;X509;ENCODING=BASE64:\r\n SECRETAA==", "[X509 key, 10 characters, not shown]"),
    ("KEY;ENCODING=QUOTED-PRINTABLE:=53ECRET=0D=0A=\r\nmore", "[key, 18 characters, not shown]"),
    ("KEY:OPENPGP4FPR:" + "SECRET" * 100, "[key, 612 characters, not shown]"),
    # The same content under other names: Outlook's business card picture, a data: URI, a card inside AGENT.
    ("X-MS-CARDPICTURE;TYPE=JPEG;ENCODING=BASE64:\r\n SECRETAA", "[JPEG x-ms-cardpicture, 8 characters, not shown]"),
    ("X-AVATAR;ENCODING=8BIT;ENCODING=b:SECRETAA", "[x-avatar, 8 characters, not shown]"),
    ("X-AVATAR:Data\\:image/png\\;base64\\,SECRETAA", "[x-avatar, 33 characters, not shown]"),
    ("X-AVATAR;ENCODING=QUOTED-PRINTABLE:data=3Aimage/png,SECRET", "[x-avatar, 23 characters, not shown]"),
    ("AGENT:BEGIN:VCARD\\nFN:Sue\\nKEY:SECRET\\nEND:VCARD\\n", "[agent, 44 characters, not shown]"),
    ("AGENT:\\nbegin\\:vcard\\nPHOTO\\:SECRET\\nend\\:vcard", "[agent, 41 characters, not shown]"),
])
def test_photos_logos_sounds_and_keys_never_reach_the_model(plugin, tmp_path, line, shown):
    tools = _tools(plugin, _write(tmp_path / "a.vcf", f"BEGIN:VCARD\r\nFN:Ann\r\n{line}\r\nEND:VCARD\r\n"))
    for details in (False, True):
        out = tools["contact_search"](name="ann", details=details)
        assert out["total"] == 1 and "secret" not in json.dumps(out).lower()
    assert [p["value"] for p in out["contacts"][0]["properties"] if p["name"] != "FN"] == [shown]
    assert tools["contact_search"](text="ann")["total"] == 1 and tools["contact_search"](text="secret")["total"] == 0
    assert "secret" not in json.dumps(tools["contact_birthdays"](days=366)).lower()


@pytest.mark.parametrize("line", [
    "URL:https://x.example/open.jpg", "X-SOCIALPROFILE:https://x.example/open", "NOTE:data: open questions",
    "NOTE:open data:image/png", "AGENT;VALUE=uri:CID:open@host.example", "X-PHOTO-DISPLAY:open",
])
def test_other_values_are_still_found_and_shown(plugin, tmp_path, line):
    tools = _tools(plugin, _write(tmp_path / "a.vcf", f"BEGIN:VCARD\nFN:Ann\n{line}\nEND:VCARD\n"))
    found = tools["contact_search"](text="open", details=True)
    assert found["contacts"][0]["properties"][1]["value"] == line.partition(":")[2]


@pytest.mark.parametrize("filters, names", [
    ({"name": "MULLER"}, ["Dr. Anna M\u00fcller"]), ({"name": "luise"}, ["Dr. Anna M\u00fcller"]),
    ({"name": "annie"}, ["Dr. Anna M\u00fcller"]), ({"name": "jose ramirez"}, ["Jos\u00e9 Ram\u00edrez"]),
    ({"name": "anna chen"}, []), ({"email": "ACME.example"}, ["Dr. Anna M\u00fcller"]),
    ({"phone": "+1 (905) 555 1234"}, ["Bob O'Brien"]), ({"phone": "001 905 555 1234"}, ["Bob O'Brien"]),
    ({"phone": "555-1234"}, ["Bob O'Brien"]), ({"phone": "+44 20 7946 0018"}, ["Jos\u00e9 Ram\u00edrez"]),
    ({"phone": "+49 30 555 0100"}, ["Dr. Anna M\u00fcller"]), ({"phone": "1234567"}, ["Chen Wei", "Dr. Anna M\u00fcller"]),
    ({"phone": "+8610 1234 5678"}, ["Chen Wei"]), ({"phone": "777"}, []), ({"phone": "+1 905 555 0112"}, []),
    ({"phone": "0049 170"}, ["Dr. Anna M\u00fcller"]), ({"phone": "112"}, ["nobody@example.net"]),
    ({"organization": "acme research"}, ["Dr. Anna M\u00fcller"]), ({"organization": "chemist"}, ["Dr. Anna M\u00fcller"]),
    ({"place": "toronto canada"}, ["Bob O'Brien"]), ({"place": "hauptstrasse"}, ["Dr. Anna M\u00fcller"]),
    ({"category": "friends"}, ["Dr. Anna M\u00fcller"]), ({"category": "friend"}, []),
    ({"text": "nuts signal"}, ["Dr. Anna M\u00fcller"]), ({"text": "assistant"}, []), ({"text": "jpeg"}, []),
    ({"name": "bob", "email": "work"}, []), ({"name": "bob", "place": "toronto"}, ["Bob O'Brien"]),
    ({"name": "bob", "organization": "acme"}, []), ({"file": "v4.vcard", "email": "example"},
                                                     ["Chen Wei", "nobody@example.net"]),
])
def test_filters(tools, filters, names):
    assert [c["name"] for c in tools["contact_search"](**filters)["contacts"]] == names


def test_names_fall_back_to_n_organization_and_address(plugin, contacts, vcard):
    cards, _ = vcard.parse("BEGIN:VCARD\nN:Doe;John;Q.;Mr.;Jr.,PhD\nEND:VCARD\nBEGIN:VCARD\nFN: \nORG:Acme;Sales\nEND:VCARD\n"
                           "BEGIN:VCARD\nTEL:123\nEND:VCARD\nBEGIN:VCARD\nNOTE:x\nEND:VCARD")
    assert [contacts.name(c) for c in cards] == ["Mr. John Q. Doe, Jr., PhD", "Acme, Sales", "123", ""]


@pytest.mark.parametrize("args, message", [
    ({"limit": 0}, "limit"), ({"limit": "5"}, "limit"), ({"offset": -1}, "offset"), ({"details": "yes"}, "details"),
    ({"phone": "ab-12"}, "phone"), ({"name": "x" * 201}, "name"), ({"email": 5}, "email"),
])
def test_bad_search_arguments(tools, args, message):
    assert message in tools["contact_search"](**args)["error"]


# --- contact_birthdays --------------------------------------------------------------------------------------

def test_birthdays_and_anniversaries_in_date_order(tools):
    out = tools["contact_birthdays"](**{"from": "2026-01-01", "days": 366})
    assert (out["from"], out["to"], out["total"]) == ("2026-01-01", "2027-01-01", 12)
    assert [(d["date"], d["name"], d["kind"], d.get("turns", d.get("years"))) for d in out["dates"]] == [
        ("2026-01-01", "Chen Wei", "birthday", 36), ("2026-01-01", "Jos\u00e9 Ram\u00edrez", "birthday", 51),
        ("2026-01-01", "nobody@example.net", "anniversary", None),
        ("2026-01-15", "Jos\u00e9 Ram\u00edrez", "anniversary", 16),
        ("2026-02-28", "Dr. Anna M\u00fcller", "birthday", 38),  # 29 February, in a year without it
        ("2026-04-12", "Bob O'Brien", "birthday", None), ("2026-06-20", "Dr. Anna M\u00fcller", "anniversary", 11),
        ("2026-12-20", "Chen Wei", "anniversary", 17), ("2026-12-24", "Dr. Anna M\u00fcller", "other", 6),
        ("2027-01-01", "Chen Wei", "birthday", 37), ("2027-01-01", "Jos\u00e9 Ram\u00edrez", "birthday", 52),
        ("2027-01-01", "nobody@example.net", "anniversary", None)]
    assert out["dates"][4] == {"date": "2026-02-28", "weekday": "Saturday", "name": "Dr. Anna M\u00fcller",
                               "kind": "birthday", "file": "apple.vcf", "since": 1988, "turns": 38}
    assert out["dates"][8]["label"] == "Met at the party"
    assert out["contacts_without_a_birthday"] == 2  # Plumbing Ltd, and nobody@, who has only an anniversary
    assert "contacts_without_a_birthday" not in tools["contact_birthdays"](kinds=["anniversary"])


def test_the_window_runs_into_next_year(tools):
    out = tools["contact_birthdays"](**{"from": "2027-12-20", "days": 14, "kinds": ["birthday", "anniversary"]})
    assert [(d["date"], d["name"]) for d in out["dates"]] == [("2027-12-20", "Chen Wei"), ("2028-01-01", "Chen Wei"),
                                                              ("2028-01-01", "Jos\u00e9 Ram\u00edrez"),
                                                              ("2028-01-01", "nobody@example.net")]
    leap = tools["contact_birthdays"](**{"from": "2028-02-28", "days": 2, "kinds": ["birthday"]})
    assert [d["date"] for d in leap["dates"]] == ["2028-02-29"]


def test_birthdays_default_to_the_next_30_days(tools):
    out = tools["contact_birthdays"]()
    today = dt.date.today()
    assert out["from"] == today.isoformat() and out["to"] == (today + dt.timedelta(days=29)).isoformat()


@pytest.mark.parametrize("args, message", [
    ({"from": "23.12.2026"}, "from"), ({"from": "2026-02-30"}, "from"), ({"from": 20261223}, "from"), ({"from": "20261223"}, "from"),
    ({"days": 0}, "days"), ({"days": 400}, "days"), ({"kinds": ["holiday"]}, "kinds"), ({"kinds": "birthday"}, "kinds"),
])
def test_bad_birthday_arguments(tools, args, message):
    assert message in tools["contact_birthdays"](**args)["error"]


def test_errors_come_back_as_answers(tools, contacts, monkeypatch):
    assert tools["contact_search"](file="nope")["error"].startswith("no ")
    monkeypatch.setattr(contacts, "search", lambda *args: 1 / 0)
    assert tools["contact_search"]()["error"] == "contact_search failed: division by zero"


def test_empty_and_unknown_arguments_count_as_not_given(tools):
    plain = tools["contact_birthdays"](**{"from": "2026-12-23"}, days=366)
    assert plain["total"] > 0
    assert tools["contact_birthdays"](**{"from": " 2026-12-23 "}, days=366.0, kinds=[], file="", limit=None, unknown=1) == plain


# --- Files, safety and limits ------------------------------------------------------------------------------

def test_files_hidden_folders_and_links(plugin, tmp_path):
    _write(tmp_path / "a/all.vcf", GOOGLE)
    _write(tmp_path / "b/all.vcf", V4)
    _write(tmp_path / "b/.hidden/x.vcf", APPLE)
    _write(tmp_path / "b/.dot.vcf", APPLE)
    _write(tmp_path / "b/notes.txt", APPLE)
    (tmp_path / "b/link.vcf").symlink_to(_write(tmp_path / "elsewhere/secret.vcf", APPLE))
    tools = _tools(plugin, tmp_path / "a", tmp_path / "b", tmp_path / "missing")
    out = tools["contact_search"]()
    assert [f["file"] for f in out["files"]] == ["all.vcf", "all (2).vcf"] and out["total"] == 4
    assert out["problems"] == [f"{tmp_path / 'missing'}: no such file or folder"]
    assert [c["name"] for c in tools["contact_search"](file="all (2).vcf")["contacts"]] == [
        "Chen Wei", "nobody@example.net", "Plumbing Ltd"]
    assert "no configured file" in tools["contact_search"](file="nope.vcf")["error"]
    twice = _tools(plugin, tmp_path / "a/all.vcf", tmp_path / "a")["contact_search"]()
    assert twice["files"] == [{"file": "all.vcf", "contacts": 1}]


def test_what_the_settings_name_is_read_whatever_its_name(plugin, tmp_path):
    """Folders are filtered inside; a file or folder the user names is not, also when it is hidden or a link."""
    any_name, hidden = _write(tmp_path / "1/any.data", GOOGLE), _write(tmp_path / "2/.s.vcf", GOOGLE)
    link, linked, dotted = tmp_path / "l.data", tmp_path / "linked", tmp_path / ".dotted"
    link.symlink_to(_write(tmp_path / "3/s.vcf", GOOGLE))
    linked.symlink_to(_write(tmp_path / "4/s.vcf", GOOGLE).parent, target_is_directory=True)
    for name in ("s.vcf", ".s.vcf", "s.data", ".in/s.vcf"):
        _write(dotted / name, GOOGLE)
        _write(tmp_path / "4" / name, GOOGLE)
    (dotted / "link.vcf").symlink_to(tmp_path / "3/s.vcf")
    out = _tools(plugin, any_name, hidden, link, dotted, linked)["contact_search"]()
    assert [f["file"] for f in out["files"]] == ["any.data", ".s.vcf", "l.data", "s.vcf", "s (2).vcf"]
    assert "problems" not in out


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes on this system")
def test_a_named_pipe_is_reported_and_never_waited_for(plugin, tmp_path):
    _write(tmp_path / "a/x.vcf", GOOGLE)
    os.mkfifo(tmp_path / "a/pipe.vcf")
    tools, done = _tools(plugin, tmp_path / "a"), {}
    calls = {"contact_search": {}, "contact_birthdays": {}}

    def call():
        done.update({name: tools[name](**args) for name, args in calls.items()})

    thread = threading.Thread(target=call, daemon=True)  # opening the pipe would wait for a writer
    thread.start()
    thread.join(10)
    assert done, "a tool waits for the pipe"
    for out in done.values():
        assert out["files"] == [{"file": "x.vcf", "contacts": 1}]
        assert out["problems"] == ["pipe.vcf: not a regular file, not read"]


def test_a_carddav_folder_is_summed_up(plugin, tmp_path):
    for n in range(60):
        _write(tmp_path / f"dav/{n:03d}.vcf", f"BEGIN:VCARD\nFN:Person {n}\nEND:VCARD\n")
    _write(tmp_path / "dav/empty.vcf", "nothing")
    out = _tools(plugin, tmp_path / "dav")["contact_search"](name="person 7")
    assert out["files"] == [{"files": 61, "contacts": 60}] and out["total"] == 6  # 7, 17, ... 57
    assert out["problems"] == ["empty.vcf: no vCards in it"]


def test_windows1252_files(plugin, tmp_path):
    tools = _tools(plugin, _write(tmp_path / "old.vcf", "BEGIN:VCARD\nFN:M\u00fcller\nEND:VCARD".encode("cp1252")))
    out = tools["contact_search"](name="muller")
    assert out["files"] == [{"file": "old.vcf", "contacts": 1, "read_as": "windows-1252"}]


def test_reads_nothing_but_vcards_and_writes_nothing(plugin, folder, monkeypatch):
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")}

    def no_network(*args, **kwargs):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    tools = _tools(plugin, folder)
    assert tools["contact_search"](name="anna")["total"] == 1
    assert tools["contact_birthdays"](days=366)["total"] > 0
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.rglob("*")} == before
    assert sorted(p.name for p in folder.iterdir()) == ["apple.vcf", "google.vcf", "outlook.vcf", "v4.vcard"]


def test_large_files_are_skipped(plugin, contacts, tmp_path, monkeypatch):
    monkeypatch.setattr(contacts, "MAX_FILE_BYTES", 100)
    out = _tools(plugin, _write(tmp_path / "big.vcf", APPLE))["contact_search"]()
    assert out["total"] == 0 and "larger than" in out["problems"][0]


def test_long_answers_are_shortened(plugin, contacts, tmp_path):
    card = "BEGIN:VCARD\nFN:P{n}\n" + "".join(f"EMAIL:a{i}@x.example\n" for i in range(30)) + "NOTE:" + "word " * 500 + "\nEND:VCARD\n"
    tools = _tools(plugin, _write(tmp_path / "many.vcf", "".join(card.format(n=n) for n in range(100))))
    out = tools["contact_search"](limit=100, details=True)
    assert len(json.dumps(out, ensure_ascii=False)) <= contacts.MAX_RESULT and "shortened" in out
    one = tools["contact_search"](limit=1)["contacts"][0]
    assert len(one["email"]) == 21 and one["email"][-1] == "and 10 more" and len(one["note"]) == 301


def test_hostile_files_stay_fast(plugin, tmp_path):
    hostile = {
        "begins.vcf": "BEGIN:VCARD\n" * 300_000,
        "ends.vcf": "END:VCARD\n" * 300_000,
        "folded.vcf": "BEGIN:VCARD\nNOTE:x\n" + " y\n" * 500_000 + "END:VCARD\n",
        "qp.vcf": "BEGIN:VCARD\nNOTE;ENCODING=QUOTED-PRINTABLE:" + "=41=\n" * 300_000 + "END:VCARD\n",
        "params.vcf": "BEGIN:VCARD\nTEL" + ";TYPE=" + ",".join(["X"] * 300_000) + ":1\nEND:VCARD\n",
        "quotes.vcf": 'BEGIN:VCARD\nTEL;X="' + "a" * 1_000_000 + ":1\nEND:VCARD\n",
        "escapes.vcf": "BEGIN:VCARD\nN:" + "\\;" * 500_000 + "\nADR:" + ";" * 500_000 + "\nEND:VCARD\n",
        "photo.vcf": "BEGIN:VCARD\nFN:P\nPHOTO;ENCODING=b:" + "A" * 2_000_000 + "\nEND:VCARD\n",
        "media.vcf": "BEGIN:VCARD\nX-A:" + " " * 1_000_000 + "\nX-B:data:" + "image" * 200_000 + "\nEND:VCARD\n",
        "agent.vcf": "BEGIN:VCARD\n" + ("AGENT:" + "BEGIN\\" * 15_000 + "\n") * 20 + "END:VCARD\n",
        "nul.vcf": "\x00" * 1_000_000,
        "props.vcf": "BEGIN:VCARD\n" + "EMAIL:a@b\n" * 200_000 + "END:VCARD\n",
    }
    folder = tmp_path / "hostile"
    for name, text in hostile.items():
        _write(folder / name, text)
    tools = _tools(plugin, folder)
    start = time.monotonic()
    out = tools["contact_search"](text="zzz")
    birthdays = tools["contact_birthdays"](days=366)
    found = tools["contact_search"](limit=100, details=True)
    assert time.monotonic() - start < 60
    assert "error" not in out and "error" not in birthdays and "error" not in found
    assert len(out["files"]) == len(hostile)


# --- Real files -------------------------------------------------------------------------------------------

def _real_files():
    roots = [Path(p) for p in os.environ.get("VCARD_CONTACTS_REAL", "").split(os.pathsep) if p]
    return sorted({p for root in roots for p in ([root] if root.is_file() else
                                                  [*root.rglob("*.vcf"), *root.rglob("*.vcard")])})


@pytest.mark.skipif(not _real_files(), reason="set VCARD_CONTACTS_REAL to compare real files with vobject")
def test_real_files_agree_with_vobject(vcard):
    vobject = pytest.importorskip("vobject")
    compared, unreadable = 0, []
    for path in _real_files():
        text, _ = vcard.decode(path.read_bytes())
        ours, _ = vcard.parse(text)
        try:
            theirs = list(vobject.readComponents(text, ignoreUnreadable=True))
        except Exception:
            unreadable.append(path.name)
            continue  # vobject cannot read it at all (for example Lotus Notes' BEGIN:vCard with PROFILE)
        assert len(ours) == len(theirs), path
        for mine, other in zip(ours, theirs):
            for name in ("FN", "EMAIL", "TEL", "TITLE", "NOTE", "BDAY", "URL", "N", "ADR"):
                props = mine.all(name)
                lines = other.contents.get(name.lower(), [])
                assert len(props) == len(lines), (path, name)
                for prop, line in zip(props, lines):
                    # vobject stops a quoted-printable value at its first soft line break and loses the rest.
                    truncated = prop.params.get("ENCODING") == ["QUOTED-PRINTABLE"]
                    if name in ("N", "ADR"):
                        value = line.value
                        parts = ([value.family, value.given, value.additional, value.prefix, value.suffix]
                                 if name == "N" else
                                 [value.box, value.extended, value.street, value.city, value.region, value.code,
                                  value.country])
                        expected = [" ".join((p if isinstance(p, list) else [p])).split() for p in parts]
                        got = [" ".join(p).split() for p in (vcard.structured(prop.value) + [[]] * 7)[:len(parts)]]
                        if truncated:
                            got, expected = (" ".join(word for part in parts for word in part) for parts in (got, expected))
                            assert got.startswith(expected), (path, name)
                        else:
                            assert got == expected, (path, name)
                        compared += 1
                        continue
                    mine_text = " ".join(vcard.unescape(prop.value).split())
                    other_text = " ".join(str(line.value).replace("\\:", ":").split())
                    if truncated:
                        assert mine_text.startswith(other_text), (path, name)
                    else:
                        assert mine_text == other_text, (path, name)
                    compared += 1
    print(f"\n{compared} values agree in {len(_real_files()) - len(unreadable)} files; vobject cannot read {unreadable}")
    assert compared
