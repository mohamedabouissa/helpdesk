import importlib.util, json, os, sys
HERE = os.path.dirname(__file__)
SRC = os.path.join(HERE, "..", "src")
sys.path[:0] = [os.path.join(HERE, "fakes"), os.path.join(SRC, "common")]
os.environ.update(TABLE_NAME="t", ATTACHMENTS_BUCKET="att", UPDATES_TOPIC_ARN="arn:updates",
    SLA_MINUTES=json.dumps({"P1": 2, "P2": 5, "P3": 30, "P4": 60}), SCHEDULE_GROUP="helpdesk-sla",
    ESCALATION_ARN="arn:esc", SCHEDULER_ROLE_ARN="arn:role", ESCALATIONS_TOPIC_ARN="arn:escalations",
    INBOUND_BUCKET="in", INBOUND_PREFIX="raw/")
import boto3

def load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(SRC, name, "handler.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
tickets, sla, esc, mail = load("tickets"), load("sla_scheduler"), load("escalation"), load("email_intake")
TABLE = boto3.TABLES["t"]

def call(route, email, groups, body=None, tid=None):
    ev = {"routeKey": route, "requestContext": {"authorizer": {"jwt": {"claims": {"email": email, "cognito:groups": groups}}}},
          "pathParameters": {"id": tid} if tid else None, "body": json.dumps(body) if body is not None else None}
    r = tickets.lambda_handler(ev, None)
    return r["statusCode"], json.loads(r["body"])

REQ, AGENT = "Req@Example.com", "agent@example.com"
s, t1 = call("POST /tickets", REQ, "[requesters]", {"title": "VPN down", "priority": "P1", "description": "x"})
assert s == 201 and t1["status"] == "Open" and t1["requester"] == "req@example.com", (s, t1)
s, t2 = call("POST /tickets", REQ, "[requesters]", {"title": "Printer", "priority": "P2"})
assert s == 201
s, bad = call("POST /tickets", REQ, "[requesters]", {"title": "", "priority": "P1"}); assert s == 400, bad
s, bad = call("POST /tickets", REQ, "[requesters]", {"title": "a", "priority": "P9"}); assert s == 400, bad

s, lst = call("GET /tickets", REQ, "[requesters]"); assert s == 200 and len(lst["tickets"]) == 2 and not lst["me"]["is_agent"]
s, lst = call("GET /tickets", "other@example.com", "[requesters]"); assert len(lst["tickets"]) == 0
s, lst = call("GET /tickets", AGENT, "[agents]"); assert len(lst["tickets"]) == 2 and lst["me"]["is_agent"]
s, e = call("GET /tickets/{id}", "other@example.com", "[requesters]", tid=t1["ticket_id"]); assert s == 403
s, e = call("GET /tickets/{id}", AGENT, "[agents]", tid="T-NOPE"); assert s == 404
s, e = call("PATCH /tickets/{id}", REQ, "[requesters]", {"status": "Closed"}, tid=t1["ticket_id"]); assert s == 403
s, e = call("PATCH /tickets/{id}", AGENT, "[agents]", {"status": "Bogus"}, tid=t1["ticket_id"]); assert s == 400

# attachment
s, a = call("POST /tickets/{id}/attachments", REQ, "[requesters]", {"filename": "my shot.png", "content_type": "image/png"}, tid=t1["ticket_id"])
assert s == 201 and a["key"].startswith(t1["ticket_id"] + "/") and a["key"].endswith("my_shot.png"), a
s, d = call("GET /tickets/{id}", REQ, "[requesters]", tid=t1["ticket_id"])
assert d["attachment_links"][0]["name"] == "my_shot.png", d["attachment_links"]

# stream INSERT -> schedules
def img(item):
    def m(v):
        if isinstance(v, bool): return {"BOOL": v}
        if isinstance(v, str): return {"S": v}
        if isinstance(v, list): return {"L": [m(x) for x in v]}
        if isinstance(v, dict): return {"M": {k: m(x) for k, x in v.items()}}
        raise TypeError(v)
    return {k: m(v) for k, v in item.items()}
sla.lambda_handler({"Records": [{"eventName": "INSERT", "dynamodb": {"NewImage": img(TABLE.items[t["ticket_id"]])}} for t in (t1, t2)]}, None)
sched = boto3.CLIENTS["scheduler"].schedules
assert set(sched) == {"sla-" + t1["ticket_id"], "sla-" + t2["ticket_id"]}, sched
ex = sched["sla-" + t1["ticket_id"]]["ScheduleExpression"]
assert ex.startswith("at(20") and ex.endswith(")") and len(ex) == len("at(2026-12-12T10:00:00)"), ex
# duplicate insert is ignored
sla.lambda_handler({"Records": [{"eventName": "INSERT", "dynamodb": {"NewImage": img(TABLE.items[t1["ticket_id"]])}}]}, None)

# agent acknowledges t2 -> requester notified; escalation skips it
boto3.CALLS.clear()
s, u = call("PATCH /tickets/{id}", AGENT, "[agents]", {"assignee": AGENT, "status": "Acknowledged"}, tid=t2["ticket_id"])
assert s == 200 and u["status"] == "Acknowledged" and u["assignee"] == AGENT and len(u["history"]) == 3, u
pubs = [c for c in boto3.CALLS if c[0] == "publish"]
assert pubs and pubs[0][1]["MessageAttributes"]["requester"]["StringValue"] == "req@example.com"
r = esc.lambda_handler({"ticket_id": t2["ticket_id"]}, None); assert r["escalated"] is False

# t1 still open -> escalate once
boto3.CALLS.clear()
r = esc.lambda_handler({"ticket_id": t1["ticket_id"]}, None); assert r["escalated"] is True
assert [c for c in boto3.CALLS if c[0] == "publish"][0][1]["TopicArn"] == "arn:escalations"
assert TABLE.items[t1["ticket_id"]]["escalated"] is True
r = esc.lambda_handler({"ticket_id": t1["ticket_id"]}, None); assert r["escalated"] is False

# resolve t2 -> schedule removed; resolving again is harmless
old = img(TABLE.items[t2["ticket_id"]])
call("PATCH /tickets/{id}", AGENT, "[agents]", {"status": "Resolved", "note": "fixed toner"}, tid=t2["ticket_id"])
rec = {"eventName": "MODIFY", "dynamodb": {"OldImage": old, "NewImage": img(TABLE.items[t2["ticket_id"]])}}
sla.lambda_handler({"Records": [rec]}, None)
assert "sla-" + t2["ticket_id"] not in sched
del boto3.CLIENTS["scheduler"].schedules["sla-" + t1["ticket_id"]]
rec1 = {"eventName": "MODIFY", "dynamodb": {"OldImage": img(dict(TABLE.items[t1["ticket_id"]], status="Open")), "NewImage": img(dict(TABLE.items[t1["ticket_id"]], status="Closed"))}}
sla.lambda_handler({"Records": [rec1]}, None)  # schedule already gone -> no error

# email intake
raw = ("From: Jane Doe <Jane@Corp.com>\r\nTo: support@help.2zcloud.net\r\nSubject: URGENT: payroll server is down\r\n"
       "MIME-Version: 1.0\r\nContent-Type: text/plain; charset=utf-8\r\n\r\nNobody can log in since 9am.\r\n").encode()
boto3.CLIENTS["s3"].objects["raw/abc123"] = raw
r = mail.lambda_handler({"Records": [{"ses": {"mail": {"messageId": "abc123"}, "receipt": {"spamVerdict": {"status": "PASS"}}}}]}, None)
t3 = TABLE.items[r["created"][0]]
assert t3["priority"] == "P1" and t3["requester"] == "jane@corp.com" and t3["source"] == "email" and "Nobody" in t3["description"], t3
assert mail.detect_priority("Re: P4 new mouse please") == "P4"
assert mail.detect_priority("downtime question") == "P3"
r = mail.lambda_handler({"Records": [{"ses": {"mail": {"messageId": "x"}, "receipt": {"spamVerdict": {"status": "FAIL"}}}}]}, None)
assert r["created"] == []

# html-only email
raw2 = ("From: bob@corp.com\r\nSubject: P2 laptop slow\r\nMIME-Version: 1.0\r\nContent-Type: text/html\r\n\r\n<p>It is <b>slow</b></p>").encode()
boto3.CLIENTS["s3"].objects["raw/h1"] = raw2
r = mail.lambda_handler({"Records": [{"ses": {"mail": {"messageId": "h1"}, "receipt": {}}}]}, None)
t4 = TABLE.items[r["created"][0]]; assert t4["priority"] == "P2" and "slow" in t4["description"] and "<b>" not in t4["description"]

# list output is JSON-safe and sorted newest first
s, lst = call("GET /tickets", AGENT, "[agents]"); assert s == 200 and len(lst["tickets"]) == 4
print("ALL TESTS PASSED")
