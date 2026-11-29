import csv
import io
from datetime import datetime, timezone

import pytest

from incidentdesk.models import Incident, Service

pytestmark = pytest.mark.db


@pytest.fixture
def login(db):
    service = Service(slug="login-service", name="Login Service", team="identity", rotation="amer", customer_facing=True)
    db.add(service)
    db.commit()
    return service


def test_open_an_incident_during_the_day(client, login):
    r = client.post("/incidents", json={"service": "login-service", "title": "  Login fails  ", "severity": "major",
                                        "opened_at": "2026-10-13T19:00:00Z"})
    assert r.status_code == 201
    body = r.json()
    assert body["key"] == "INC-4801" and body["priority"] == "P1" and body["title"] == "Login fails"


@pytest.mark.parametrize("title", ["   ", "x" * 201])
def test_invalid_title_is_refused_without_creating_an_incident(client, login, title):
    r = client.post("/incidents", json={"service": "login-service", "title": title, "severity": "major"})
    assert r.status_code == 422
    assert client.get("/incidents").json() == []


def test_200_character_title_is_accepted(client, login):
    title = "x" * 200
    r = client.post("/incidents", json={"service": "login-service", "title": title, "severity": "major"})
    assert r.status_code == 201
    assert r.json()["title"] == title


def test_unknown_service_is_refused(client, login):
    r = client.post("/incidents", json={"service": "nope", "title": "x", "severity": "minor"})
    assert r.status_code == 422


def test_acknowledge_then_resolve(client, login):
    key = client.post("/incidents", json={"service": "login-service", "title": "Slow", "severity": "minor"}).json()["key"]
    assert client.post(f"/incidents/{key}/acknowledge").json()["status"] == "acknowledged"
    assert client.post(f"/incidents/{key}/acknowledge").status_code == 409
    assert client.post(f"/incidents/{key}/resolve", params={"note": "Restarted"}).json()["status"] == "resolved"
    kinds = [e["kind"] for e in client.get(f"/incidents/{key}/timeline").json()]
    assert kinds == ["opened", "acknowledged", "resolved"]


def test_list_filters_by_priority(client, login):
    client.post("/incidents", json={"service": "login-service", "title": "A", "severity": "cosmetic",
                                    "opened_at": "2026-10-13T19:00:00Z"})
    client.post("/incidents", json={"service": "login-service", "title": "B", "severity": "critical"})
    assert [i["title"] for i in client.get("/incidents", params={"priority": "P3"}).json()] == ["A"]


def test_export_csv_has_header_title_and_local_times(client, login):
    client.post("/incidents", json={"service": "login-service", "title": "Login, unavailable",
                                    "severity": "major", "opened_at": "2026-10-13T19:00:00Z"})
    response = client.get("/incidents/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == 'attachment; filename="incidents.csv"'
    assert list(csv.reader(io.StringIO(response.text))) == [
        ["key", "title", "service", "severity", "priority", "status", "opened", "resolved"],
        ["INC-4801", "Login, unavailable", "login-service", "major", "P1", "open", "2026-10-13 14:00", ""],
    ]


@pytest.mark.parametrize("params", [
    {"status": "resolved"},
    {"service": "other-service"},
    {"priority": "P1"},
    {"opened_after": "2026-10-13T20:00:00+01:00"},
])
def test_export_csv_uses_list_filters(client, login, db, params):
    other = Service(slug="other-service", name="Other Service", team="identity", rotation="amer",
                    customer_facing=True)
    db.add(other)
    db.commit()
    first = client.post("/incidents", json={"service": "login-service", "title": "First", "severity": "cosmetic",
                                            "opened_at": "2026-10-12T19:00:00Z"}).json()
    second = client.post("/incidents", json={"service": "other-service", "title": "Second", "severity": "critical",
                                             "opened_at": "2026-10-13T19:00:00Z"}).json()
    client.post(f"/incidents/{second['key']}/resolve")
    assert first["priority"] != second["priority"]
    response = client.get("/incidents/export.csv", params=params)
    assert response.status_code == 200
    rows = list(csv.DictReader(io.StringIO(response.text)))
    assert [row["title"] for row in rows] == ["Second"]


def test_export_csv_returns_all_rows_and_header_for_no_matches(client, login, db):
    db.add_all([
        Incident(key=f"INC-{i}", title=f"Incident {i}", service=login, severity="major", priority="P2",
                 status="open", opened_at=datetime(2026, 10, 13, 19, tzinfo=timezone.utc))
        for i in range(51)
    ])
    db.commit()
    rows = list(csv.reader(io.StringIO(client.get("/incidents/export.csv").text)))
    assert len(rows) == 52
    response = client.get("/incidents/export.csv", params={"status": "resolved", "service": "login-service"})
    assert response.status_code == 200
    assert list(csv.reader(io.StringIO(response.text))) == [rows[0]]


def test_sla_of_an_incident(client, login):
    key = client.post("/incidents", json={"service": "login-service", "title": "Down", "severity": "critical",
                                          "opened_at": "2026-10-13T19:00:00Z"}).json()["key"]
    sla = client.get(f"/incidents/{key}/sla").json()
    assert sla["response_due"].startswith("2026-10-13T19:15")
