"""The active Import profiles (ADR-0036 sections 3 and 4).

Shipped profiles register at start-up from ``main.py``, the composition root, as shipped Document
profiles and Importers do; the column-file Importer is handed ``active`` and the service looks
profiles up here. A profile is validated against its target when it registers, so a bad one fails
the start-up loudly.

Saved profiles (a ``document_profile`` row of kind ``import``, activated by the owner in Settings)
arrive with the MCP and Settings slice (#8 slice 3); this registry is where they will register too,
over a shipped profile of the same key.
"""

from __future__ import annotations

from finance360.capabilities.imports.profile import ImportProfile

_SHIPPED: dict[str, ImportProfile] = {}


def register(profile: ImportProfile) -> None:
    """Add a shipped profile. A different shipped profile under the same key is a programming
    error."""
    existing = _SHIPPED.get(profile.key)
    if existing is not None and existing != profile:
        raise ValueError(f"An Import profile is already registered under {profile.key!r}")
    _SHIPPED[profile.key] = profile


def unregister(key: str) -> None:
    """For tests that register a stand-in."""
    _SHIPPED.pop(key, None)


def active() -> list[ImportProfile]:
    """The profiles that read files now, by key."""
    return [_SHIPPED[k] for k in sorted(_SHIPPED)]


def get(key: str) -> ImportProfile | None:
    return _SHIPPED.get(key)
