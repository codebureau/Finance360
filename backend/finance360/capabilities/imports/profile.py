"""An Import profile: data, validated against a JSON Schema on load (ADR-0036 section 1).

The counterpart of a Document profile (ADR-0024) for a column file. It is data, so a shipped
profile, a saved one and a proposal are one format, and none can contain behaviour. Matching is
closed and exact (header text after trimming and case-folding; no regular expressions, no fuzzy
matching, no position-based columns). New freedom is a schema key plus code, never profile
behaviour.

**A profile holds no values and no personal text.** Header wording and Type wording are its only
free text, and a run of six digits (or nine once spaces and dashes are removed) in any of it is
refused, on save and on load, by the guard Document profiles use (``core.figures``).

Pure: no database, no I/O.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

import jsonschema

from finance360.capabilities.imports import targets
from finance360.core.figures import has_identifier_run
from finance360.core.money import CURRENCY_EXPONENTS

#: The closed list of date formats (ADR-0036 section 1). Month-first is not here and never will be
#: without an ADR: ``03/04/2026`` must never be guessed.
DATE_FORMATS = ("YYYY-MM-DD", "DD/MM/YYYY", "D MMM YYYY", "DD-MMM-YYYY", "DD/MM/YY")
SYMBOLS = ("$", "A$")
MAX_JSON = 100_000

_KEY = {"type": "string", "pattern": r"^[a-z][a-z0-9_.-]{0,63}$"}
_TEXT = {"type": "string", "minLength": 1, "maxLength": 120}
_COLUMN = {
    "type": "object",
    "additionalProperties": False,
    "required": ["header"],
    "properties": {"header": _TEXT},
}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["key", "version", "title", "target", "recognise", "currency", "columns", "types"],
    "properties": {
        "key": _KEY,
        "version": {"type": "integer", "minimum": 1},
        "title": _TEXT,
        "target": _KEY,
        "recognise": {
            "type": "object",
            "additionalProperties": False,
            "required": ["header"],
            "properties": {
                "header": {"type": "array", "minItems": 1, "maxItems": 20, "items": _TEXT}
            },
        },
        "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
        "columns": {
            "type": "object",
            "additionalProperties": False,
            "required": ["date", "type", "amount"],
            "properties": {
                "date": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["header", "formats"],
                    "properties": {
                        "header": _TEXT,
                        "formats": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": len(DATE_FORMATS),
                            "uniqueItems": True,
                            "items": {"enum": list(DATE_FORMATS)},
                        },
                    },
                },
                "type": _COLUMN,
                "amount": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "signed": _COLUMN,
                        "debit_credit": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["debit", "credit"],
                            "properties": {"debit": _COLUMN, "credit": _COLUMN},
                        },
                        "symbol": {"enum": list(SYMBOLS)},
                        "negate": {"type": "boolean"},
                    },
                    # exactly one of the two layouts
                    "oneOf": [{"required": ["signed"]}, {"required": ["debit_credit"]}],
                },
                "description": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["header"],
                    "properties": {"header": _TEXT, "skip": {"type": "boolean"}},
                },
            },
        },
        "types": {
            "type": "object",
            "minProperties": 1,
            "maxProperties": 100,
            "propertyNames": {"minLength": 1, "maxLength": 120},
            "additionalProperties": _KEY,
        },
        "skip": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "blank": {"type": "boolean"},
                "undated": {"type": "boolean"},
                "zero_amount": {"type": "boolean"},
                "types": {"type": "array", "maxItems": 100, "items": _TEXT},
            },
        },
    },
}


class ProfileError(Exception):
    """The profile is not valid. The message names a key or a path, never anything the profile's
    text said."""


def norm(text: str) -> str:
    """How headers and Type wording are compared: trimmed, case-folded, runs of spaces collapsed.
    Nothing else is ignored (punctuation matters here, unlike a Document profile's labels)."""
    return " ".join(text.casefold().split())


@dataclass(frozen=True)
class DateColumn:
    header: str
    formats: tuple[str, ...]


@dataclass(frozen=True)
class AmountColumns:
    """One signed column, or a debit and a credit column. ``negate`` is for ``signed`` only."""

    signed: str | None
    debit: str | None
    credit: str | None
    symbol: str | None = None
    negate: bool = False


@dataclass(frozen=True)
class SkipRules:
    blank: bool = False
    undated: bool = False
    zero_amount: bool = False
    #: Normalised wording of Types to ignore.
    types: frozenset[str] = frozenset()


@dataclass(frozen=True)
class ImportProfile:
    key: str
    version: int
    title: str
    target: str
    #: Header wording that must all be present on the first non-blank row (as written).
    recognise: tuple[str, ...]
    currency: str
    date: DateColumn
    type_header: str
    amount: AmountColumns
    #: The Description header, when the profile locates one (skipped for ``super_transactions``).
    description_header: str | None
    #: ``(normalised wording, target kind)``, in profile order.
    types: tuple[tuple[str, str], ...]
    skip: SkipRules
    #: The profile exactly as validated (the JSON it was loaded from), to show and to copy. Not part
    #: of what makes two profiles equal.
    raw: dict[str, Any] = field(default_factory=lambda: {}, compare=False, repr=False)

    def kind_of(self, wording: str) -> str | None:
        return dict(self.types).get(norm(wording))

    def headers(self) -> tuple[str, ...]:
        """Every header the profile reads, as written."""
        a = self.amount
        found = [self.date.header, self.type_header]
        found += [h for h in (a.signed, a.debit, a.credit, self.description_header) if h]
        return tuple(found)


def load_profile(raw: object) -> ImportProfile:
    """Validate ``raw`` (parsed JSON) and return the profile. Raises ``ProfileError``."""
    try:
        jsonschema.validate(raw, SCHEMA)
    except jsonschema.ValidationError as error:
        where = "/".join(str(p) for p in error.absolute_path) or "(top)"
        raise ProfileError(f"The profile is not valid at {where}: {error.validator}.") from None
    data: dict[str, Any] = raw  # type: ignore[assignment]  # validated above
    cols: dict[str, Any] = data["columns"]
    amount: dict[str, Any] = cols["amount"]
    dc: dict[str, Any] | None = amount.get("debit_credit")
    signed: dict[str, Any] | None = amount.get("signed")
    skip: dict[str, Any] = data.get("skip", {})
    description: dict[str, Any] | None = cols.get("description")
    profile = ImportProfile(
        key=data["key"],
        version=data["version"],
        title=data["title"],
        target=data["target"],
        recognise=tuple(data["recognise"]["header"]),
        currency=data["currency"],
        date=DateColumn(cols["date"]["header"], tuple(cols["date"]["formats"])),
        type_header=cols["type"]["header"],
        amount=AmountColumns(
            signed=signed["header"] if signed else None,
            debit=dc["debit"]["header"] if dc else None,
            credit=dc["credit"]["header"] if dc else None,
            symbol=amount.get("symbol"),
            negate=bool(amount.get("negate", False)),
        ),
        description_header=description["header"] if description else None,
        types=tuple((norm(wording), kind) for wording, kind in data["types"].items()),
        skip=SkipRules(
            blank=bool(skip.get("blank", False)),
            undated=bool(skip.get("undated", False)),
            zero_amount=bool(skip.get("zero_amount", False)),
            types=frozenset(norm(t) for t in skip.get("types", [])),
        ),
        raw=copy.deepcopy(dict(data)),
    )
    _check(profile, description_skip=bool(description and description.get("skip", False)))
    return profile


def _check(profile: ImportProfile, *, description_skip: bool) -> None:
    where = f"The profile {profile.key!r}"
    if profile.currency not in CURRENCY_EXPONENTS:
        raise ProfileError(f"{where} names a currency Finance360 does not know.")
    if profile.amount.negate and profile.amount.signed is None:
        raise ProfileError(f"{where} negates a debit and credit amount, which has no one sign.")
    phrases = [
        profile.key,  # the key and title are shown in Settings too: no value in them either
        profile.title,
        *profile.recognise,
        *profile.headers(),
        *(w for w, _ in profile.types),
        *profile.skip.types,
    ]
    for phrase in phrases:
        if has_identifier_run(phrase):
            raise ProfileError(
                f"{where} has wording with a run of six or more digits; a profile holds no values."
            )
        if not norm(phrase):
            raise ProfileError(f"{where} has a header or Type with no text.")
    headers = [norm(h) for h in profile.headers()]
    if len(set(headers)) != len(headers):
        raise ProfileError(f"{where} reads one header as two columns.")
    recognised = {norm(h) for h in profile.recognise}
    if len(recognised) != len(profile.recognise):
        raise ProfileError(f"{where} repeats a recognise header.")
    if missing := [h for h in headers if h not in recognised]:
        raise ProfileError(
            f"{where} reads {len(missing)} header(s) that its recognise.header does not list: "
            "recognising a file must guarantee it can be read."
        )
    target = targets.get(profile.target)
    if target is None:
        raise ProfileError(f"{where} names an unknown target {profile.target!r}.")
    if (
        profile.description_header is not None
        and not target.keeps_description
        and not description_skip
    ):
        raise ProfileError(
            f"{where} reads a Description, which target {target.key!r} never stores: "
            'set "skip": true.'
        )
    kinds = target.kind_names()
    seen: set[str] = set()
    for wording, kind in profile.types:
        if kind not in kinds:
            raise ProfileError(
                f"{where} maps a Type to {kind!r}, which target {target.key!r} does not have."
            )
        if wording in seen:
            raise ProfileError(f"{where} maps one Type wording twice.")
        seen.add(wording)
    if overlap := seen & profile.skip.types:
        raise ProfileError(f"{where} both maps and skips {len(overlap)} Type wording(s).")
