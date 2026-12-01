"""The Fill target and Document profile registries (ADR-0024 section 3, ADR-0026 section 4).

Both register at start-up from ``main.py``, the composition root, like Importers; the service looks
them up here and never imports a plug-in or a record-owning Capability. A **Fill target** is a form
a Reading can fill; the Capability that owns the form declares it (plain data, since it may not
import this package) and ``main.py`` registers it **before** the profiles that name it. A profile is
validated against its target when it registers, so a new document variant is a JSON profile only.
"""

from __future__ import annotations

from finance360.capabilities.documents.profile import (
    COLUMN_TYPES,
    TYPES,
    Profile,
    ProfileError,
)
from finance360.capabilities.documents.target import FillTarget as FillTarget
from finance360.capabilities.documents.target import RowCheck as RowCheck
from finance360.capabilities.documents.target import RowGroup as RowGroup
from finance360.capabilities.documents.target import TargetColumn as TargetColumn
from finance360.capabilities.documents.target import TargetField as TargetField

#: What a row check can be (ADR-0034 section 5) and the units its integers are in.
CHECK_KINDS = ("sum_to_field", "sum_to_value")
CHECK_UNITS = ("minor", "ppm")
#: The column types a check can add up: money (minor units) and percent (parts per million).
SUMMABLE = ("money", "percent")


_TARGETS: dict[str, FillTarget] = {}
#: What reads: the shipped profile for each key, with an active saved one over it (ADR-0027
#: section 5). The matcher and ``service.read_document`` look only here.
_PROFILES: dict[str, Profile] = {}
#: The shipped profiles, registered by ``main.py``; never replaced by a saved one.
_SHIPPED: dict[str, Profile] = {}
#: Active saved profiles, by key. The app serves from one process, so these plain dicts are the
#: whole runtime state: a write is a single dict assignment (atomic under the GIL), and a
#: restart reloads them from the database.
_SAVED: dict[str, Profile] = {}
#: Saved rows that failed to load at start-up (row id -> reason), shown in Settings. The reason
#: names a key or path, never document text.
_FAILED: dict[int, tuple[str, str]] = {}


def register_target(target: FillTarget) -> None:
    """Add a Fill target. A different target under the same key is a programming error."""
    for f in target.fields:
        if f.type not in TYPES:
            raise ValueError(f"Fill target {target.key!r} field {f.key!r} has an unknown type")
    if len({f.key for f in target.fields}) != len(target.fields):
        raise ValueError(f"Fill target {target.key!r} repeats a field key")
    _check_row_groups(target)
    existing = _TARGETS.get(target.key)
    if existing is not None and existing != target:
        raise ValueError(f"A Fill target is already registered under {target.key!r}")
    _TARGETS[target.key] = target


def _check_row_groups(target: FillTarget) -> None:
    where = f"Fill target {target.key!r}"
    if len({g.key for g in target.row_groups}) != len(target.row_groups):
        raise ValueError(f"{where} repeats a row group key")
    fields = {f.key: f.type for f in target.fields}
    for group in target.row_groups:
        if len({c.key for c in group.columns}) != len(group.columns):
            raise ValueError(f"{where} row group {group.key!r} repeats a column key")
        columns = {c.key: c for c in group.columns}
        for c in group.columns:
            if c.type not in COLUMN_TYPES:
                raise ValueError(f"{where} column {c.key!r} has an unknown type")
            if c.vocabulary is not None and c.type != "text":
                raise ValueError(f"{where} column {c.key!r} has a vocabulary but is not text")
            if c.type == "decimal" and c.scale is None:
                raise ValueError(f"{where} decimal column {c.key!r} has no scale")
        for check in group.checks:
            column = columns.get(check.column)
            if column is None:
                raise ValueError(f"{where} has a check on a missing column {check.column!r}")
            if check.kind not in CHECK_KINDS or check.unit not in CHECK_UNITS:
                raise ValueError(f"{where} has a check of an unknown kind or unit")
            if column.type not in SUMMABLE or check.tolerance < 0:
                raise ValueError(f"{where} has a check that cannot add up {check.column!r}")
            if check.kind == "sum_to_field" and fields.get(check.field or "") != "money":
                raise ValueError(f"{where} has a check naming a missing money field")
            if check.kind == "sum_to_value" and check.value is None:
                raise ValueError(f"{where} has a sum_to_value check with no value")


def unregister_target(key: str) -> None:
    """For tests that register a stand-in."""
    _TARGETS.pop(key, None)


def get_target(key: str) -> FillTarget | None:
    return _TARGETS.get(key)


def all_targets() -> list[FillTarget]:
    return [_TARGETS[k] for k in sorted(_TARGETS)]


def validate(profile: Profile) -> None:
    """Raise ``ProfileError`` unless the profile's target is registered and every field key (with
    its type) is one the target declares. The message names keys, never values."""
    target = _TARGETS.get(profile.target)
    if target is None:
        raise ProfileError(
            f"The profile {profile.key!r} names an unknown target {profile.target!r}."
        )
    declared = {f.key: f.type for f in target.fields}
    for field in profile.fields:
        if field.key not in declared:
            raise ProfileError(
                f"The profile {profile.key!r} has field {field.key!r}, which target "
                f"{target.key!r} does not have."
            )
        if declared[field.key] != field.type:
            raise ProfileError(
                f"The profile {profile.key!r} reads field {field.key!r} as {field.type}, "
                f"but target {target.key!r} declares it as {declared[field.key]}."
            )
    _validate_tables(profile, target)


def _validate_tables(profile: Profile, target: FillTarget) -> None:
    groups = {g.key: g for g in target.row_groups}
    for table in profile.tables:
        group = groups.get(table.key)
        if group is None:
            raise ProfileError(
                f"The profile {profile.key!r} has table {table.key!r}, which target "
                f"{target.key!r} has no row group for."
            )
        declared = {c.key: c for c in group.columns}
        for column in table.read_columns:  # a skipped column need not be the group's
            want = declared.get(column.key)
            if want is None:
                raise ProfileError(
                    f"Table {table.key!r} has column {column.key!r}, which row group "
                    f"{group.key!r} does not have."
                )
            if want.type != column.type:
                raise ProfileError(
                    f"Table {table.key!r} reads column {column.key!r} as {column.type}, "
                    f"but row group {group.key!r} declares it as {want.type}."
                )
            if want.vocabulary is not None:
                if not column.map:
                    raise ProfileError(
                        f"Column {column.key!r} of table {table.key!r} needs a map: the target "
                        "gives it a vocabulary."
                    )
                known = {k for k, _ in want.vocabulary}
                for _, to in column.map:
                    if to not in known:
                        raise ProfileError(
                            f"Column {column.key!r} of table {table.key!r} maps to {to!r}, "
                            "which is not in the vocabulary."
                        )
            elif column.map:
                raise ProfileError(
                    f"Column {column.key!r} of table {table.key!r} has a map, but the target "
                    "gives it no vocabulary."
                )
        present = {c.key for c in table.read_columns}
        for c in group.columns:
            if c.required and c.key not in present:
                raise ProfileError(
                    f"Table {table.key!r} lacks column {c.key!r}, which row group "
                    f"{group.key!r} requires."
                )


def register(profile: Profile) -> None:
    """Add a shipped profile, after validating it against its Fill target. Registering a
    different shipped profile under the same key is a programming error."""
    validate(profile)
    existing = _SHIPPED.get(profile.key)
    if existing is not None and existing != profile:
        raise ValueError(f"A Document profile is already registered under {profile.key!r}")
    _SHIPPED[profile.key] = profile
    _PROFILES[profile.key] = _SAVED.get(profile.key, profile)


def register_saved(profile: Profile) -> None:
    """Make an active saved profile the one that reads for its key: it overrides a shipped
    profile with the same key, and adds a different one (ADR-0027 section 5). Validates against the
    Fill target first (``ProfileError``), so a profile that no longer fits is never registered."""
    validate(profile)
    _SAVED[profile.key] = profile
    _PROFILES[profile.key] = profile


def unregister_saved(key: str) -> None:
    """Retire a saved profile from the running process: the shipped one with that key reads again,
    or nothing does."""
    _SAVED.pop(key, None)
    shipped = _SHIPPED.get(key)
    if shipped is not None:
        _PROFILES[key] = shipped
    else:
        _PROFILES.pop(key, None)


def clear_saved() -> None:
    """Drop every saved profile and failure record (start-up reloads them; tests reset them)."""
    for key in list(_SAVED):
        unregister_saved(key)
    _FAILED.clear()


def mark_failed(row_id: int, key: str, reason: str) -> None:
    _FAILED[row_id] = (key, reason)


def clear_failed(row_id: int) -> None:
    _FAILED.pop(row_id, None)


def failed() -> dict[int, tuple[str, str]]:
    """Saved rows that failed to load: id -> (key, reason)."""
    return dict(_FAILED)


def shipped_profiles() -> list[Profile]:
    return [_SHIPPED[k] for k in sorted(_SHIPPED)]


def shipped_profile(key: str) -> Profile | None:
    return _SHIPPED.get(key)


def saved_profile(key: str) -> Profile | None:
    """The active saved profile for ``key``, as registered (not the database row)."""
    return _SAVED.get(key)


def unregister(key: str) -> None:
    """For tests that register a stand-in."""
    _PROFILES.pop(key, None)
    _SHIPPED.pop(key, None)
    _SAVED.pop(key, None)


def all_profiles() -> list[Profile]:
    return [_PROFILES[k] for k in sorted(_PROFILES)]


def for_target(target: str) -> list[Profile]:
    return [p for p in all_profiles() if p.target == target]
