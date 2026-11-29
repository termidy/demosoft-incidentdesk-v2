"""CSV export of incidents, with times in the service time zone (the format the reporting team asked for)."""

import csv
import io
from zoneinfo import ZoneInfo

from incidentdesk.config import settings
from incidentdesk.models import Incident

COLUMNS = ["key", "title", "service", "severity", "priority", "status", "opened", "resolved"]


def incidents_csv(incidents: list[Incident]) -> str:
    tz = ZoneInfo(settings().timezone)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for i in incidents:
        resolved = i.resolved_at.astimezone(tz).strftime("%Y-%m-%d %H:%M") if i.resolved_at else ""
        title = i.title
        if title.lstrip().startswith(("=", "+", "-", "@")) or title.startswith(("\t", "\r", "\n")):
            title = "'" + title
        writer.writerow([i.key, title, i.service.slug, i.severity, i.priority, i.status,
                         i.opened_at.astimezone(tz).strftime("%Y-%m-%d %H:%M"), resolved])
    return out.getvalue()
