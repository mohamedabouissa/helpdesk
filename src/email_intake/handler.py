"""Email-to-ticket. SES saves the raw email to S3, then invokes this function.

Priority comes from the subject: "P1".."P4" wins; otherwise words like
URGENT / DOWN / OUTAGE mean P1; anything else is P3.
"""
import email
import email.policy
import os
import re
from email.utils import parseaddr

import boto3

import ticketlib as tl

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
BUCKET = os.environ["INBOUND_BUCKET"]
PREFIX = os.environ.get("INBOUND_PREFIX", "raw/")
S3 = boto3.client("s3")

URGENT_WORDS = ("URGENT", "DOWN", "OUTAGE", "EMERGENCY")


def detect_priority(subject):
    upper = (subject or "").upper()
    match = re.search(r"\bP([1-4])\b", upper)
    if match:
        return "P" + match.group(1)
    if any(re.search(r"\b" + w + r"\b", upper) for w in URGENT_WORDS):
        return "P1"
    return "P3"


def body_text(msg):
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = part.get_content()
    if part.get_content_type() == "text/html":
        text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def verdicts_ok(receipt):
    for name in ("spamVerdict", "virusVerdict"):
        if receipt.get(name, {}).get("status") == "FAIL":
            return False
    return True


def lambda_handler(event, context):
    created = []
    for record in event.get("Records", []):
        ses = record["ses"]
        if not verdicts_ok(ses.get("receipt", {})):
            print("Skipping message that failed spam/virus checks:", ses["mail"]["messageId"])
            continue

        raw = S3.get_object(Bucket=BUCKET, Key=PREFIX + ses["mail"]["messageId"])["Body"].read()
        msg = email.message_from_bytes(raw, policy=email.policy.default)

        _, sender = parseaddr(str(msg.get("From", "")))
        subject = str(msg.get("Subject", "")).strip() or "(no subject)"

        item = tl.new_ticket(
            title=subject,
            description=body_text(msg),
            priority=detect_priority(subject),
            requester=sender,
            source="email",
        )
        TABLE.put_item(Item=item)
        print(f"Created {item['ticket_id']} ({item['priority']}) from {item['requester']}: {subject}")
        created.append(item["ticket_id"])
    return {"created": created}
