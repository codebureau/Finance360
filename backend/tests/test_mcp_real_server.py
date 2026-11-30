"""``/mcp`` over a real server (uvicorn, a random port) with a real sign-in (ADR-0027).

The owner signs in and creates an Access token over HTTP; an MCP client built with the SDK then
connects with it, as Claude Code would, and lists the Fill targets. Revoking the token in Settings
is refused on the client's next call. TestClient hides what this catches: the SDK's session manager
running inside the app's lifespan, the bearer reaching the guard through a real socket, and no
``Origin`` header on a non-browser request. Every value is invented.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from test_scenarios_real_server import signed_in  # noqa: F401 - the shared real-server fixture

DOCUMENTS = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household" / "documents"
SUPER_PDF = (DOCUMENTS / "super_statement_sample.pdf").read_bytes()
SUPER_PROFILE = json.loads((DOCUMENTS / "super_statement_sample_profile.json").read_text("utf-8"))


async def use_document_tools(url: str, token: str, document_id: int) -> dict[str, Any]:
    """List, read and test the synthetic super statement as an MCP client would, and try to read
    six pages (refused)."""
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        listed = await client.call_tool("list_library_documents", {"name": "super"})
        words = await client.call_tool("read_document_words", {"document_id": document_id})
        tested = await client.call_tool(
            "test_profile", {"profile": SUPER_PROFILE, "document_id": document_id}
        )
        many = await client.call_tool(
            "read_document_words", {"document_id": document_id, "pages": [1, 2, 3, 4, 5, 6]}
        )
        assert not (listed.is_error or words.is_error or tested.is_error)
        assert many.is_error
        return {
            "listed": listed.structured_content,
            "words": words.structured_content,
            "tested": tested.structured_content,
            "refusal": many.content[0].text,  # type: ignore[union-attr]
        }


async def read_test_and_propose(url: str, token: str, document_id: int) -> dict[str, Any]:
    """The whole round trip an MCP client makes: read the masked words, test the draft, propose it.
    A second proposal of the same key and version is refused."""
    draft = {**SUPER_PROFILE, "key": "mcp-round-trip-layout"}
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        words = await client.call_tool("read_document_words", {"document_id": document_id})
        tested = await client.call_tool(
            "test_profile", {"profile": draft, "document_id": document_id}
        )
        args = {"profile": draft, "document_id": document_id}
        proposed = await client.call_tool("propose_profile", args)
        again = await client.call_tool("propose_profile", args)
        assert not (words.is_error or tested.is_error or proposed.is_error)
        assert again.is_error
        return {
            "tested": tested.structured_content,
            "proposed": proposed.structured_content,
            "again": again.content[0].text,  # type: ignore[union-attr]
        }


async def list_targets(url: str, token: str) -> list[dict[str, Any]]:
    http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"})
    async with http, Client(streamable_http_client(url, http_client=http)) as client:
        tools = await client.list_tools()
        assert sorted(t.name for t in tools.tools) == [
            "get_profile_schema",
            "list_fill_targets",
            "list_library_documents",
            "list_profiles",
            "propose_profile",
            "read_document_words",
            "test_profile",
        ]
        result = await client.call_tool("list_fill_targets", {})
        content: dict[str, Any] = result.structured_content or {}
        return content["targets"]


def test_an_sdk_client_connects_with_a_token_lists_targets_and_is_refused_once_revoked(
    signed_in: httpx.Client,  # noqa: F811
) -> None:
    http = signed_in
    base = str(http.base_url).rstrip("/")
    created = http.post("/api/access-tokens", json={"label": "Sample laptop"})
    assert created.status_code == 201, created.text
    token = created.json()["token"]

    targets = asyncio.run(list_targets(f"{base}/mcp", token))
    statement = next(t for t in targets if t["key"] == "position.super_statement")
    assert [g["key"] for g in statement["row_groups"]] == ["options"]
    assert {c["key"] for c in statement["row_groups"][0]["columns"]} >= {"name", "value"}

    listed = http.get("/api/access-tokens").json()
    assert listed[0]["last_used_at"] is not None  # Settings shows the last use
    trail = http.get("/api/audit/auth-events", params={"kind": "mcp_call"}).json()["items"]
    assert [e["detail"]["tool"] for e in trail] == ["list_fill_targets"]

    with httpx.Client(base_url=base) as bare:  # no Origin, no cookie: a non-browser client
        headers = {"Accept": "application/json, text/event-stream"}
        body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
        assert bare.post("/mcp", json=body, headers=headers).status_code == 401
        bearer = {**headers, "Authorization": f"Bearer {token}"}
        assert bare.post("/mcp", json=body, headers=bearer).status_code == 200
        revoked = http.post(f"/api/access-tokens/{created.json()['id']}/revoke")
        assert revoked.status_code == 200
        assert bare.post("/mcp", json=body, headers=bearer).status_code == 401
        assert bare.get("/api/access-tokens", headers=bearer).status_code == 401


def test_an_sdk_client_reads_a_documents_masked_words_and_tests_a_profile_on_it(
    signed_in: httpx.Client,  # noqa: F811
) -> None:
    http = signed_in
    base = str(http.base_url).rstrip("/")
    added = http.post(
        "/api/library/documents",
        params={"file_name": "super_statement_sample.pdf"},
        content=SUPER_PDF,
        headers={"Content-Type": "application/pdf"},
    )
    assert added.status_code == 201, added.text
    document_id = added.json()["document"]["id"]
    token = http.post("/api/access-tokens", json={"label": "Sample laptop"}).json()["token"]

    out = asyncio.run(use_document_tools(f"{base}/mcp", token, document_id))

    [listed] = out["listed"]["documents"]
    assert (listed["id"], listed["text_status"]) == (document_id, "extracted")
    lines = [
        " ".join(w[0] for w in line["words"])
        for page in out["words"]["pages"]
        for line in page["lines"]
    ]
    assert "Opening balance $100,000.00" in lines  # money kept
    assert "||| #### #### #### (invented barcode line) |||" in lines  # a digit run masked
    assert (out["tested"]["outcome"], out["tested"]["counts"]["rows"]) == ("ok", 4)
    assert "at most 5 pages" in out["refusal"]

    trail = http.get("/api/audit/auth-events", params={"kind": "mcp_call"}).json()["items"]
    assert sorted(e["detail"]["tool"] for e in trail) == [
        "list_library_documents",
        "read_document_words",
        "read_document_words",
        "test_profile",
    ]
    assert "Opening balance" not in json.dumps(trail)  # ids and counts, never content


def test_an_sdk_client_proposes_a_profile_and_only_the_owners_session_activates_it(
    signed_in: httpx.Client,  # noqa: F811
) -> None:
    http = signed_in
    base = str(http.base_url).rstrip("/")
    added = http.post(
        "/api/library/documents",
        params={"file_name": "super_statement_sample.pdf"},
        content=SUPER_PDF,
        headers={"Content-Type": "application/pdf"},
    )
    assert added.status_code == 201, added.text
    document_id = added.json()["document"]["id"]
    token = http.post("/api/access-tokens", json={"label": "Sample laptop"}).json()["token"]

    out = asyncio.run(read_test_and_propose(f"{base}/mcp", token, document_id))

    assert out["tested"]["acceptable"] is True
    proposed = out["proposed"]
    assert (proposed["proposed"], proposed["active"], proposed["outcome"]) == (True, False, "ok")
    assert "already saved" in out["again"]

    # Settings shows it as a Proposed profile from MCP, with a snapshot that holds no value
    [listed] = [p for p in http.get("/api/document-profiles").json() if p["id"] is not None]
    assert (listed["id"], listed["status"], listed["source"]) == (
        proposed["profile_id"],
        "proposed",
        "mcp",
    )
    detail = http.get(f"/api/document-profiles/{listed['id']}").json()
    assert (detail["proposed_by"], detail["test_snapshot"]["outcome"]) == ("token:1", "ok")
    snapshot = json.dumps(detail["test_snapshot"])
    for value in ("100,000", "100000", "31,000.62", "Growth Option"):
        assert value not in snapshot  # no figure and no wording from the statement
    assert detail["test_document"]["id"] == document_id

    # the token cannot activate it; the signed-in owner can
    with httpx.Client(base_url=base) as bare:
        bearer = {"Authorization": f"Bearer {token}", "Origin": base}
        refused = bare.post(f"/api/document-profiles/{listed['id']}/activate", headers=bearer)
        assert refused.status_code == 401
    assert http.get(f"/api/document-profiles/{listed['id']}").json()["status"] == "proposed"
    activated = http.post(f"/api/document-profiles/{listed['id']}/activate")
    assert activated.status_code == 200, activated.text
    assert activated.json()["profile"]["status"] == "active"

    trail = http.get("/api/audit/auth-events", params={"kind": "mcp_call"}).json()["items"]
    assert sorted(e["detail"]["tool"] for e in trail).count("propose_profile") == 2
