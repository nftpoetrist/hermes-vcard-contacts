# hermes-vcard-contacts

A [Hermes Agent](https://github.com/NousResearch/hermes-agent) plugin for **vCard address books**: the `.vcf`
files that Apple Contacts, Google Contacts, Outlook, Android, Thunderbird, Nextcloud and other CardDAV
servers export. The agent can look up a person's e-mail address, phone number or postal address, and list
the birthdays and anniversaries coming up.

Everything is read on your machine, read-only, with Python's standard library. Nothing is sent anywhere and
no account is needed. This plugin is not affiliated with any of the programs or services named here.

## Tools

| Tool | What it does |
|---|---|
| `contact_search` | Contacts by name or nickname, part of an e-mail address, a phone number in any format, organization or job title, place, category, or words anywhere. Results show the e-mail addresses, numbers and postal addresses with their types (home, work, cell...), organization, birthday, anniversary, nickname, categories, web addresses and a short note. `details` shows every property, but never the contents of photos, logos, sounds and keys. |
| `contact_birthdays` | Birthdays, anniversaries and other labelled dates in a period (default: the next 30 days), in date order, with the weekday and the age someone turns or the number of years, when the year is known. |

Questions they answer: "What is Anna's work e-mail?", "Whose number is +44 20 7946 0018?", "Who do I know in
Toronto?", "Whose birthdays are in the next two weeks?", "How old does Bob turn?"

They are offered to the model only while at least one path is configured.

## Install

```bash
hermes plugins install vcard-contacts --enable
```

Hermes Agent 1.1.0 or later is needed.

## Configure

```yaml
plugins:
  entries:
    vcard-contacts:
      settings:
        paths:                  # .vcf files, or folders to look for them in
          - ~/Documents/contacts.vcf
          - ~/.local/share/contacts   # for example a folder that vdirsyncer keeps in sync
```

A file named in `paths` is read whatever its name, and a folder named there is looked through whatever its name,
also when they are hidden or symbolic links. In these folders and their subfolders, the files read are those
ending in `.vcf` and `.vcard`; the hidden folders, hidden files and symbolic links in them are skipped. A file
reached by two paths is read once. Anything that is not a regular file, such as a named pipe, is reported and not
read.

To export: Apple Contacts, select all and File > Export > Export vCard; Google Contacts, Export > vCard; Outlook,
save contacts as vCard files; Android, Contacts > Export. A folder with one file per contact, as CardDAV sync
tools keep it, works too; the result then sums the files up in one line.

## How it reads a .vcf file

- vCard 2.1, 3.0 and 4.0. Folded lines are joined. vCard 2.1's quoted-printable values are decoded in the
  character set the property names (Outlook writes ISO-8859-1), including the soft line breaks that continue
  a value on the next line. Escapes such as `\n`, `\,` and `\;` are undone.
- Types are read as each version writes them: `TEL;WORK;VOICE`, `TEL;TYPE=work,voice`,
  `TEL;TYPE="voice,home"` and `PREF=1`. Apple's labels (`item1.X-ABLabel`) become the type of the property
  they belong to, and its custom dates (`X-ABDATE`) are anniversaries or other dates by their label.
- Names come from `FN`; without it, from `N`; then the organization; then the first e-mail address or number.
  Name parts with several values (`N:Doe;John;Q.,R.;;`) are each kept.
- Birthdays as `1988-02-29`, `19880229`, `--0229` (no year, vCard 4.0) and Apple's year-less dates
  (`X-APPLE-OMIT-YEAR`). Anniversaries from `ANNIVERSARY` and the `X-ANNIVERSARY`, `X-MS-ANNIVERSARY` and
  `X-EVOLUTION-ANNIVERSARY` that Outlook, Evolution and others write. 29 February falls on 28 February in
  other years.
- The values of `PHOTO`, `LOGO`, `SOUND` and `KEY` are never kept, so no search matches them and no result shows
  them, whatever their form: base64, a `data:` URI, a web link, a file path or plain text. `details` shows only
  that the property is there, with its type and length.
- The same holds for base64 and for `data:` media under any other name (Outlook's `X-MS-CARDPICTURE`), and for a
  whole card written inside `AGENT`. Other values, such as a web link in `URL` or in a program's own `X-`
  property, are ordinary text: searches match them and `details` shows them.
- A card inside another (vCard 2.1's `AGENT`) belongs to that property, not to the address book.
- Files are read as UTF-8, or as Windows-1252 when they are not valid UTF-8 (the result says so). UTF-16
  with a byte-order mark works too. Damaged lines and cards without `END:VCARD` are reported with their line.

Words match regardless of case and accents, so `muller` finds Müller. A phone number matches when its digits
appear in the contact's number, or when the contact's number written without the country code ends the one
asked for: `+1 905 555 1234` finds `905-555-1234`, and `+44 20 7946 0018` finds `020 7946 0018`.

## Limits

Each call reads at most 2,000 files, 64 MB per file and 256 MB in all, for at most 60 seconds, and answers
with at most about 120,000 characters; anything left out is reported. A card keeps at most 5,000 properties
and a value at most 100,000 characters. Nothing is kept between calls.

## Tests

The plugin is written with Hermes's plugin SDK, `hermes_sdk`, which comes with Hermes Agent 1.1.0 and later and is not on
PyPI. Point `PYTHONPATH` at a Hermes Agent checkout, in a Python that has `pytest` and `pydantic`:

```bash
PYTHONPATH=/path/to/hermes-agent python -m pytest -c tests/pytest.ini tests
```

Set `VCARD_CONTACTS_REAL` to `.vcf` files or folders to also read real files and compare the names, e-mail
addresses, numbers, postal addresses, titles, notes, birthdays and web addresses with the
[`vobject`](https://pypi.org/project/vobject/) package. On the sample files of the ez-vcard project (Android,
BlackBerry, Evolution, Gmail, iPhone, Mac Address Book, Outlook 2003 and 2007, Thunderbird, the RFC 2426 and
RFC 6350 examples) and one from `vobject`'s own tests, 239 values in 17 files agree. Where `vobject` stops a quoted-printable value
at its first soft line break, the part it keeps agrees. `vobject` cannot read the Lotus Notes sample; this
plugin's reading of it was checked by hand.

## License

MIT
