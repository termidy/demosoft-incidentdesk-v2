# SLA breach warnings

Status: Accepted

## Context

Responders need a message in the incident's chat channel five minutes before
either the response or resolution target is due, while there is still time to
act. This is a warning, not a breach report or a new paging escalation.

`docs/sla.md` defines both targets from opening, with response met by
acknowledgement and resolution met by resolution. Waiting on the customer
pauses only resolution; open incidents can already be in breach, and breaches
are reported once per target. `incidentdesk/sla.py` calculates both due times
and includes accumulated and ongoing waiting time in the resolution due time.
Consequently, a resolution deadline moves while waiting and a warning must not
be sent merely because an old deadline is approaching.

`incidentdesk/models.py` stores the incident's timestamps and waiting state;
`incidentdesk/incidents.py` commits lifecycle transitions, including waiting
and resumption. An incident can be waiting without having been acknowledged,
so waiting must not suppress a response warning. `incidentdesk/notify/chat.py`
formats chat text but does not send it or identify a channel. Delivery and
channel mapping therefore need to be designed, not assumed to exist.
`incidentdesk/cli.py` computes breaches on demand and prints them; it is not
an automatic warning service.

In all options, recheck current state and the due time just before sending:
do not warn for an acknowledged response, a resolved incident, a paused
resolution, or a target already past due. Use `incidentdesk/sla.py` rather
than a separate deadline calculation. Record warning delivery separately from
breach reporting and coordinate concurrent workers and retries; a send followed
by a crash before recording success can otherwise duplicate a message.

## Options

### 1. Periodically scan incidents (recommended)

Run a separate periodic worker that reads unresolved incidents and calculates
their current SLA status. For each eligible target in its warning window,
claim a durable incident-and-target warning record, recheck state, and send a
formatted message to the incident channel. Store delivery state so restarts
and overlapping scans can recover without intentionally sending the same
warning repeatedly. The worker and delivery mechanism would be new; the
existing database access is in `incidentdesk/db.py`.

This reuses the current calculation and naturally accounts for waiting and
resumption (`incidentdesk/sla.py`, `incidentdesk/incidents.py`). It is simpler
than maintaining a job for each changing deadline, but scans cost database
reads and a finite polling interval introduces delay: it cannot guarantee a
message at exactly five minutes before the deadline. The shorter the interval,
the higher the load. Durable claims, recovery from stuck claims, and
send/record failures still need design; a database claim alone cannot guarantee
exactly-once delivery to an external chat service.

### 2. Schedule a durable job per target

Create a delayed job at each due time minus five minutes when an incident
opens. Cancel or adjust resolution jobs on waiting and resumption, and cancel
jobs when their target is met. On execution, reload the incident and recheck
its current SLA before sending. Lifecycle changes and timestamps are in
`incidentdesk/incidents.py` and `incidentdesk/models.py`; due times come from
`incidentdesk/sla.py`.

Jobs can run closer to the desired instant and avoid repeated full scans, but
require durable scheduling infrastructure, job replacement/cancellation and
recovery. Updating incident state and jobs consistently is difficult across
transactions; stale or duplicate jobs can still fire and require rechecking
and delivery deduplication. Backdated openings accepted by
`incidentdesk/api/incidents.py` also require a policy for jobs whose warning
time is already past.

### 3. Extend the escalation mechanism

Add SLA-warning timers alongside escalation calculations and have a timer
runner evaluate and deliver them. `incidentdesk/escalation/timers.py` currently
calculates due and upcoming escalation steps; `incidentdesk/escalation/policy.py`
defines paging targets and offsets. These are calculations, not a demonstrated
durable runner or chat transport, so those pieces would still need to be built.

This puts time-based responder actions near existing escalation logic and may
share a runner. However, escalation ends on acknowledgement or resolution
(`incidentdesk/escalation/timers.py`), whereas the resolution SLA continues
after acknowledgement and pauses while waiting (`docs/sla.md`). Conflating
them risks missed resolution warnings or unintended pages. It also needs the
same durable state, retry, timing and delivery decisions as the other options.

## Recommendation for architect review

Recommend option 1 as the smallest operational model to start with: current
incident state remains the source of truth, and changing resolution deadlines
do not require rescheduling jobs. This recommendation is **not a decision**;
the architect should choose after considering the timing tolerance, expected
incident volume, and available scheduling and chat infrastructure. If an
exact five-minute guarantee is essential, polling alone may be unsuitable.

## Decision

Option 1, inside the breach check that production already runs every five minutes (config/production.yaml, sla.breach_check_minutes). A check every five minutes cannot promise a warning five minutes ahead, so the check warns when a target is due within ten minutes. The interval is production configuration: it stays with the SRE.

No response warning for P1: the escalation policy already pages on-call at once and the team lead at 10 minutes (incidentdesk/escalation/policy.py).

## Open questions

- What timing tolerance and scan interval are acceptable? What should happen
  after downtime, a backdated opening, or a resume with less than five minutes
  remaining: send immediately while still before due, or skip?
- Should each target receive at most one warning per incident, or should a
  moved resolution deadline permit another warning after waiting and
  resumption? How should simultaneous response and resolution warnings appear?
- Which chat integration and incident-to-channel mapping will be used? What
  delivery, retry, monitoring and failure-notification guarantees are needed?
  Does the provider support an idempotency key to reduce duplicates after a
  send/record failure?
- How should the worker coordinate claims and recover from crashes, and how
  should races between the final state check and the chat send be handled?
- Who owns operating the scheduler, and what incident volume and database load
  must it support?
