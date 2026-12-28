"""Tool schemas the model reads."""

from .contacts import KINDS

_PAGE = {
    "limit": {"type": "integer", "minimum": 1, "maximum": 100, "description": "Default 20."},
    "offset": {"type": "integer", "minimum": 0, "description": "Pass next_offset back to read on."},
}
_FILE = {"file": {"type": "string", "description": "Only this .vcf file, named as the results list it."}}

CONTACT_SEARCH = {
    "name": "contact_search",
    "description": (
        "Find people and organizations in the user's address book (vCard .vcf files exported from Apple Contacts, "
        "Google Contacts, Outlook, Android, Thunderbird, Nextcloud and others), by name: their e-mail addresses, "
        "phone numbers, postal addresses, organization, birthday and notes. All filters given must match; words "
        "match regardless of case and accents."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "name": {"type": "string", "description": "Words of the name or nickname."},
            "email": {"type": "string", "description": "Part of an e-mail address."},
            "phone": {"type": "string",
                      "description": "A phone number or part of it, in any format: +1 905 555 1234 also finds "
                                     "905-555-1234."},
            "organization": {"type": "string", "description": "Words of the organization or job title."},
            "place": {"type": "string", "description": "Words of a postal address, such as a city or country."},
            "category": {"type": "string", "description": "A group or category the contact is in."},
            "text": {"type": "string", "description": "Words that must all appear somewhere in the contact."},
            "details": {"type": "boolean",
                        "description": "Every property of the contact, instead of the usual ones and a short note. "
                                       "The contents of photos, logos, sounds and keys are never shown."},
            **_FILE,
            **_PAGE,
        },
    },
}

CONTACT_BIRTHDAYS = {
    "name": "contact_birthdays",
    "description": (
        "Birthdays and anniversaries in the user's address book that come up in a period, in date order, with the "
        "age someone turns when the year is known. 29 February falls on 28 February in other years."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "from": {"type": "string", "description": "First day, YYYY-MM-DD. Default: today."},
            "days": {"type": "integer", "minimum": 1, "maximum": 366, "description": "How many days. Default 30."},
            "kinds": {"type": "array", "items": {"type": "string", "enum": list(KINDS)},
                      "description": "birthday, anniversary, other (labelled dates). Default: all."},
            **_FILE,
            **_PAGE,
        },
    },
}
