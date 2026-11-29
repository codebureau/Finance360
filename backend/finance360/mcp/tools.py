"""The profile-authoring tools (ADR-0027 section 2): ``list_fill_targets``, ``get_profile_schema``
and ``list_profiles``. Read-only: nothing here writes a record, a figure or a profile.

Each tool reads through a Capability's service, shapes the answer as plain JSON (``*_out``, pure,
so they are tested on in-memory inputs) and is audited: one ``mcp_call`` auth event with the token
id, the tool, the outcome and a count, never content. The audit is its own transaction, so a
failing tool is still recorded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.auth import tokens
from finance360.capabilities.auth.policy import utcnow
from finance360.capabilities.documents import service as documents
from finance360.capabilities.documents import store
from finance360.capabilities.documents.service import (
    FillTarget,
    Profile,
    RowCheck,
    RowGroup,
    TargetColumn,
)
from finance360.mcp.guard import CALLER

log = logging.getLogger(__name__)

SHIPPED = "shipped"
FAILED_TO_LOAD = "failed_to_load"


# --- shaping (pure) --------------------------------------------------------------------------


def _column_out(column: TargetColumn) -> dict[str, Any]:
    out: dict[str, Any] = {"key": column.key, "type": column.type, "required": column.required}
    if column.scale is not None:
        out["scale"] = column.scale
    if column.vocabulary is not None:
        out["vocabulary"] = [{"key": k, "name": n} for k, n in column.vocabulary]
    return out


def _check_out(check: RowCheck) -> dict[str, Any]:
    out: dict[str, Any] = {
        "kind": check.kind,
        "column": check.column,
        "tolerance": check.tolerance,
        "unit": check.unit,
        "per_row": check.per_row,
    }
    if check.field is not None:
        out["field"] = check.field
    if check.value is not None:
        out["value"] = check.value
    return out


def _group_out(group: RowGroup) -> dict[str, Any]:
    return {
        "key": group.key,
        "title": group.title,
        "columns": [_column_out(c) for c in group.columns],
        "checks": [_check_out(c) for c in group.checks],
    }


def target_out(target: FillTarget) -> dict[str, Any]:
    """A Fill target: its fields (key, type) and its row groups (ADR-0034 section 3)."""
    return {
        "key": target.key,
        "title": target.title,
        "has_period": target.has_period,
        "fields": [{"key": f.key, "type": f.type} for f in target.fields],
        "row_groups": [_group_out(g) for g in target.row_groups],
    }


def fill_targets_out(targets: Sequence[FillTarget]) -> dict[str, Any]:
    return {"targets": [target_out(t) for t in targets]}


@dataclass(frozen=True)
class ProfileEntry:
    """One profile as ``list_profiles`` shows it."""

    id: int | None
    key: str
    version: int
    target: str
    source: str
    status: str
    claim: tuple[str, ...]
    #: The profile's JSON, as a worked example. Only for a shipped profile.
    example: dict[str, Any] | None = None


def profiles_out(entries: Sequence[ProfileEntry]) -> dict[str, Any]:
    out: list[dict[str, Any]] = []
    for e in entries:
        item: dict[str, Any] = {
            "id": e.id,
            "key": e.key,
            "version": e.version,
            "target": e.target,
            "source": e.source,
            "status": e.status,
            "claim": list(e.claim),
        }
        if e.example is not None:
            item["example"] = e.example
        out.append(item)
    return {"profiles": out}


def shipped_entry(profile: Profile) -> ProfileEntry:
    return ProfileEntry(
        id=None,
        key=profile.key,
        version=profile.version,
        target=profile.target,
        source=SHIPPED,
        status=SHIPPED,
        claim=tuple(profile.claim),
        example=documents.to_json(profile),
    )


# --- reading (service calls) -----------------------------------------------------------------


def profile_entries(session: Session) -> list[ProfileEntry]:
    """Every profile: the shipped ones (with their JSON), then the saved ones, newest first."""
    entries = [shipped_entry(p) for p in documents.shipped_profiles()]
    failed = documents.failed_profiles()
    for row in store.list_rows(session):
        status = store.status_of(row)
        try:
            claim = tuple(store.profile_of(row).claim)
        except Exception:  # noqa: BLE001 - a stored row may be anything; list it, never raise
            claim = ()
            status = FAILED_TO_LOAD if status == "active" else status
        if status == "active" and row.id in failed:
            status = FAILED_TO_LOAD
        entries.append(
            ProfileEntry(row.id, row.key, row.version, row.target, row.source, status, claim)
        )
    return entries


# --- the tools -------------------------------------------------------------------------------

READ_ONLY = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)


def _audit(
    factory: sessionmaker[Session], tool: str, outcome: str, count: int | None = None
) -> None:
    """One ``mcp_call`` auth event, in its own transaction. Ids and counts only."""
    caller = CALLER.get()
    if caller is None:  # not reached through the guard (a programming error): record nothing
        log.error("MCP tool %s ran with no authenticated caller", tool)
        return
    detail: dict[str, Any] = {"outcome": outcome}
    if count is not None:
        detail["count"] = count
    with factory.begin() as session:
        tokens.record_call(
            session, caller.token_id, caller.login_id, tool, now=utcnow(), detail=detail
        )


def _run(
    factory: sessionmaker[Session],
    tool: str,
    work: Callable[[Session], tuple[dict[str, Any], int | None]],
) -> dict[str, Any]:
    """Run a read-only ``work`` in a session that is never committed, then audit the call."""
    try:
        with factory() as session:
            result, count = work(session)
    except Exception:
        _audit(factory, tool, "error")
        raise
    _audit(factory, tool, "ok", count)
    return result


def register_tools(server: MCPServer, factory: sessionmaker[Session]) -> None:
    @server.tool(annotations=READ_ONLY)
    def list_fill_targets() -> dict[str, Any]:
        """The forms a Document profile can fill: each Fill target with its fields (key, type),
        and its row groups with their columns (key, type, required, scale, vocabulary) and the row
        checks the target owns. A profile's `target`, field keys and table keys come from here."""

        def work(_: Session) -> tuple[dict[str, Any], int | None]:
            targets = documents.all_targets()
            return fill_targets_out(targets), len(targets)

        return _run(factory, "list_fill_targets", work)

    @server.tool(annotations=READ_ONLY)
    def get_profile_schema() -> dict[str, Any]:
        """The JSON Schema every Document profile is validated against, and the closed vocabulary
        it draws on: field and column types, the pairing rules and the limits."""

        def work(_: Session) -> tuple[dict[str, Any], int | None]:
            return documents.profile_schema(), None

        return _run(factory, "get_profile_schema", work)

    @server.tool(annotations=READ_ONLY)
    def list_profiles() -> dict[str, Any]:
        """Every Document profile: key, version, target, source, status and the claim phrases that
        recognise its document. A shipped profile also carries its JSON as a worked example."""

        def work(session: Session) -> tuple[dict[str, Any], int | None]:
            entries = profile_entries(session)
            return profiles_out(entries), len(entries)

        return _run(factory, "list_profiles", work)
