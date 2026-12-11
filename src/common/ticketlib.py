"""Shared ticket helpers, packaged into every Lambda that needs them."""
import datetime as dt
import json
import os
import re
import uuid
from decimal import Decimal

PRIORITIES = ("P1", "P2", "P3", "P4")
STATUSES = ("Open", "Acknowledged", "In Progress", "Resolved", "Closed")
DONE_STATUSES = ("Resolved", "Closed")
DEFAULT_SLA_MINUTES = {"P1": 15, "P2": 60, "P3": 240, "P4": 1440}


def now():
    return dt.datetime.now(dt.timezone.utc)


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s):
    return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)


def sla_minutes():
    """SLA minutes per priority; the SLA_MINUTES env var (JSON) overrides the defaults."""
    minutes = dict(DEFAULT_SLA_MINUTES)
    try:
        for key, value in json.loads(os.environ.get("SLA_MINUTES", "{}")).items():
            minutes[key] = int(value)
    except (ValueError, TypeError):
        pass
    return minutes


def new_ticket_id():
    return "T-" + uuid.uuid4().hex[:8].upper()


def history_entry(by, action):
    return {"at": iso(now()), "by": by, "action": action}


def new_ticket(title, description, priority, requester, source):
    """Build a new ticket item. Raises ValueError on bad input."""
    title = (title or "").strip()
    if not title:
        raise ValueError("title is required")
    if priority not in PRIORITIES:
        raise ValueError("priority must be one of " + ", ".join(PRIORITIES))
    created = now()
    due = created + dt.timedelta(minutes=sla_minutes()[priority])
    return {
        "ticket_id": new_ticket_id(),
        "title": title[:200],
        "description": (description or "").strip()[:4000],
        "priority": priority,
        "status": "Open",
        "requester": (requester or "").strip().lower(),
        "assignee": "",
        "source": source,
        "created_at": iso(created),
        "updated_at": iso(created),
        "sla_due": iso(due),
        "escalated": False,
        "attachments": [],
        "history": [history_entry(requester, "Opened via " + source)],
    }


def ascii_line(text, limit=100):
    """SNS subjects must be one line of printable ASCII, max 100 characters."""
    text = re.sub(r"[\r\n\t]+", " ", text or "")
    text = text.encode("ascii", "ignore").decode("ascii")
    return text[:limit] or "(no subject)"


def _json_default(obj):
    if isinstance(obj, Decimal):
        return int(obj) if obj == int(obj) else float(obj)
    if isinstance(obj, set):
        return list(obj)
    raise TypeError(f"not JSON serializable: {type(obj)}")


def to_json(obj):
    return json.dumps(obj, default=_json_default)
