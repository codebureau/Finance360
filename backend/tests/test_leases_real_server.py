"""Lease writes over a real server (uvicorn, a random port) with a real sign-in and a stale session,
against the sample household: the new write path (ADR-0037). TestClient with an overridden
principal hides what this catches: the cookie, the origin check, commit-before-response and a
session whose ``last_seen_at`` needs refreshing."""

from __future__ import annotations

import shutil
import socket
import sqlite3
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn

from finance360.config import Settings
from finance360.main import create_app

REPO = Path(__file__).resolve().parents[2]
PASSWORD = "sample-fixture-passphrase"  # synthetic, seeded into the temporary instance


@pytest.fixture
def signed_in(tmp_path: Path) -> Iterator[httpx.Client]:
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(REPO / "fixtures" / "sample_household" / "household.json", data / "household.json")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    settings = Settings(
        data_dir=data,
        port=port,
        git_sha="dev",
        static_dir=None,
        cookie_secure=False,  # plain http on 127.0.0.1
        owner_password=PASSWORD,
    )
    server = uvicorn.Server(
        uvicorn.Config(create_app(settings), host="127.0.0.1", port=port, log_level="warning")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        assert time.monotonic() < deadline, "server did not start"
        time.sleep(0.05)
    url = f"http://127.0.0.1:{port}"
    with httpx.Client(base_url=url, timeout=10, headers={"Origin": url}) as http:
        assert http.get("/api/leases").status_code == 401  # nothing without a sign-in
        assert http.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200
        with sqlite3.connect(data / "finance360.sqlite") as db:  # a session idle for ten minutes
            db.execute("UPDATE auth_session SET last_seen_at = datetime('now', '-10 minutes')")
        yield http
    server.should_exit = True
    thread.join(timeout=10)


LEASE = {
    "name": "Jordan novated lease (Sample Lessor)",
    "frequency": "monthly",
    "payment": "900.00",
    "pre_tax_portion": "600.00",
    "post_tax_portion": "300.00",
    "residual": "12000.00",
    "start_on": "2026-03-01",
    "end_on": "2029-02-28",
}


def test_lease_writes_work_over_a_real_server_and_are_read_back_at_once(
    signed_in: httpx.Client,
) -> None:
    http = signed_in
    streams = {
        s["owners"][0]["member_name"]: s["id"] for s in http.get("/api/income-streams").json()
    }
    body = {**LEASE, "income_stream_id": streams["Jordan Sample"]}

    made = http.post("/api/leases", json=body)
    assert made.status_code == 201, made.text
    lease_id = made.json()["id"]
    assert made.json()["payment"] == "900.00" and made.json()["warnings"] == []
    listed = {x["id"] for x in http.get("/api/leases").json()}
    assert lease_id in listed  # committed before the response returned

    mismatched = http.put(f"/api/leases/{lease_id}", json={**body, "post_tax_portion": "250.00"})
    assert mismatched.status_code == 200  # a split that disagrees warns, never rejects
    assert mismatched.json()["post_tax_portion"] == "250.00" and mismatched.json()["warnings"]

    bad = http.put(f"/api/leases/{lease_id}", json={**body, "payment": "abc"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "payment"
    blocked = http.delete(f"/api/income-streams/{streams['Jordan Sample']}")
    assert blocked.status_code == 422  # the Salary cannot go while a lease is packaged from it

    assert http.delete(f"/api/leases/{lease_id}").status_code == 204
    assert http.get(f"/api/leases/{lease_id}").status_code == 404
    trail = http.get("/api/audit", params={"entity_type": "obligation"}).json()["items"]
    assert [e["action"] for e in trail if e["entity_id"] == lease_id] == [
        "delete",
        "update",
        "create",
    ]


def test_lease_quote_writes_work_over_a_real_server_and_stay_out_of_the_lease_list(
    signed_in: httpx.Client,
) -> None:
    http = signed_in
    streams = {
        s["owners"][0]["member_name"]: s["id"] for s in http.get("/api/income-streams").json()
    }
    body = {**LEASE, "name": "Quote J", "income_stream_id": streams["Jordan Sample"]}
    assert http.get("/api/lease-quotes").status_code == 200  # signed in

    made = http.post("/api/lease-quotes", json=body)
    assert made.status_code == 201, made.text
    quote_id = made.json()["id"]
    assert made.json()["status"] == "quote"
    assert quote_id in {x["id"] for x in http.get("/api/lease-quotes").json()}  # committed
    assert quote_id not in {x["id"] for x in http.get("/api/leases").json()}

    bad = http.put(f"/api/lease-quotes/{quote_id}", json={**body, "payment": "abc"})
    assert bad.status_code == 422 and bad.json()["errors"][0]["field"] == "payment"
    edited = http.put(f"/api/lease-quotes/{quote_id}", json={**body, "residual": "11000.00"})
    assert edited.status_code == 200 and edited.json()["residual"] == "11000.00"
    assert http.delete(f"/api/lease-quotes/{quote_id}").status_code == 204
    assert http.delete(f"/api/lease-quotes/{quote_id}").status_code == 404
    trail = http.get("/api/audit", params={"entity_type": "obligation"}).json()["items"]
    assert [e["action"] for e in trail if e["entity_id"] == quote_id] == [
        "delete",
        "update",
        "create",
    ]


def test_accepting_a_quote_works_over_a_real_server_and_is_listed_as_a_lease_at_once(
    signed_in: httpx.Client,
) -> None:
    http = signed_in
    streams = {
        s["owners"][0]["member_name"]: s["id"] for s in http.get("/api/income-streams").json()
    }
    body = {**LEASE, "name": "Quote K", "income_stream_id": streams["Jordan Sample"]}
    quote_id = http.post("/api/lease-quotes", json=body).json()["id"]

    preview = http.get(f"/api/lease-quotes/{quote_id}/acceptance")
    assert preview.status_code == 200 and preview.json() == {"warnings": []}
    assert quote_id not in {
        x["id"] for x in http.get("/api/leases").json()
    }  # a preview writes nothing

    accepted = http.post(f"/api/lease-quotes/{quote_id}/accept")
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["lease"]["status"] == "existing"
    assert quote_id in {x["id"] for x in http.get("/api/leases").json()}  # committed
    assert quote_id not in {x["id"] for x in http.get("/api/lease-quotes").json()}
    assert http.post(f"/api/lease-quotes/{quote_id}/accept").status_code == 404  # no longer a quote
    trail = http.get("/api/audit", params={"entity_type": "obligation"}).json()["items"]
    assert [e["action"] for e in trail if e["entity_id"] == quote_id] == ["update", "create"]
