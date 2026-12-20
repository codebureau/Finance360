"""The profile-authoring tools (ADR-0027 section 2): ``list_fill_targets``, ``get_profile_schema``,
``list_profiles``, ``list_library_documents``, ``read_document_words``, ``test_profile`` and
``propose_profile`` for Document profiles, and for Import profiles (ADR-0036 section 5)
``list_import_targets``, ``get_import_profile_schema``, ``read_file_rows``, ``test_import_profile``
and ``propose_import_profile``. Every tool is read-only except the two ``propose_*``: each stores a
**Proposed profile**, inactive, and nothing else. No tool activates, edits or retires a profile, and
none writes a record or a figure.

Each tool reads through a Capability's service, shapes the answer as plain JSON (``*_out``, pure,
so they are tested on in-memory inputs) and is audited: one ``mcp_call`` auth event with the token
id, the tool, the outcome, ids, page numbers and counts, never content (a document's words, a
profile's text, a file name or a search). The audit is its own transaction, so a failing or
refused tool is still recorded.

**``read_document_words`` is where a document's words leave the host** (for the owner's MCP client
and so its AI provider, ADR-0027 section 4): masked first (``core.masking``), one named document,
at most five pages a call. ``test_profile`` runs on the unmasked document here and returns none of
its wording: figures as text amounts, no text content (ADR-0027 section 2, ADR-0034 section 8).

**``propose_profile`` re-tests the draft here, on the unmasked document**, through the same path as
``test_profile`` and the owner's paste-and-test; what the client's own ``test_profile`` said does
not count. It saves only a draft that read the document (``ok``, or ``warnings`` with every required
field and row group found), as ``source=mcp`` with the token that proposed it, and a test snapshot
that holds no value. Activation needs the owner's Session (the activate route under
``/api/document-profiles``).

This module reaches Capabilities only through their service modules (the import-linter contract
"MCP reaches Capabilities only through service modules"), plus ``library.profiles``, the Library's
module for the steps that need Document intake (see its docstring), which the API calls too.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.ai import service as ai
from finance360.capabilities.auth import service as auth
from finance360.capabilities.documents import service as documents
from finance360.capabilities.documents.service import (
    Cell,
    FillTarget,
    Found,
    Part,
    Profile,
    Reading,
    RowCheck,
    RowGroup,
    TableRead,
    TargetColumn,
)
from finance360.capabilities.imports import service as imports
from finance360.capabilities.library import profiles as library_profiles
from finance360.capabilities.library import service as library
from finance360.core.audit import AuditContext
from finance360.core.errors import FieldError, NotFoundError, ValidationError
from finance360.core.exposure import percent_string
from finance360.core.masking import Masker
from finance360.core.models.library import LibraryDocument
from finance360.core.money import Money, format_amount
from finance360.mcp.guard import CALLER, Caller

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


# --- documents: listing, words, testing a profile (pure shaping) -----------------------------

#: How many documents ``list_library_documents`` returns by default, and the most it may.
LIST_DEFAULT = 50
LIST_MAX = 200
#: The pages ``read_document_words`` returns when none are named.
DEFAULT_PAGES = [1]

MASKING_NOTE = (
    "Masked before leaving Finance360: a run of 6 or more digits that is not money becomes # of "
    "the same length (account, member, reference, ABN and TFN numbers); names and e-mail addresses "
    "the household holds become * of the same length. Money, dates and financial years are kept. "
    "A name Finance360 does not hold, such as an employer, is not masked."
)


@dataclass(frozen=True)
class DocumentEntry:
    """One Library document as ``list_library_documents`` shows it: no link labels, no text."""

    id: int
    file_name: str
    media_type: str
    size_bytes: int
    added_on: str
    text_status: str
    profile_key: str | None


def document_entry(
    document: LibraryDocument, profile_key: str | None, masker: Masker | None = None
) -> DocumentEntry:
    """The listing line. A file name is masked like a document's words (held names, digit runs,
    e-mail addresses); the stored name is what the ``name`` filter matches."""
    return DocumentEntry(
        document.id,
        document.file_name if masker is None else masker.mask(document.file_name),
        document.media_type,
        document.size_bytes,
        document.added_at.date().isoformat(),
        document.text_status,
        profile_key,
    )


def documents_out(entries: Sequence[DocumentEntry], total: int) -> dict[str, Any]:
    return {
        "total": total,
        "documents": [
            {
                "id": e.id,
                "file_name": e.file_name,
                "media_type": e.media_type,
                "size_bytes": e.size_bytes,
                "added_on": e.added_on,
                "text_status": e.text_status,
                "profile_key": e.profile_key,
            }
            for e in entries
        ],
    }


masker_from = ai.masker_from


def words_out(document_id: int, read: library_profiles.WordsRead) -> dict[str, Any]:
    """The masked words, a page at a time. A word is ``[text, x0, x1]``; a line carries its
    ``top`` and ``bottom`` (page points, the origin top left)."""
    return {
        "document_id": document_id,
        "page_count": read.page_count,
        "word_format": ["text", "x0", "x1"],
        "masking": MASKING_NOTE,
        "pages": [
            {
                "page": page.number,
                "width": page.width,
                "height": page.height,
                "lines": [
                    {
                        "top": line.top,
                        "bottom": line.bottom,
                        "words": [[w.text, w.x0, w.x1] for w in line.words],
                    }
                    for line in page.lines
                ],
            }
            for page in read.pages
        ],
    }


def _value_out(value: Money | str | int | date) -> tuple[str, str | None]:
    """``(kind, text)`` of a found figure: money as a text amount, a date as ISO, the year a period
    ends in. A text field reports that it was found and nothing of its wording (the client has the
    masked words from ``read_document_words``)."""
    if isinstance(value, Money):
        return "money", format_amount(value)
    if isinstance(value, date):
        return "date", value.isoformat()
    if isinstance(value, int):
        return "fy", str(value)
    return "text", None


def _part_out(part: Part) -> dict[str, Any]:
    return {"page": part.page, "value": _value_out(part.value)[1]}


def found_out(item: Found) -> dict[str, Any]:
    kind, value = _value_out(item.value)
    return {
        "key": item.key,
        "state": "found" if item.how == "read" else "absent",
        "kind": kind,
        "value": value,
        "page": item.page,
        "label": item.label,
        "parts": [_part_out(p) for p in item.parts],
    }


def cell_out(cell: Cell, mapped: bool) -> dict[str, Any]:
    """A table cell without its text (ADR-0034 section 8): a value only for ``money``,
    ``decimal`` and ``percent`` and, for a mapped column, the vocabulary key it chose. Never the
    document's wording."""
    value = cell.value
    kind: str | None = None
    shown: str | None = None
    if isinstance(value, Money):
        kind, shown = "money", format_amount(value)
    elif isinstance(value, Decimal):
        kind, shown = "decimal", format(value, "f")
    elif isinstance(value, int):
        kind, shown = "percent", percent_string(value)
    elif isinstance(value, str) and mapped:
        kind, shown = "label", value
    elif isinstance(value, str):
        kind = "text"  # found; its content is not reported
    return {
        "key": cell.key,
        "found": cell.found,
        "kind": kind,
        "value": shown,
        "reason": cell.reason,
    }


def table_out(table: TableRead, profile: Profile) -> dict[str, Any]:
    spec = next((t for t in profile.tables if t.key == table.key), None)
    mapped: set[str] = {c.key for c in spec.columns if c.map} if spec is not None else set()
    return {
        "key": table.key,
        "status": table.status,
        "reason": table.reason,
        "required": table.required,
        "skipped_lines": table.skipped_lines,
        "crosses_page": table.crosses_page,
        "row_count": len(table.rows),
        "partial_rows": sum(1 for r in table.rows if r.partial),
        "rows": [
            {
                "index": r.index,
                "page": r.page,
                "cells": [cell_out(c, c.key in mapped) for c in r.cells],
            }
            for r in table.rows
        ],
    }


def _with_band(item: dict[str, Any], band: tuple[float, float] | None) -> dict[str, Any]:
    if band is not None:
        item["band"] = {"from": band[0], "to": band[1]}
    return item


def test_out(
    reading: Reading,
    profile: Profile,
    also_claimed_by: Sequence[str],
    acceptable: bool,
) -> dict[str, Any]:
    """A Reading as ``test_profile`` returns it: the outcome, each field's state with its page and
    matched label, each check, each table's rows (no text cells), counts, and the other profiles
    that also claim the document. Figures are text amounts; a text field's wording is not
    returned. A field that sets a ``band`` echoes it (ADR-0039 section 3)."""
    bands = {f.key: f.band for f in profile.fields if f.band is not None}
    return {
        "outcome": reading.outcome,
        "acceptable": acceptable,
        "profile_key": reading.profile_key,
        "profile_version": reading.profile_version,
        "also_claimed_by": list(also_claimed_by),
        "counts": {
            "found": len(reading.found),
            "not_found": len(reading.not_found),
            "checks": len(reading.checks),
            "tables": len(reading.tables),
            "rows": sum(len(t.rows) for t in reading.tables),
        },
        "found": [_with_band(found_out(f), bands.get(f.key)) for f in reading.found],
        "not_found": [
            _with_band({"key": n.key, "reason": n.reason, "required": n.required}, bands.get(n.key))
            for n in reading.not_found
        ],
        "checks": [
            {
                "kind": c.kind,
                "status": c.status,
                "fields": list(c.fields),
                "message": c.message,
                "assumed_zero": list(c.assumed_zero),
                "residual": c.residual,
                "tolerance": c.tolerance,
                "unit": c.unit,
            }
            for c in reading.checks
        ],
        "tables": [table_out(t, profile) for t in reading.tables],
    }


# --- Import profiles (ADR-0036 section 5): pure shaping --------------------------------------

FILE_ROWS_NOTE = (
    "Masked before leaving Finance360: dates and amounts are shown (a bare run of 6 or more digits "
    "is still hidden); every other column "
    "is shown only when it has 12 or fewer distinct values, each 40 characters or fewer, and then "
    "with names, e-mail addresses and runs of 6 or more digits the household holds hidden (* and "
    "#); otherwise each cell is <text, n chars>. A column of free text, such as a Description, is "
    "never shown."
)


def import_targets_out(found: Sequence[Any]) -> dict[str, Any]:
    """The Import targets: stream, closed kinds with their expected sign, and whether the file may
    derive a balance or keep a Description (ADR-0036 section 2)."""
    return {
        "targets": [
            {
                "key": t.key,
                "title": t.title,
                "stream": t.stream,
                "kinds": [{"kind": k, "sign": sign} for k, sign in t.kinds],
                "fields": ["date", "type", "amount", "description"],
                "balance_source": t.balance_source,
                "keeps_description": t.keeps_description,
                "account_categories": list(t.account_categories),
            }
            for t in found
        ]
    }


def file_rows_out(document_id: int, read: imports.FileRows) -> dict[str, Any]:
    """A window of a column file's rows as ``read_file_rows`` returns it. Every cell here has
    already been through the masking rules of ``imports.file_rows``."""
    return {
        "document_id": document_id,
        "masking": FILE_ROWS_NOTE,
        "header_row": read.header_row,
        "header": list(read.header),
        "columns": list(read.columns),
        "row_count": read.row_count,
        "rows": [{"row": n, "cells": list(cells)} for n, cells in read.rows],
        "next_row": read.next_row,
    }


def _amount_out(money: Money) -> dict[str, Any]:
    return {"minor": money.amount_minor, "currency": money.currency, "amount": format_amount(money)}


def import_test_out(tested: imports.TestedProfile) -> dict[str, Any]:
    """A profile test as ``test_import_profile`` returns it: header found, counts by reason, rows
    and exact totals per kind, unmapped Types, Coverage and warnings. **Never a text cell**: the one
    wording shown is an unmapped Type's, already under the Type column rule."""
    r = tested.report
    return {
        "profile_key": r.profile_key,
        "profile_version": r.profile_version,
        "target": r.target,
        "acceptable": r.acceptable,
        "blocking": list(r.blocking),
        "header_found": r.header_found,
        "missing_headers": list(r.missing_headers),
        "counts": {
            "read": r.read,
            "skipped": dict(r.skipped),
            "errored": dict(r.errored),
            "unmapped_rows": r.unmapped_rows,
            "dated_rows": r.dated_rows,
        },
        "kinds": [{"kind": k.kind, "rows": k.rows, "total": _amount_out(k.total)} for k in r.kinds],
        "unmapped_types": [{"wording": u.shown, "rows": u.rows} for u in r.unmapped_types],
        "coverage": (
            None
            if r.coverage is None
            else {"from": r.coverage[0].isoformat(), "to": r.coverage[1].isoformat()}
        ),
        "warnings": list(r.warnings),
        "also_claimed_by": list(tested.also_claimed_by),
        "not_a_balance": tested.not_a_balance,
    }


def import_proposal_out(
    profile_id: int, key: str, version: int, target: str, tested_out: dict[str, Any]
) -> dict[str, Any]:
    """What ``propose_import_profile`` answers: the saved Proposed profile and that it is not
    active. Ids, keys and counts only; no value and no wording from the file."""
    return {
        "proposed": True,
        "status": "proposed",
        "active": False,
        "profile_id": profile_id,
        "key": key,
        "version": version,
        "target": target,
        "counts": tested_out["counts"],
        "also_claimed_by": tested_out["also_claimed_by"],
        "next": (
            "Saved as a Proposed profile and not active. The owner reviews it in Settings, Import "
            "profiles, beside its file, and activates it there. Nothing reads with it until then."
        ),
    }


def import_entries_out(entries: Sequence[imports.ProfileInfo]) -> dict[str, Any]:
    return {
        "kind": "import",
        "profiles": [
            {
                "id": e.id,
                "key": e.key,
                "version": e.version,
                "target": e.target,
                "source": e.source,
                "status": e.status,
                "claim": list(e.recognise),
                **({"example": e.example} if e.example is not None else {}),
            }
            for e in entries
        ],
    }


# --- reading (service calls) -----------------------------------------------------------------


def profile_entries(session: Session) -> list[ProfileEntry]:
    """Every profile: the shipped ones (with their JSON), then the saved ones, newest first."""
    entries = [shipped_entry(p) for p in documents.shipped_profiles()]
    failed = documents.failed_profiles()
    for row in documents.list_saved_rows(session):
        status = documents.saved_row_status(row)
        try:
            claim = tuple(documents.saved_row_profile(row).claim)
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
#: ``propose_profile``: it adds an inactive row, never changes or removes one, and a repeat is
#: refused (the key and version are already saved).
ADDS_A_PROPOSAL = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)

#: How many requested page numbers an audit row keeps (the request may name any number).
_AUDIT_PAGES = 20


def _audit(factory: sessionmaker[Session], tool: str, outcome: str, detail: dict[str, Any]) -> None:
    """One ``mcp_call`` auth event, in its own transaction. Ids, page numbers and counts only."""
    caller = CALLER.get()
    if caller is None:  # not reached through the guard (a programming error): record nothing
        log.error("MCP tool %s ran with no authenticated caller", tool)
        return
    with factory.begin() as session:
        _record(session, caller, tool, outcome, detail)


def _record(
    session: Session, caller: Caller, tool: str, outcome: str, detail: dict[str, Any]
) -> None:
    auth.record_token_call(
        session,
        caller.token_id,
        caller.login_id,
        tool,
        now=auth.utcnow(),
        detail={"outcome": outcome, **detail},
    )


def _reason(problem: ValidationError | NotFoundError) -> str:
    """A fixed code for why a call was refused: the field the service named, or ``not_found``."""
    if isinstance(problem, ValidationError) and problem.errors:
        return problem.errors[0].field
    return "not_found"


def _run(
    factory: sessionmaker[Session],
    tool: str,
    work: Callable[[Session], tuple[dict[str, Any], dict[str, Any]]],
    request: dict[str, Any] | None = None,
    *,
    write: bool = False,
) -> dict[str, Any]:
    """Run ``work`` and audit the call. A read-only ``work`` runs in a session that is never
    committed, and the call is audited after it. With ``write=True`` (``propose_profile`` only) the
    session commits when ``work`` returns, together with the call's own audit row, so a saved
    proposal is never unaudited; a refusal rolls it all back and is audited on its own.

    ``work`` returns the answer and the counts to audit; ``request`` is what the call asked for
    (ids and page numbers), audited whatever the outcome. A refusal (the service said no, in words
    that hold nothing from a document) reaches the client as its message and is audited as
    ``refused`` with a reason code; anything else is ``error`` and the client sees only that."""
    asked = request or {}
    try:
        if write:
            with factory.begin() as session:
                result, counts = work(session)
                _record(session, _caller(), tool, "ok", {**asked, **counts})
            return result
        with factory() as session:
            result, counts = work(session)
    except (ValidationError, NotFoundError) as problem:
        _audit(factory, tool, "refused", {**asked, "reason": _reason(problem)})
        raise ToolError(str(problem)) from None
    except Exception:
        _audit(factory, tool, "error", asked)
        raise
    _audit(factory, tool, "ok", {**asked, **counts})
    return result


def _caller() -> Caller:
    caller = CALLER.get()
    if caller is None:  # not reached through the guard: refuse to write as nobody
        raise ToolError("A valid Access token is needed.")
    return caller


def agent_context(caller: Caller) -> AuditContext:
    """Who a write over ``/mcp`` is made by: the agent, as the Access token it came in through."""
    return AuditContext("agent", f"token:{caller.token_id}", "mcp")


def proposal_out(
    profile_id: int, key: str, version: int, target: str, tested_out: dict[str, Any]
) -> dict[str, Any]:
    """What ``propose_profile`` answers: the saved Proposed profile and that it is not active.
    Ids, keys and counts only; no value and no wording from the document."""
    return {
        "proposed": True,
        "status": "proposed",
        "active": False,
        "profile_id": profile_id,
        "key": key,
        "version": version,
        "target": target,
        "outcome": tested_out["outcome"],
        "counts": tested_out["counts"],
        "also_claimed_by": tested_out["also_claimed_by"],
        "next": (
            "Saved as a Proposed profile and not active. The owner reviews it in Settings, "
            "Document profiles, beside the document, and activates it there. Nothing reads with "
            "it until then."
        ),
    }


def _count(n: int | None) -> dict[str, Any]:
    return {} if n is None else {"count": n}


def register_tools(server: MCPServer, factory: sessionmaker[Session], data_dir: Path) -> None:
    @server.tool(annotations=READ_ONLY)
    def list_fill_targets() -> dict[str, Any]:
        """The forms a Document profile can fill: each Fill target with its fields (key, type),
        and its row groups with their columns (key, type, required, scale, vocabulary) and the row
        checks the target owns. A profile's `target`, field keys and table keys come from here."""

        def work(_: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            targets = documents.all_targets()
            return fill_targets_out(targets), _count(len(targets))

        return _run(factory, "list_fill_targets", work)

    @server.tool(annotations=READ_ONLY)
    def get_profile_schema() -> dict[str, Any]:
        """The JSON Schema every Document profile is validated against, and the closed vocabulary
        it draws on: field and column types, the pairing rules and the limits."""

        def work(_: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            return documents.profile_schema(), _count(None)

        return _run(factory, "get_profile_schema", work)

    @server.tool(annotations=READ_ONLY)
    def list_profiles(kind: str = "document") -> dict[str, Any]:
        """Every profile of one `kind` (`document`, the default, or `import`): key, version,
        target, source, status and the claim phrases that recognise its document (for an Import
        profile, the header wording that recognises its file). A shipped profile also carries its
        JSON as a worked example."""

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            if kind == "import":
                found = imports.list_profiles(session)
                return import_entries_out(found), _count(len(found))
            if kind != "document":
                raise ValidationError(
                    [FieldError("kind", "Name a kind of profile: 'document' or 'import'.")]
                )
            entries = profile_entries(session)
            return profiles_out(entries), _count(len(entries))

        return _run(factory, "list_profiles", work)

    @server.tool(annotations=READ_ONLY)
    def list_library_documents(name: str = "", limit: int = LIST_DEFAULT) -> dict[str, Any]:
        """The documents in the Library, latest first: id, file name, media type, size, the date
        added, whether its text could be read (`text_status`: `extracted` means it can) and the
        key of the Document profile that recognises it, if any. `name` keeps only documents whose
        file name contains it (matched on the stored name). File names are masked like a document's
        words. No text and no record links are returned."""
        shown = max(1, min(limit, LIST_MAX))

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            found = library.list_documents(session, name=name, limit=shown)
            masker = masker_from(ai.load_vocabulary(session))
            entries = [
                document_entry(d, library_profiles.recognised_profile_key(d), masker)
                for d in found.items
            ]
            return documents_out(entries, found.total), {
                "count": len(entries),
                "filtered": bool(name.strip()),
            }

        return _run(factory, "list_library_documents", work)

    @server.tool(annotations=READ_ONLY)
    def read_document_words(document_id: int, pages: list[int] | None = None) -> dict[str, Any]:
        """The words of one Library document, with their positions, **masked**: a run of 6 or more
        digits that is not money becomes `#`, and names and e-mail addresses Finance360 holds
        become `*`; money, dates and financial years are kept. Name the `pages` (at most 5 a call,
        numbered from 1; page 1 if none). Only for a document whose `text_status` is `extracted`.
        The words go to your AI provider: read only what the profile needs."""
        asked_pages = list(DEFAULT_PAGES if pages is None else pages)
        request = {"document_id": document_id, "pages": asked_pages[:_AUDIT_PAGES]}
        if len(asked_pages) > _AUDIT_PAGES:
            request["pages_asked"] = len(asked_pages)

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            # The refusals come first: no file is opened and no word read until they pass.
            document, window = library_profiles.document_to_read(session, document_id, asked_pages)
            masker = masker_from(ai.load_vocabulary(session))
            read = library_profiles.read_words(session, data_dir, document, window, masker)
            return words_out(document_id, read), {"words": read.word_count}

        return _run(factory, "read_document_words", work, request)

    @server.tool(annotations=READ_ONLY)
    def test_profile(profile: dict[str, Any], document_id: int) -> dict[str, Any]:
        """Try a draft Document profile (the JSON object) on one Library document. It is read the
        way the app reads it, on the real document, and nothing is stored. Returns the outcome,
        each field found or not (with its page, the label that matched and its value as a text
        amount), each check (including the form's own, such as the outflow breakdown), each
        table's rows (counts, page and numeric cells only; never a text cell's wording), and the
        other profiles that also claim the document. An invalid profile is refused with what is
        wrong."""
        request = {"document_id": document_id}

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            tested = library_profiles.test_profile_on_document(
                session, data_dir, json.dumps(profile), document_id
            )
            out = test_out(
                tested.reading, tested.profile, tested.also_claimed_by, tested.acceptable
            )
            return out, {"reading": out["outcome"], **out["counts"]}

        return _run(factory, "test_profile", work, request)

    @server.tool(annotations=ADDS_A_PROPOSAL)
    def propose_profile(profile: dict[str, Any], document_id: int) -> dict[str, Any]:
        """Propose a draft Document profile (the JSON object) for the owner to review. It is
        validated against its Fill target, then **tested again on the real document** (what
        `test_profile` said does not count) and saved only if that read is `ok`, or `warnings` with
        every required field and row group found. It is saved as a Proposed profile: **not active**,
        with a record of which Access token proposed it. It reads nothing until the owner reviews it
        in Settings, Document profiles, and activates it; no tool can. A key and version already
        saved is refused (raise `version`). A refused draft says which key failed."""
        request = {"document_id": document_id}

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            caller = _caller()
            row, tested = library_profiles.propose_profile(
                session,
                agent_context(caller),
                data_dir,
                json.dumps(profile),
                document_id,
                source="mcp",
                token_id=caller.token_id,
            )
            read = test_out(
                tested.reading, tested.profile, tested.also_claimed_by, tested.acceptable
            )
            out = proposal_out(row.id, row.key, row.version, row.target, read)
            return out, {"profile_id": row.id, "reading": read["outcome"], **read["counts"]}

        return _run(factory, "propose_profile", work, request, write=True)

    @server.tool(annotations=READ_ONLY)
    def list_import_targets() -> dict[str, Any]:
        """What an Import profile can read a column file into: each Import target with its closed
        kinds and the sign each expects (a wrong sign is an error, never flipped), its fields, and
        whether its Transactions may derive a balance (a super transactions export never does) or
        keep a Description (it does not). A profile's `target` and the kinds in its `types` come
        from here."""

        def work(_: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            found = imports.import_targets()
            return import_targets_out(found), _count(len(found))

        return _run(factory, "list_import_targets", work)

    @server.tool(annotations=READ_ONLY)
    def get_import_profile_schema() -> dict[str, Any]:
        """The JSON Schema every Import profile is validated against, and the closed vocabulary it
        draws on: the date formats (day first; month first is not read), the amount symbols and the
        skip rules."""

        def work(_: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            return imports.profile_schema(), _count(None)

        return _run(factory, "get_import_profile_schema", work)

    @server.tool(annotations=READ_ONLY)
    def read_file_rows(document_id: int, from_row: int = 1) -> dict[str, Any]:
        """At most 30 rows of one Library CSV (`media_type` text/csv), from row `from_row` (rows
        are numbered as the Importer numbers them: the header is a record), **masked**. The header
        row is shown with the names the household holds hidden. A date or amount column is shown as
        it is. Any other column is shown only if it has 12 or fewer distinct values, each 40
        characters or fewer (a Type column qualifies), with names, e-mail and runs of 6 or more
        digits hidden; otherwise each cell is `<text, n chars>` (a Description column). `columns`
        says how each column was treated. The rows go to your AI provider: read only what the
        profile needs."""
        request = {"document_id": document_id, "from_row": from_row}

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            if from_row < 1:
                raise ValidationError([FieldError("from_row", "Rows are numbered from 1.")])
            _, content = library.csv_file(session, data_dir, document_id)
            masker = masker_from(ai.load_vocabulary(session))
            read = imports.file_window(content, masker, from_row)
            return file_rows_out(document_id, read), {
                "rows": len(read.rows),
                "row_count": read.row_count,
            }

        return _run(factory, "read_file_rows", work, request)

    @server.tool(annotations=READ_ONLY)
    def test_import_profile(profile: dict[str, Any], document_id: int) -> dict[str, Any]:
        """Try a draft Import profile (the JSON object) on one Library CSV. It is read the way the
        app reads it, on the real file, and nothing is stored. Returns whether the header was
        found (and which of its wording is not in the file exactly once), the rows read, skipped
        and errored by reason, the rows and exact total per kind (amounts as minor units and text),
        `unmapped_types` (a Type's wording is shown only under the same rule as `read_file_rows`),
        the Coverage, warnings, and whether the profile is `acceptable` to propose. Never a text
        cell. An invalid profile is refused with what is wrong."""
        request = {"document_id": document_id}

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            _, content = library.csv_file(session, data_dir, document_id)
            masker = masker_from(ai.load_vocabulary(session))
            tested = imports.try_draft(json.dumps(profile), content, masker)
            out = import_test_out(tested)
            return out, {
                "acceptable": out["acceptable"],
                "header_found": out["header_found"],
                "read": tested.report.read,
                "errored": sum(tested.report.errored.values()),
            }

        return _run(factory, "test_import_profile", work, request)

    @server.tool(annotations=ADDS_A_PROPOSAL)
    def propose_import_profile(profile: dict[str, Any], document_id: int) -> dict[str, Any]:
        """Propose a draft Import profile (the JSON object) for the owner to review. It is
        validated (schema, target, no run of 6 or more digits in any wording), then **tested again
        on the real file** (what `test_import_profile` said does not count) and saved only if the
        header is found, no row errors, every Type is mapped or skipped, at least one row is read
        and one has a date. It is saved as a Proposed profile: **not active**, with a record of
        which Access token proposed it. It reads nothing until the owner reviews it in Settings,
        Import profiles, and activates it; no tool can. A key and version already saved is refused
        (raise `version`). A refused draft says why, never a cell."""
        request = {"document_id": document_id}

        def work(session: Session) -> tuple[dict[str, Any], dict[str, Any]]:
            caller = _caller()
            document, content = library.csv_file(session, data_dir, document_id)
            masker = masker_from(ai.load_vocabulary(session))
            row, tested = imports.propose_profile(
                session,
                agent_context(caller),
                json.dumps(profile),
                content,
                document_id=document.id,
                document_sha256=document.sha256,
                masker=masker,
                source="mcp",
                token_id=caller.token_id,
            )
            read = import_test_out(tested)
            out = import_proposal_out(row.id, row.key, row.version, row.target, read)
            return out, {"profile_id": row.id, "read": tested.report.read}

        return _run(factory, "propose_import_profile", work, request, write=True)
