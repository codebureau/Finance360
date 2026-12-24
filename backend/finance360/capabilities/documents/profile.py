"""A Document profile: data, validated against a JSON Schema on load (ADR-0024 section 3).

Data, not code, so a shipped profile, a saved profile and an AI proposal are one format and a
proposal cannot contain behaviour. The matcher and its vocabulary are code and closed: ``pair`` is
one of ``PAIRS`` and a new rule is added there as code plus a schema value, never as profile
freedom.

**A profile holds no values and no personal text.** A label, a phrase or a section marker that
contains a run of ``MAX_DIGIT_RUN`` or more digits is invalid, so a name, an ABN or an account
number cannot be saved inside a profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import jsonschema

from finance360.capabilities.documents.text import normalise
from finance360.core.figures import has_identifier_run

TYPES = ("money", "fy", "text", "date")
#: What a table column's cells can be (ADR-0034 section 2).
COLUMN_TYPES = ("text", "money", "decimal", "percent", "signed_percent")
#: The most rows a table reads and the most columns a table may have (ADR-0034 section 1).
MAX_ROWS = 100
MAX_COLUMNS = 12
#: The closed set of pairing rules (ADR-0024 section 3). ``below`` is added only if a real sample
#: needs it.
PAIRS = ("same_row", "next_line", "in_sentence")
#: The most a field's ``nth`` may ask for (ADR-0035 section 3).
MAX_NTH = 5
MAX_DIGIT_RUN = 6
#: The most decimal places of a band's ``from`` and ``to`` (ADR-0039 section 1).
BAND_DECIMALS = 3

_KEY = {"type": "string", "pattern": r"^[a-z][a-z0-9_.-]{0,63}$"}
_TEXT = {"type": "string", "minLength": 1, "maxLength": 120}

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["key", "version", "title", "target", "claim", "fields"],
    "properties": {
        "key": _KEY,
        "version": {"type": "integer", "minimum": 1},
        "title": _TEXT,
        "target": _KEY,
        "claim": {"type": "array", "minItems": 1, "maxItems": 20, "items": _TEXT},
        "sections": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["key", "start"],
                "properties": {"key": _KEY, "start": _TEXT, "end": _TEXT},
            },
        },
        "fields": {
            "type": "array",
            "minItems": 1,
            "maxItems": 100,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["key", "type", "labels", "pair"],
                "properties": {
                    "key": _KEY,
                    "type": {"enum": list(TYPES)},
                    "labels": {"type": "array", "minItems": 1, "maxItems": 10, "items": _TEXT},
                    "section": _KEY,
                    "pair": {"enum": list(PAIRS)},
                    "required": {"type": "boolean"},
                    "absent_means_zero": {"type": "boolean"},
                    "negative_ok": {"type": "boolean"},
                    "printed_negative": {"type": "boolean"},
                    "nth": {"type": "integer", "minimum": 1, "maximum": MAX_NTH},
                    "band": {
                        "type": "object",
                        "additionalProperties": False,
                        "properties": {
                            "from": {"type": "number", "minimum": 0, "maximum": 1},
                            "to": {"type": "number", "minimum": 0, "maximum": 1},
                        },
                    },
                    "repeats": {"type": "boolean"},
                    "zero_in_sums": {"type": "boolean"},
                },
            },
        },
        "sums": {
            "type": "array",
            "maxItems": 20,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["total", "plus"],
                "properties": {
                    "total": _KEY,
                    "plus": {"type": "array", "minItems": 1, "maxItems": 20, "items": _KEY},
                    "minus": {"type": "array", "maxItems": 20, "items": _KEY},
                },
            },
        },
        "tables": {
            "type": "array",
            "maxItems": 10,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["key", "columns"],
                "properties": {
                    "key": _KEY,
                    "required": {"type": "boolean"},
                    "section": _KEY,
                    "end": {"type": "array", "maxItems": 10, "items": _TEXT},
                    "columns": {
                        "type": "array",
                        "minItems": 1,
                        "maxItems": MAX_COLUMNS,
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["key", "header"],
                            # A skipped column takes a key and a header only; any other column
                            # needs a type (ADR-0035 section 1).
                            "if": {"properties": {"skip": {"const": True}}, "required": ["skip"]},
                            "then": {
                                "not": {"anyOf": [{"required": ["type"]}, {"required": ["map"]}]}
                            },
                            "else": {"required": ["type"]},
                            "properties": {
                                "key": _KEY,
                                "skip": {"type": "boolean"},
                                "type": {"enum": list(COLUMN_TYPES)},
                                "header": {
                                    "type": "array",
                                    "minItems": 1,
                                    "maxItems": 10,
                                    "items": _TEXT,
                                },
                                "map": {
                                    "type": "array",
                                    "maxItems": 100,
                                    "items": {
                                        "type": "object",
                                        "additionalProperties": False,
                                        "required": ["text", "to"],
                                        "properties": {"text": _TEXT, "to": _KEY},
                                    },
                                },
                            },
                        },
                    },
                },
            },
        },
    },
}


class ProfileError(ValueError):
    """The profile is not valid. The message names a key or path, never a value."""


@dataclass(frozen=True)
class Section:
    key: str
    start: str
    end: str | None = None


@dataclass(frozen=True)
class FieldSpec:
    key: str
    type: str
    labels: tuple[str, ...]
    pair: str
    section: str | None = None
    required: bool = False
    absent_means_zero: bool = False
    negative_ok: bool = False
    #: The label may appear on several rows (such as one per leave payment): every row is read and
    #: the amounts are added (text rows are joined), each row kept for the trace.
    repeats: bool = False
    #: A row the document does not state counts as zero in a sum, instead of skipping the check.
    #: The field itself stays "not found": nothing is filled for it.
    zero_in_sums: bool = False
    #: The document prints this amount negative (or in brackets); the form holds it positive. A
    #: positive print fails the field (``not_negative``) (ADR-0035 section 2).
    printed_negative: bool = False
    #: Take the nth figure paired to the label, not the first word (ADR-0035 section 3).
    nth: int | None = None
    #: Only the words whose left edge is in ``(from, to)`` as fractions of the page width are
    #: matched (ADR-0039). ``None``: the whole Line, as ever. Geometry, so floats are allowed.
    band: tuple[float, float] | None = None


@dataclass(frozen=True)
class SumSpec:
    total: str
    plus: tuple[str, ...]
    #: Parts subtracted: ``total = sum(plus) - sum(minus)`` (ADR-0034 section 5).
    minus: tuple[str, ...] = ()


@dataclass(frozen=True)
class ColumnSpec:
    """One column of a table: its cells' type, the header wording that locates it, and (for a
    column the target gives a vocabulary) the wording-to-label ``map``."""

    key: str
    #: ``None`` only for a skipped column, which has no cells.
    type: str | None
    header: tuple[str, ...]
    #: ``(printed wording, vocabulary key)`` pairs, matched on the whole cell, exactly.
    map: tuple[tuple[str, str], ...] = ()
    #: Located like any column, so its words fall in its own band, then dropped (ADR-0035
    #: section 1).
    skip: bool = False


@dataclass(frozen=True)
class TableSpec:
    """A table: a header Line, then one row per Line beneath it (ADR-0034 section 1). ``key`` names
    a row group of the profile's target."""

    key: str
    columns: tuple[ColumnSpec, ...]
    section: str | None = None
    #: The first Line that starts one of these ends the table.
    end: tuple[str, ...] = ()
    required: bool = False

    @property
    def read_columns(self) -> tuple[ColumnSpec, ...]:
        """The columns that make cells: every column but the skipped ones."""
        return tuple(c for c in self.columns if not c.skip)


@dataclass(frozen=True)
class Profile:
    key: str
    version: int
    title: str
    target: str
    claim: tuple[str, ...]
    sections: tuple[Section, ...]
    fields: tuple[FieldSpec, ...]
    sums: tuple[SumSpec, ...]
    tables: tuple[TableSpec, ...] = ()


def _digit_run(text: str) -> bool:
    """A run of six digits, or of nine once spaces and dashes are removed (an ABN or TFN): the
    shared rule of ``core.figures``, so ``123/456/789`` is refused and a date such as
    ``31/12/2025`` is not."""
    return has_identifier_run(text)


def _band_of(raw: dict[str, Any] | None) -> tuple[float, float] | None:
    return None if raw is None else (float(raw.get("from", 0)), float(raw.get("to", 1)))


def _check_band(f: FieldSpec) -> None:
    if f.band is None:
        return
    start, stop = f.band
    for edge in (start, stop):
        exponent = Decimal(str(edge)).as_tuple().exponent
        if isinstance(exponent, int) and exponent < -BAND_DECIMALS:
            raise ProfileError(
                f"Field '{f.key}' has a band with more than {BAND_DECIMALS} decimal places."
            )
    if not start < stop:
        raise ProfileError(f"Field '{f.key}' has a band whose from is not below its to.")


def load_profile(raw: object) -> Profile:
    """Validate ``raw`` (parsed JSON) and return the Profile. Raises ``ProfileError``."""
    try:
        jsonschema.validate(raw, SCHEMA)
    except jsonschema.ValidationError as error:
        where = "/".join(str(p) for p in error.absolute_path) or "(top)"
        raise ProfileError(f"The profile is not valid at {where}: {error.validator}.") from None
    data: dict[str, Any] = raw  # type: ignore[assignment]  # validated above
    sections = tuple(Section(s["key"], s["start"], s.get("end")) for s in data.get("sections", []))
    fields = tuple(
        FieldSpec(
            f["key"],
            f["type"],
            tuple(f["labels"]),
            f["pair"],
            f.get("section"),
            f.get("required", False),
            f.get("absent_means_zero", False),
            f.get("negative_ok", False),
            f.get("repeats", False),
            f.get("zero_in_sums", False),
            f.get("printed_negative", False),
            f.get("nth"),
            _band_of(f.get("band")),
        )
        for f in data["fields"]
    )
    sums = tuple(
        SumSpec(s["total"], tuple(s["plus"]), tuple(s.get("minus", [])))
        for s in data.get("sums", [])
    )
    tables = tuple(
        TableSpec(
            t["key"],
            tuple(
                ColumnSpec(
                    c["key"],
                    c.get("type"),
                    tuple(c["header"]),
                    tuple((m["text"], m["to"]) for m in c.get("map", [])),
                    c.get("skip", False),
                )
                for c in t["columns"]
            ),
            t.get("section"),
            tuple(t.get("end", [])),
            t.get("required", False),
        )
        for t in data.get("tables", [])
    )
    profile = Profile(
        data["key"],
        data["version"],
        data["title"],
        data["target"],
        tuple(data["claim"]),
        sections,
        fields,
        sums,
        tables,
    )
    _check(profile)
    return profile


def _check(profile: Profile) -> None:
    phrases = [
        profile.key,  # the key and title are shown in Settings too: no value in them either
        profile.title,
        *profile.claim,
        *(s.start for s in profile.sections),
        *(s.end for s in profile.sections if s.end),
        *(label for f in profile.fields for label in f.labels),
        *(e for t in profile.tables for e in t.end),
        *(h for t in profile.tables for c in t.columns for h in c.header),
        *(text for t in profile.tables for c in t.columns for text, _ in c.map),
    ]
    for phrase in phrases:
        if _digit_run(phrase):
            raise ProfileError(
                f"The profile has a label with a run of {MAX_DIGIT_RUN} or more digits; "
                "a profile holds no values."
            )
        if not normalise(phrase):
            raise ProfileError("The profile has a label with no letters or digits.")
    keys = [f.key for f in profile.fields]
    if len(set(keys)) != len(keys):
        raise ProfileError("The profile repeats a field key.")
    section_keys = {s.key for s in profile.sections}
    if len(section_keys) != len(profile.sections):
        raise ProfileError("The profile repeats a section key.")
    for f in profile.fields:
        _check_band(f)
        if f.section is not None and f.section not in section_keys:
            raise ProfileError(f"Field '{f.key}' names a section the profile does not have.")
        if f.repeats and f.type == "fy":
            raise ProfileError(f"Field '{f.key}' repeats, which a period cannot.")
        if f.zero_in_sums and f.type != "money":
            raise ProfileError(f"Field '{f.key}' counts as zero in a sum, but is not money.")
        if f.type != "money":
            for name, used in (
                ("in_sentence", f.pair == "in_sentence"),
                ("printed_negative", f.printed_negative),
                ("nth", f.nth is not None),
            ):
                if used:
                    raise ProfileError(f"Field '{f.key}' uses {name}, which only money takes.")
        if f.printed_negative and f.negative_ok:
            raise ProfileError(
                f"Field '{f.key}' is printed_negative and negative_ok, which contradict."
            )
    by_key = {f.key: f for f in profile.fields}
    for s in profile.sums:
        for key in (s.total, *s.plus, *s.minus):
            if key not in by_key or by_key[key].type != "money":
                raise ProfileError(f"A sum names '{key}', which is not a money field.")
    _check_tables(profile, section_keys)


def _check_tables(profile: Profile, section_keys: set[str]) -> None:
    """The table definitions, as far as the profile alone can tell (the registry checks them
    against the target). Messages name keys, never wording."""
    table_keys = [t.key for t in profile.tables]
    if len(set(table_keys)) != len(table_keys):
        raise ProfileError("The profile has two tables for one row group.")
    for t in profile.tables:
        if t.section is None and not t.end:
            raise ProfileError(f"Table '{t.key}' has neither a section nor an end: no stated end.")
        if t.section is not None and t.section not in section_keys:
            raise ProfileError(f"Table '{t.key}' names a section the profile does not have.")
        if len({c.key for c in t.columns}) != len(t.columns):
            raise ProfileError(f"Table '{t.key}' repeats a column key.")
        if all(c.skip for c in t.columns):
            raise ProfileError(f"Table '{t.key}' skips every column: it has nothing to read.")
        for c in t.columns:
            if c.map and c.type != "text":
                raise ProfileError(f"Column '{c.key}' of table '{t.key}' maps text, not a figure.")
            texts = [normalise(text) for text, _ in c.map]
            if len(set(texts)) != len(texts):
                raise ProfileError(f"Column '{c.key}' of table '{t.key}' maps one wording twice.")


def to_json(profile: Profile) -> dict[str, Any]:
    """The profile as the JSON it loads from (``load_profile(to_json(p)) == p``), for showing a
    shipped profile read-only."""
    fields: list[dict[str, Any]] = []
    for f in profile.fields:
        item: dict[str, Any] = {
            "key": f.key,
            "type": f.type,
            "labels": list(f.labels),
            "pair": f.pair,
        }
        if f.section is not None:
            item["section"] = f.section
        for flag in (
            "required",
            "absent_means_zero",
            "negative_ok",
            "printed_negative",
            "repeats",
            "zero_in_sums",
        ):
            if getattr(f, flag):
                item[flag] = True
        if f.nth is not None:
            item["nth"] = f.nth
        if f.band is not None:
            item["band"] = {"from": f.band[0], "to": f.band[1]}
        fields.append(item)
    out: dict[str, Any] = {
        "key": profile.key,
        "version": profile.version,
        "title": profile.title,
        "target": profile.target,
        "claim": list(profile.claim),
    }
    if profile.sections:
        out["sections"] = [
            {"key": s.key, "start": s.start, **({"end": s.end} if s.end else {})}
            for s in profile.sections
        ]
    out["fields"] = fields
    if profile.sums:
        out["sums"] = [
            {
                "total": s.total,
                "plus": list(s.plus),
                **({"minus": list(s.minus)} if s.minus else {}),
            }
            for s in profile.sums
        ]
    if profile.tables:
        out["tables"] = [_table_json(t) for t in profile.tables]
    return out


def _table_json(t: TableSpec) -> dict[str, Any]:
    item: dict[str, Any] = {"key": t.key}
    if t.required:
        item["required"] = True
    if t.section is not None:
        item["section"] = t.section
    if t.end:
        item["end"] = list(t.end)
    item["columns"] = [
        {
            "key": c.key,
            **({"skip": True} if c.skip else {"type": c.type}),
            "header": list(c.header),
            **({"map": [{"text": text, "to": to} for text, to in c.map]} if c.map else {}),
        }
        for c in t.columns
    ]
    return item
