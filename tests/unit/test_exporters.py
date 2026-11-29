import csv
import io
from datetime import datetime, timezone

from incidentdesk.exporters.csv_export import incidents_csv
from tests.conftest import make_incident


def test_csv_has_a_header_and_local_times():
    lines = incidents_csv([make_incident()]).splitlines()
    assert lines[0] == "key,title,service,severity,priority,status,opened,resolved"
    assert lines[1] == "INC-4821,Login fails for some customers,login-service,major,P2,open,2026-10-13 14:00,"


def test_csv_quotes_titles_and_converts_times_across_dst():
    incident = make_incident(opened_at=datetime(2026, 11, 1, 6, 30, tzinfo=timezone.utc))
    incident.title = 'Login, "broken"\nfor customers'
    incident.resolved_at = datetime(2026, 11, 1, 7, 30, tzinfo=timezone.utc)
    rows = list(csv.reader(io.StringIO(incidents_csv([incident]))))
    assert rows[1] == ["INC-4821", incident.title, "login-service", "major", "P2", "open",
                       "2026-11-01 01:30", "2026-11-01 01:30"]
