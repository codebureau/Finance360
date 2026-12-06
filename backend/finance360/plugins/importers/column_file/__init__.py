"""The generic column-file Importer (ADR-0036): one Importer for every CSV an Import profile
describes, with no format-specific code.

The reading is the pure ``reader`` module. This class is the thin Importer: it asks the registry of
active Import profiles (a callable handed in by the composition root, so a profile that is
activated later reads on the next call) and gives the profiles to the reader as an argument.

The Import source ``config`` is ``{"profile": "<key>"}`` (ADR-0036 section 3): it names the profile
**key only**, so a corrected profile applies to the next Import. An empty ``config`` (a first
Import, before a source exists) reads with the one active profile that recognises the file.

``profiles/`` holds the shipped synthetic profiles. Each is validated by ``load_profile`` when this
package is imported, so a bad edit fails the start-up loudly. Adding a layout is one more JSON file.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

from finance360.capabilities.imports.importer import ImporterError, ParsedFile, ProfileReading
from finance360.capabilities.imports.profile import ImportProfile, load_profile
from finance360.capabilities.imports.profile_registry import prefer_saved
from finance360.plugins.importers.column_file import reader

KEY = "column_file"
NAME = "Column file (Import profile)"
CONFIG_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {"profile": {"type": "string", "pattern": r"^[a-z][a-z0-9_.-]{0,63}$"}},
}

SHIPPED_PROFILES: tuple[ImportProfile, ...] = tuple(
    load_profile(json.loads(path.read_text(encoding="utf-8")))
    for path in sorted((Path(__file__).parent / "profiles").glob("*.json"))
)


class ColumnFileImporter:
    key = KEY
    name = NAME
    config_schema: Mapping[str, Any] = CONFIG_SCHEMA

    def __init__(
        self,
        profiles: Callable[[], Sequence[ImportProfile]],
        saved_keys: Callable[[], Collection[str]] = lambda: (),
    ) -> None:
        self._profiles = profiles
        self._saved_keys = saved_keys

    def claims(self, content: bytes, file_name: str) -> bool:
        return bool(reader.claiming(content, list(self._profiles())))

    def parse(self, content: bytes, config: Mapping[str, Any], file_name: str) -> ParsedFile:
        profiles = list(self._profiles())
        key = config.get("profile")
        if key is not None:
            chosen = next((p for p in profiles if p.key == key), None)
            if chosen is None:
                raise ImporterError(f"There is no active Import profile {key!r}.")
            return reader.parsed_file(content, chosen)
        claiming = prefer_saved(reader.claiming(content, profiles), self._saved_keys())
        if len(claiming) != 1:
            names = ", ".join(repr(p.key) for p in claiming)
            raise ImporterError(
                f"More than one Import profile recognises this file ({names}); "
                "name one in the Import source."
                if claiming
                else "No active Import profile recognises this file."
            )
        return reader.parsed_file(content, claiming[0])

    def read_with_profile(self, content: bytes, profile: ImportProfile) -> ProfileReading:
        return reader.read(content, profile)

    def claiming(self, content: bytes, profiles: list[ImportProfile]) -> list[ImportProfile]:
        return reader.claiming(content, profiles)
