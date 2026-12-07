"""The glide path against a real migrated SQLite and the real app (ADR-0030 section 7; #6).

Integration: the whole-set write and supersession (nothing is replaced in part), the rules that
keep banded and unbanded profiles apart, the audit trail, and what the look-through shows for the
two sample Members' lifecycle Accounts. API: the route's shape and errors.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from finance360.capabilities.reference import exposure_profiles as svc
from finance360.capabilities.reference import instruments as inst_svc
from finance360.capabilities.reference.exposure_profiles import (
    BandInput,
    GlidePathInput,
    ProfileInput,
    WeightInput,
)
from finance360.capabilities.reference.instruments import InstrumentInput
from finance360.core.audit import AuditContext
from finance360.core.errors import ValidationError
from finance360.core.exposure_vocab import seed_exposure_vocab
from finance360.core.models.audit import AuditEvent
from finance360.core.models.exposure import ExposureProfile
from support import TestClient

CTX = AuditContext("owner", "owner", "api")
AT = date(2026, 6, 30)
TODAY = date(2026, 11, 22)
ON = "2026-09-30"


def _band(age_from: int, **percents: str) -> BandInput:
    return BandInput(age_from, tuple(WeightInput("asset_class", k, v) for k, v in percents.items()))


def _path(*bands: BandInput, as_at: date = AT, note: str | None = "Fact sheet") -> GlidePathInput:
    return GlidePathInput(as_at=as_at, bands=bands, provenance_note=note, retrieved_on=TODAY)


GROWTH = _band(40, australian_shares="60", fixed_income="40")
BALANCED = _band(50, australian_shares="40", fixed_income="60")
CONSERVATIVE = _band(60, australian_shares="20", fixed_income="80")


@pytest.fixture
def fund(session_factory: sessionmaker[Session]) -> int:
    with session_factory.begin() as s:
        seed_exposure_vocab(s)
        return inst_svc.create_instrument(
            s, CTX, InstrumentInput("Sample Lifecycle", "fund", "AUD")
        ).id


def _rows(factory: sessionmaker[Session], fund: int) -> list[tuple[int | None, bool]]:
    """Every stored band of the fund: ``(age_from, is_current)``, oldest first."""
    with factory() as s:
        found = s.scalars(
            select(ExposureProfile)
            .where(ExposureProfile.instrument_id == fund)
            .order_by(ExposureProfile.id)
        )
        return [(p.age_from, p.superseded_at is None) for p in found]


def _events(factory: sessionmaker[Session]) -> list[tuple[str, int | None]]:
    with factory() as s:
        query = select(AuditEvent).where(AuditEvent.entity_type == "exposure_profile")
        return [(e.action, (e.after or e.before or {}).get("age_from")) for e in s.scalars(query)]


# --- the whole-set write ---------------------------------------------------------------------


def test_a_glide_path_is_stored_with_its_source_and_dates_and_audited_per_band(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    with session_factory.begin() as s:
        got = svc.record_glide_path(s, CTX, fund, _path(GROWTH, BALANCED, CONSERVATIVE))
        assert [(p.age_from, p.source, p.as_at, p.retrieved_on) for p in got] == [
            (40, "manual", AT, TODAY),
            (50, "manual", AT, TODAY),
            (60, "manual", AT, TODAY),
        ]
        assert {p.provenance_note for p in got} == {"Fact sheet"}
        assert [w.weight_ppm for w in got[0].weights] == [600_000, 400_000]  # exact ppm
    assert _events(session_factory) == [("create", 40), ("create", 50), ("create", 60)]


def test_correcting_a_glide_path_supersedes_the_whole_set_and_keeps_the_history(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    with session_factory.begin() as s:
        svc.record_glide_path(s, CTX, fund, _path(GROWTH, BALANCED, CONSERVATIVE))
    # a correction that changes one band and drops another
    with session_factory.begin() as s:
        new = svc.record_glide_path(
            s, CTX, fund, _path(GROWTH, _band(50, australian_shares="35", fixed_income="65"))
        )
        assert [p.age_from for p in new] == [40, 50]
    rows = _rows(session_factory, fund)
    # the three originals are all superseded (the unchanged band too), the two new ones current
    assert rows == [(40, False), (50, False), (60, False), (40, True), (50, True)]
    with session_factory() as s:
        history = svc.list_profiles(s, fund)
        assert len(history) == 5
        old = {p.age_from: p for p in history if p.superseded_at is not None}
        current = {p.age_from: p for p in history if p.superseded_at is None}
        assert old[40].superseded_by_id == current[40].id
        assert old[50].superseded_by_id == current[50].id
        assert old[60].superseded_by_id is not None  # a dropped band is superseded too
        facts = svc.current_profile_facts(s, [fund])[fund]
        assert sorted(f.age_from for f in facts if f.age_from is not None) == [40, 50]
    assert _events(session_factory) == [
        ("create", 40),
        ("create", 50),
        ("create", 60),
        ("supersede", 40),
        ("supersede", 50),
        ("supersede", 60),  # the dropped band's own event
    ]


def test_writing_exactly_what_is_current_changes_nothing(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    with session_factory.begin() as s:
        first = svc.record_glide_path(s, CTX, fund, _path(GROWTH, BALANCED))
    with session_factory.begin() as s:
        again = svc.record_glide_path(s, CTX, fund, _path(GROWTH, BALANCED))
        assert [p.id for p in again] == [p.id for p in first]
    assert len(_rows(session_factory, fund)) == 2
    assert len(_events(session_factory)) == 2


# --- the rules -------------------------------------------------------------------------------


def _rejected(factory: sessionmaker[Session], fund: int, path: GlidePathInput) -> dict[str, str]:
    with pytest.raises(ValidationError) as caught, factory.begin() as s:
        svc.record_glide_path(s, CTX, fund, path)
    return {e.field: e.message for e in caught.value.errors}


def test_ages_must_be_whole_years_distinct_and_ascending(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    same = _rejected(session_factory, fund, _path(GROWTH, _band(40, cash="100")))
    assert "bands.1.age_from" in same and "ascending" in same["bands.1.age_from"]
    backwards = _rejected(session_factory, fund, _path(BALANCED, GROWTH))
    assert set(backwards) == {"bands.1.age_from"}
    assert set(_rejected(session_factory, fund, _path(_band(-1, cash="100")))) == {
        "bands.0.age_from"
    }
    assert set(_rejected(session_factory, fund, _path(_band(121, cash="100")))) == {
        "bands.0.age_from"
    }
    assert set(_rejected(session_factory, fund, _path())) == {"bands"}
    assert _rows(session_factory, fund) == []  # a rejected set writes nothing


def test_each_bands_weights_are_judged_like_a_profiles_and_named_by_band(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    bad = _rejected(session_factory, fund, _path(GROWTH, _band(50, australian_shares="60")))
    assert set(bad) == {"bands.1.weights"} and "total" in bad["bands.1.weights"]
    no_note = _rejected(session_factory, fund, _path(GROWTH, note=" "))
    assert set(no_note) == {"provenance_note"}
    assert _rows(session_factory, fund) == []


def test_banded_and_unbanded_profiles_never_coexist_at_one_as_at(
    session_factory: sessionmaker[Session], fund: int
) -> None:
    plain = ProfileInput(
        as_at=AT,
        weights=(WeightInput("asset_class", "cash", "100"),),
        provenance_note="Fact sheet",
        retrieved_on=TODAY,
    )
    with session_factory.begin() as s:
        svc.record_profile(s, CTX, fund, plain)
    assert set(_rejected(session_factory, fund, _path(GROWTH))) == {"as_at"}  # a glide path on it
    with session_factory.begin() as s:  # another date is fine, and the two then sit side by side
        svc.record_glide_path(s, CTX, fund, _path(GROWTH, as_at=date(2026, 9, 30)))
    with pytest.raises(ValidationError) as caught, session_factory.begin() as s:  # and the reverse
        svc.record_profile(
            s, CTX, fund, ProfileInput(**{**plain.__dict__, "as_at": date(2026, 9, 30)})
        )
    assert [e.field for e in caught.value.errors] == ["as_at"]


# --- the API ---------------------------------------------------------------------------------


@pytest.fixture
def client(started_household: TestClient) -> TestClient:
    return started_household


def _id(c: TestClient, path: str, name: str) -> int:
    return next(x["id"] for x in c.get(path).json() if x["name"] == name)


def _body(*bands: dict[str, Any]) -> dict[str, Any]:
    return {"as_at": "2026-12-31", "provenance_note": "Invented fact sheet", "bands": list(bands)}


def _api_band(age_from: int, cash: str = "100") -> dict[str, Any]:
    return {
        "age_from": age_from,
        "weights": [{"dimension_key": "asset_class", "label_key": "cash", "percent": cash}],
    }


def test_the_api_records_a_glide_path_and_lists_the_bands_with_their_ages(
    client: TestClient,
) -> None:
    fund = _id(client, "/api/instruments", "Sample Balanced Growth Fund")
    res = client.post(
        f"/api/instruments/{fund}/glide-path", json=_body(_api_band(30), _api_band(45))
    )
    assert res.status_code == 201, res.text
    assert [(b["age_from"], b["status"]) for b in res.json()] == [(30, "current"), (45, "current")]
    listed = client.get(f"/api/instruments/{fund}/exposure-profiles").json()
    assert sorted(
        ((p["age_from"] or 0), p["as_at"]) for p in listed if p["status"] == "current"
    ) == [(0, "2026-06-30"), (30, "2026-12-31"), (45, "2026-12-31")]


def test_the_api_rejects_bad_bands_in_the_shared_error_shape(client: TestClient) -> None:
    fund = _id(client, "/api/instruments", "Sample Balanced Growth Fund")
    res = client.post(
        f"/api/instruments/{fund}/glide-path", json=_body(_api_band(45), _api_band(30))
    )
    assert res.status_code == 422
    assert [e["field"] for e in res.json()["errors"]] == ["bands.1.age_from"]


# --- what the look-through shows for the two sample Members ----------------------------------


def _view(c: TestClient, account: int, **params: str) -> dict[str, Any]:
    res = c.get(f"/api/accounts/{account}/look-through", params={"on": ON, **params})
    assert res.status_code == 200, res.text
    return res.json()


def _shares(view: dict[str, Any]) -> dict[str, str]:
    return {x["key"]: x["amount"]["amount"] for x in view["lines"] if x["kind"] == "label"}


def test_two_members_of_different_ages_resolve_the_same_option_to_different_mixes(
    client: TestClient,
) -> None:
    alex = _view(client, _id(client, "/api/accounts", "Sample Lifecycle Super (Alex)"))
    jordan = _view(client, _id(client, "/api/accounts", "Sample Lifecycle Super (Jordan)"))
    # Alex is 42 on 2026-09-30 (the 42 band: 26/35/8/4/17/5/5 %) of 30,000.00; Jordan is 40, whose
    # birthday is that very day (the 40 band: 27/37/8/4/14/5/5 %) of 22,000.00
    [a] = alex["parts"]
    [j] = jordan["parts"]
    assert (a["band"], j["band"]) == (
        {"age": 42, "age_from": 42, "age_to": 43, "below_first": False},
        {"age": 40, "age_from": 40, "age_to": 41, "below_first": False},
    )
    assert _shares(alex) == {
        "australian_shares": "7800.00",
        "international_shares": "10500.00",
        "property": "2400.00",
        "infrastructure": "1200.00",
        "fixed_income": "5100.00",
        "cash": "1500.00",
        "alternatives": "1500.00",
    }
    assert _shares(jordan) == {
        "australian_shares": "5940.00",
        "international_shares": "8140.00",
        "property": "1760.00",
        "infrastructure": "880.00",
        "fixed_income": "3080.00",
        "cash": "1100.00",
        "alternatives": "1100.00",
    }
    for view in (alex, jordan):  # the lines still add up exactly to the Account's value
        assert (
            sum(x["amount"]["amount_minor"] for x in view["lines"]) == view["total"]["amount_minor"]
        )


def test_the_band_follows_the_birthday_and_an_age_below_the_first_band_says_so(
    client: TestClient,
) -> None:
    jordan = _id(client, "/api/accounts", "Sample Lifecycle Super (Jordan)")
    # Jordan turns 40 on 2026-09-30: the day before, still 39 (the 38 band)
    day_before = _view(client, jordan, on="2026-09-29")["parts"][0]["band"]
    assert day_before == {"age": 39, "age_from": 38, "age_to": 39, "below_first": False}
    # a newer glide path whose first band starts at 41: Jordan, 40, is below it and uses it
    option = _id(client, "/api/instruments", "Sample Lifecycle Option")
    res = client.post(
        f"/api/instruments/{option}/glide-path",
        json={**_body(_api_band(41), _api_band(50)), "as_at": "2026-07-31"},
    )
    assert res.status_code == 201, res.text
    below = _view(client, jordan)["parts"][0]["band"]
    assert below == {"age": 40, "age_from": 41, "age_to": 49, "below_first": True}


def test_a_glide_path_on_a_joint_account_is_no_profile_not_a_guess(client: TestClient) -> None:
    alex = _id(client, "/api/accounts", "Sample Lifecycle Super (Alex)")
    members = {m["name"]: m["id"] for m in client.get("/api/household").json()["members"]}
    account = next(a for a in client.get("/api/accounts").json() if a["id"] == alex)
    res = client.put(
        f"/api/accounts/{alex}",
        json={
            "name": account["name"],
            "category_key": account["category_key"],
            "account_type_key": account["account_type_key"],
            "ownership": "joint",
            "owners": [
                {"member_id": members["Alex Sample"]},
                {"member_id": members["Jordan Sample"]},
            ],
        },
    )
    assert res.status_code == 200, res.text
    view = _view(client, alex)
    assert _shares(view) == {}
    [line] = [x for x in view["lines"] if x["kind"] == "no_profile"]
    assert (
        line["name"] == "No profile: Sample Lifecycle Option (a glide path needs one owning Member)"
    )
    assert (line["reason"], line["amount"]["amount"]) == ("needs_member", "30000.00")
    assert view["parts"][0]["band"] is None
