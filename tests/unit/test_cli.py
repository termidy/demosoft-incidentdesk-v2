import json
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from incidentdesk import cli
from incidentdesk import db as database
from incidentdesk import models  # noqa: F401  (registers the tables)
from tests.conftest import chicago, make_incident, make_service

# Wednesday 2026-10-14; the week runs Monday 12th to Sunday 18th.
INCIDENTS = [
    make_incident("INC-1", "P1", opened_at=chicago(2026, 10, 12, 9, 0)),
    make_incident("INC-2", "P2", status="resolved", opened_at=chicago(2026, 10, 14, 10, 0)),
    make_incident("INC-3", "P3", opened_at=chicago(2026, 10, 14, 23, 30)),
    make_incident("INC-4", "P3", opened_at=chicago(2026, 10, 19, 0, 30)),  # next week
]


@pytest.fixture
def incidents(monkeypatch):
    @contextmanager
    def fake(open_only=False):
        yield [i for i in INCIDENTS if not open_only or i.status != "resolved"]

    monkeypatch.setattr(cli, "loaded_incidents", fake)


def test_weekly_prints_the_week_of_the_day_as_json(incidents, capsys):
    cli.main(["weekly", "2026-10-14"])

    report = json.loads(capsys.readouterr().out)
    assert report["week"] == "2026-10-12..2026-10-18"
    assert report["timezone"] == "America/Chicago"
    assert report["opened"] == 3
    assert report["busiest_day"] == "2026-10-14"
    assert [d["day"] for d in report["days"]][0::6] == ["2026-10-12", "2026-10-18"]


def test_weekly_gives_the_same_report_for_any_day_of_the_week(incidents, capsys):
    cli.main(["weekly", "2026-10-12"])
    monday = capsys.readouterr().out
    cli.main(["weekly", "2026-10-18"])
    assert capsys.readouterr().out == monday


def test_report_prints_one_day_as_json(incidents, capsys):
    cli.main(["report", "2026-10-14"])

    assert json.loads(capsys.readouterr().out) == {
        "day": "2026-10-14", "opened": 2, "by_priority": {"P2": 1, "P3": 1}, "still_open": 1,
    }


def test_weekly_refuses_a_bad_day(incidents):
    with pytest.raises(ValueError):
        cli.main(["weekly", "14-10-2026"])


def test_sla_prints_breaches_of_open_incidents_only(incidents, monkeypatch, capsys):
    monkeypatch.setattr("incidentdesk.timeutil.now", lambda: datetime(2026, 10, 12, 20, 0, tzinfo=timezone.utc))

    cli.main(["sla"])

    assert capsys.readouterr().out.splitlines() == [
        "INC-1 response breached (checked 2026-10-12 20:00 UTC)",
        "INC-1 resolution breached (checked 2026-10-12 20:00 UTC)",
    ]


@pytest.fixture
def memory_database(monkeypatch):
    """A real in-memory SQLite database behind incidentdesk.db.session, with one resolved and two open incidents."""
    engine = create_engine("sqlite://", poolclass=StaticPool)
    database.Base.metadata.create_all(engine)
    monkeypatch.setattr(database, "session", lambda: sessionmaker(engine, expire_on_commit=False)())
    service = make_service()
    with database.session() as s:
        s.add_all([
            make_incident("INC-1", status="open", service=service),
            make_incident("INC-2", status="resolved", service=service),
            make_incident("INC-3", status="waiting", service=service),
        ])
        s.commit()


@pytest.mark.parametrize("open_only, keys", [(False, {"INC-1", "INC-2", "INC-3"}), (True, {"INC-1", "INC-3"})])
def test_loaded_incidents_returns_the_right_incidents(memory_database, open_only, keys):
    with cli.loaded_incidents(open_only=open_only) as loaded:
        assert {i.key for i in loaded} == keys
        assert {i.service.slug for i in loaded} == {"login-service"}  # lazy loading works while the block is open
