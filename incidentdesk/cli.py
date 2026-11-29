"""The incidentdesk command."""

import argparse
import json
from contextlib import contextmanager
from datetime import date, timezone


def cmd_serve(args) -> None:
    import uvicorn

    uvicorn.run("incidentdesk.app:app", host=args.host, port=args.port)


def cmd_seed(args) -> None:
    from incidentdesk.seed import seed

    print(json.dumps(seed(reset=args.reset)))


@contextmanager
def loaded_incidents(open_only: bool = False):
    """Open a database session and yield the incidents; the session stays open for lazy loading."""
    from sqlalchemy import select

    from incidentdesk.db import session
    from incidentdesk.models import Incident

    query = select(Incident)
    if open_only:
        query = query.where(Incident.status != "resolved")
    with session() as s:
        yield list(s.scalars(query))


def cmd_sla(args) -> None:
    from incidentdesk.sla import breaches
    from incidentdesk.timeutil import now

    with loaded_incidents(open_only=True) as open_ones:
        at = now()
        for key, target in breaches(open_ones, at):
            print(f"{key} {target} breached (checked {at.astimezone(timezone.utc):%Y-%m-%d %H:%M} UTC)")


def cmd_report(args) -> None:
    from incidentdesk.reports.daily import daily_report

    with loaded_incidents() as incidents:
        print(json.dumps(daily_report(incidents, date.fromisoformat(args.day)), indent=2))


def cmd_weekly(args) -> None:
    from incidentdesk.reports.weekly import weekly_report

    with loaded_incidents() as incidents:
        print(json.dumps(weekly_report(incidents, date.fromisoformat(args.day)), indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="incidentdesk", description="DemoSoft's incident management service")
    sub = parser.add_subparsers(dest="command", required=True)

    serve = sub.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.set_defaults(func=cmd_serve)

    seed = sub.add_parser("seed", help="load the demo data into the database")
    seed.add_argument("--reset", action="store_true", help="drop every table first")
    seed.set_defaults(func=cmd_seed)

    sla = sub.add_parser("sla", help="print SLA breaches of open incidents")
    sla.set_defaults(func=cmd_sla)

    report = sub.add_parser("report", help="print the daily report of one day (service time zone)")
    report.add_argument("day", help="YYYY-MM-DD")
    report.set_defaults(func=cmd_report)

    weekly = sub.add_parser("weekly", help="print the weekly report of the week that holds one day (Monday to Sunday, service time zone)")
    weekly.add_argument("day", help="YYYY-MM-DD, any day of the week")
    weekly.set_defaults(func=cmd_weekly)
    return parser


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
