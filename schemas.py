"""What the model can pass to each tool."""

from typing import Literal

from hermes_sdk import ToolParams
from pydantic import Field, model_validator

from .contacts import KINDS

MAX_ARGUMENT_CHARS = 200


def _words(description: str):
    return Field(None, max_length=MAX_ARGUMENT_CHARS, description=description)


class _Params(ToolParams, extra="ignore", str_strip_whitespace=True):
    @model_validator(mode="before")
    @classmethod
    def _leave_out_empty(cls, values):
        """Models send null or "" for an argument they do not use."""
        return {key: value for key, value in values.items()
                if value is not None and not (isinstance(value, str) and not value.strip())}


class Search(_Params):
    name: str | None = _words("Words of the name or nickname.")
    email: str | None = _words("Part of an e-mail address.")
    phone: str | None = _words("A phone number or part of it, in any format: +1 905 555 1234 also finds 905-555-1234.")
    organization: str | None = _words("Words of the organization or job title.")
    place: str | None = _words("Words of a postal address, such as a city or country.")
    category: str | None = _words("A group or category the contact is in.")
    text: str | None = _words("Words that must all appear somewhere in the contact.")
    details: bool = Field(False, description=(
        "Every property of the contact, instead of the usual ones and a short note. The contents of photos, logos, "
        "sounds and keys are never shown."))
    file: str | None = _words("Only this .vcf file, named as the results list it.")
    limit: int = Field(20, ge=1, le=100, description="Default 20.")
    offset: int = Field(0, ge=0, le=1_000_000, description="Pass next_offset back to read on.")


class Birthdays(_Params):
    start: str | None = Field(None, alias="from", max_length=MAX_ARGUMENT_CHARS, description="First day, YYYY-MM-DD. Default: today.")
    days: int = Field(30, ge=1, le=366, description="How many days. Default 30.")
    kinds: list[Literal[*KINDS]] | None = Field(None, description="birthday, anniversary, other (labelled dates). Default: all.")
    file: str | None = _words("Only this .vcf file, named as the results list it.")
    limit: int = Field(20, ge=1, le=100, description="Default 20.")
    offset: int = Field(0, ge=0, le=1_000_000, description="Pass next_offset back to read on.")
