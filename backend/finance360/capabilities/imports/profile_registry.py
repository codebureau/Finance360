"""The active Import profiles (ADR-0036 sections 3 and 4).

Shipped profiles register at start-up from ``main.py``, the composition root, as shipped Document
profiles and Importers do; the column-file Importer is handed ``active`` and the service looks
profiles up here. A profile is validated against its target when it loads, so a bad shipped one
fails the start-up loudly.

A **saved** profile is a ``document_profile`` row of kind ``import`` that the owner activated in
Settings (``profile_store``). An active saved profile is what reads for its key: it replaces a
shipped profile with the same key and adds a different one, and retiring it lets the shipped one
read again. A saved row that fails to load is recorded here by id so Settings can show it as
failed; it is never used.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from finance360.capabilities.imports.profile import ImportProfile

_SHIPPED: dict[str, ImportProfile] = {}
_SAVED: dict[str, ImportProfile] = {}
#: Saved rows that failed to load: row id -> (key, reason).
_FAILED: dict[int, tuple[str, str]] = {}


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
    _SAVED.pop(key, None)


def register_saved(profile: ImportProfile) -> None:
    """Make an active saved profile the one that reads for its key."""
    _SAVED[profile.key] = profile


def unregister_saved(key: str) -> None:
    """Retire a saved profile from the running process: the shipped one with that key reads
    again, or nothing does."""
    _SAVED.pop(key, None)


def clear_saved() -> None:
    """Drop every saved profile and failure record (start-up reloads them; tests reset them)."""
    _SAVED.clear()
    _FAILED.clear()


def mark_failed(row_id: int, key: str, reason: str) -> None:
    _FAILED[row_id] = (key, reason)


def clear_failed(row_id: int) -> None:
    _FAILED.pop(row_id, None)


def failed() -> dict[int, tuple[str, str]]:
    """Saved rows that failed to load: id -> (key, reason)."""
    return dict(_FAILED)


def shipped() -> list[ImportProfile]:
    return [_SHIPPED[k] for k in sorted(_SHIPPED)]


def shipped_profile(key: str) -> ImportProfile | None:
    return _SHIPPED.get(key)


def saved_profile(key: str) -> ImportProfile | None:
    """The active saved profile for ``key``, as registered (not the database row)."""
    return _SAVED.get(key)


def active() -> list[ImportProfile]:
    """The profiles that read files now, by key: a saved active profile over a shipped one."""
    merged = {**_SHIPPED, **_SAVED}
    return [merged[k] for k in sorted(merged)]


def get(key: str) -> ImportProfile | None:
    return _SAVED.get(key) or _SHIPPED.get(key)


def saved_keys() -> set[str]:
    """The keys of the active saved profiles (a saved profile also replaces a shipped one under
    its key, so a saved key names the owner's profile)."""
    return set(_SAVED)


def prefer_saved(claimants: Sequence[ImportProfile], saved: Collection[str]) -> list[ImportProfile]:
    """The profiles that count as recognising a file (#160): if any saved profile claims it, only
    the saved claimants; otherwise every claimant. A caller reads the file only when exactly one
    is left, so two saved or two shipped claimants still clash, and the owner's own profile beats
    a shipped example with the same headers."""
    owned = [p for p in claimants if p.key in saved]
    return owned or list(claimants)


def clashing(others: Sequence[ImportProfile], saved: Collection[str]) -> list[ImportProfile]:
    """The other claimants a profile under test really clashes with. A profile under test is the
    owner's (it will be saved), so a shipped example that also recognises the file is overridden,
    not a clash: only saved claimants are."""
    return [p for p in others if p.key in saved]
