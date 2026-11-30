"""An Exposure profile read from a fund factsheet, end to end on the synthetic household (issue
#136, ADR-0034 section 7): the Document profile reads the committed factsheet, the weights save
through the one write path with source ``document``, the PDF is filed in the Library and linked
with the ``exposure_profile`` kind, and a Provider never supersedes it. Integration: the app on a
real migrated temporary SQLite. Every value is invented."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.reference import exposure_profiles as svc
from finance360.capabilities.reference import instruments as inst_svc
from finance360.capabilities.reference.exposure_profiles import ProfileInput, WeightInput
from finance360.capabilities.reference.instruments import InstrumentInput
from finance360.config import Settings
from finance360.core.audit import AuditContext
from finance360.core.exposure_vocab import seed_exposure_vocab
from finance360.main import create_app
from support import TestClient, owner_client

SAMPLE = Path(__file__).resolve().parents[2] / "fixtures" / "sample_household"
DOCUMENTS = SAMPLE / "documents"
PDF = (DOCUMENTS / "factsheet_sample_high_growth.pdf").read_bytes()
KEY = "factsheet-sample-layout"
TARGET = "reference.exposure_profile"
INSTRUMENT = "Sample Super High Growth Option"  # the fixture Instrument with no profile
AT = date(2026, 6, 30)
OWNER = AuditContext("owner", "owner", "api")


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    """The app on a copy of the synthetic household, with its documents (the Document profiles
    the fixture proposes are loaded from them), signed in as the owner."""
    data = tmp_path / "data"
    data.mkdir()
    shutil.copy(SAMPLE / "household.json", data / "household.json")
    shutil.copytree(SAMPLE / "evidence", data / "evidence")
    shutil.copytree(DOCUMENTS, data / "documents")
    settings = Settings(data_dir=data, port=8000, git_sha="dev", static_dir=None)
    with owner_client(create_app(settings)) as c:
        yield c


def instrument_id(client: TestClient) -> int:
    [found] = [i for i in client.get("/api/instruments").json() if i["name"] == INSTRUMENT]
    assert client.get(f"/api/instruments/{found['id']}/exposure-profiles").json() == []
    return int(found["id"])


def activate_factsheet_profile(client: TestClient) -> None:
    [row] = [p for p in client.get("/api/document-profiles").json() if p["key"] == KEY]
    assert (row["status"], row["target"]) == ("proposed", TARGET)
    res = client.post(f"/api/document-profiles/{row['id']}/activate")
    assert res.status_code == 200, res.text


def read_factsheet(client: TestClient) -> dict[str, Any]:
    res = client.post(
        "/api/documents/read",
        params={"target": TARGET},
        content=PDF,
        headers={"Content-Type": "application/pdf"},
    )
    assert res.status_code == 200, res.text
    return res.json()


def weights_of(reading: dict[str, Any]) -> list[dict[str, str]]:
    """What the form fills: each mapped row's weight under its Dimension (no row here repeats a
    label, so there is nothing to add)."""
    out = []
    for table in reading["tables"]:
        for row in table["rows"]:
            cells = {c["key"]: c for c in row["cells"]}
            if cells["label"]["found"]:
                out.append(
                    {
                        "dimension_key": table["key"],
                        "label_key": cells["label"]["value"],
                        "percent": cells["weight"]["value"],
                    }
                )
    return out


def save(client: TestClient, instrument: int, weights: list[dict[str, str]], **extra: Any) -> Any:
    body: dict[str, Any] = {
        "as_at": "2026-06-30",
        "provenance_note": f"Read from a fund factsheet by the Document profile {KEY}.",
        "source": "document",
        "weights": weights,
    }
    body.update(extra)
    return client.post(f"/api/instruments/{instrument}/exposure-profiles", json=body)


def file_and_link(client: TestClient, profile_id: int) -> dict[str, Any]:
    added = client.post(
        "/api/library/documents",
        params={"file_name": "factsheet.pdf"},
        content=PDF,
        headers={"Content-Type": "application/pdf"},
    )
    # The fixture already holds this PDF (the profile's test document): the Library reuses it.
    assert added.status_code in (200, 201), added.text
    document = added.json()["document"]
    linked = client.post(
        "/api/library/links",
        json={
            "document_id": document["id"],
            "target_kind": "exposure_profile",
            "target_id": profile_id,
        },
    )
    assert linked.status_code == 201, linked.text
    return dict(document)


def test_the_factsheet_fills_and_saves_as_a_document_profile_linked_to_its_pdf(
    client: TestClient,
) -> None:
    target = instrument_id(client)
    activate_factsheet_profile(client)
    reading = read_factsheet(client)
    assert reading["outcome"] == "warnings"  # the unmapped row, not a repair
    assert [f["value"] for f in reading["found"]] == ["2026-06-30"]

    saved = save(client, target, weights_of(reading))
    assert saved.status_code == 201, saved.text
    profile = saved.json()
    assert (profile["source"], profile["as_at"], profile["status"]) == (
        "document",
        "2026-06-30",
        "current",
    )
    # Weights are stored exactly as printed: nothing normalised, the unmapped row not folded in.
    asset = {
        w["label_key"]: w["percent"]
        for w in profile["weights"]
        if w["dimension_key"] == "asset_class"
    }
    assert asset == {
        "australian_shares": "38.2",
        "international_shares": "41.6",
        "property": "6",
        "infrastructure": "5.5",
        "cash": "7.9",
    }
    assert not any(
        w["dimension_key"] in ("sector", "exposure_currency") for w in profile["weights"]
    )
    # The mapped asset class rows total 99.2%: the 0.8 shortfall resolves to Not classified; the
    # region rows total 100.2%: the 0.2 excess is trimmed from the largest weight.
    by_dimension = {r["dimension_key"]: r for r in profile["resolutions"]}
    asset_class = by_dimension["asset_class"]
    assert (asset_class["outcome"], asset_class["not_classified_percent"]) == ("short", "0.8")
    assert by_dimension["region"]["outcome"] == "over"
    assert by_dimension["region"]["trimmed"] == [{"label_key": "australia", "percent": "0.2"}]

    document = file_and_link(client, profile["id"])
    links = client.get(
        "/api/library/links", params={"kind": "exposure_profile", "id": profile["id"]}
    )
    [listed] = links.json()
    assert listed["document"]["id"] == document["id"]
    link = listed["link"]
    assert link["target_kind"] == "exposure_profile"
    assert INSTRUMENT in link["label"] and "2026-06-30" in link["label"]
    assert link["route"] == f"/instruments/{target}"

    audit = client.get("/api/audit", params={"entity_type": "exposure_profile"}).json()["items"]
    assert any("document Exposure profile of" in e["summary"] for e in audit)


def test_a_total_outside_tolerance_is_refused_with_the_difference_and_stores_nothing(
    client: TestClient,
) -> None:
    target = instrument_id(client)
    activate_factsheet_profile(client)
    weights = weights_of(read_factsheet(client))
    weights = [w for w in weights if w["label_key"] != "international_shares"]
    before = client.get("/api/audit", params={"entity_type": "exposure_profile"}).json()["items"]
    res = save(client, target, weights)
    assert res.status_code == 422
    [error] = [e for e in res.json()["errors"] if e["field"] == "weights"]
    assert "Asset class weights total 57.6%" in error["message"]
    assert "42.4 points short of 100%" in error["message"]
    assert client.get(f"/api/instruments/{target}/exposure-profiles").json() == []
    after = client.get("/api/audit", params={"entity_type": "exposure_profile"}).json()["items"]
    assert after == before


def test_only_manual_and_document_sources_come_over_the_api(client: TestClient) -> None:
    target = instrument_id(client)
    weights = [{"dimension_key": "asset_class", "label_key": "cash", "percent": "100"}]
    for source in ("ai", "anything"):
        assert save(client, target, weights, source=source).status_code == 422, source
    assert client.get(f"/api/instruments/{target}/exposure-profiles").json() == []
    assert save(client, target, weights, source="manual").status_code == 201


def test_a_corrected_profile_keeps_its_factsheet(client: TestClient) -> None:
    target = instrument_id(client)
    weights = [{"dimension_key": "asset_class", "label_key": "cash", "percent": "100"}]
    first = save(client, target, weights).json()
    document = file_and_link(client, first["id"])
    corrected_weights = [{"dimension_key": "asset_class", "label_key": "cash", "percent": "99.5"}]
    corrected = save(client, target, corrected_weights).json()
    assert corrected["id"] != first["id"]
    for record in (first["id"], corrected["id"]):
        links = client.get("/api/library/links", params={"kind": "exposure_profile", "id": record})
        [item] = links.json()
        assert item["document"]["id"] == document["id"]
        assert item["link"]["removed"] is False


# --- a Provider never supersedes what the owner entered or confirmed -------------------------


@pytest.fixture
def instrument(session_factory: sessionmaker[Session]) -> int:
    with session_factory.begin() as s:
        seed_exposure_vocab(s)
        return inst_svc.create_instrument(s, OWNER, InstrumentInput("Sample ETF", "etf", "AUD")).id


@pytest.mark.parametrize(
    ("source", "may"),
    [("manual", False), ("document", False), ("ai", True)],
)
def test_a_provider_may_not_supersede_a_manual_or_document_profile(
    session_factory: sessionmaker[Session], instrument: int, source: str, may: bool
) -> None:
    with session_factory.begin() as s:
        assert svc.provider_may_supersede(s, instrument, AT) is True  # nothing to supersede
        svc.record_profile(
            s,
            OWNER,
            instrument,
            ProfileInput(
                as_at=AT,
                weights=(WeightInput("asset_class", "cash", "100"),),
                provenance_note="Invented",
                retrieved_on=date(2026, 11, 30),
                source=source,
            ),
        )
        assert svc.provider_may_supersede(s, instrument, AT) is may
        assert svc.provider_may_supersede(s, instrument, date(2026, 7, 31)) is True  # another date
