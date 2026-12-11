"""Reads the DynamoDB Stream of the tickets table.

New ticket          -> create a one-time EventBridge Scheduler schedule at its SLA deadline
Ticket resolved     -> delete that schedule (nothing left to escalate)
"""
import datetime as dt
import json
import os

import boto3
from boto3.dynamodb.types import TypeDeserializer
from botocore.exceptions import ClientError

import ticketlib as tl

GROUP = os.environ["SCHEDULE_GROUP"]
ESCALATION_ARN = os.environ["ESCALATION_ARN"]
ROLE_ARN = os.environ["SCHEDULER_ROLE_ARN"]

SCHEDULER = boto3.client("scheduler")
_deser = TypeDeserializer()


def unmarshal(image):
    return {k: _deser.deserialize(v) for k, v in (image or {}).items()}


def schedule_name(ticket_id):
    return "sla-" + ticket_id


def create_schedule(ticket):
    due = tl.parse_iso(ticket["sla_due"])
    earliest = tl.now() + dt.timedelta(seconds=60)
    run_at = max(due, earliest)
    try:
        SCHEDULER.create_schedule(
            Name=schedule_name(ticket["ticket_id"]),
            GroupName=GROUP,
            ScheduleExpression="at(" + run_at.strftime("%Y-%m-%dT%H:%M:%S") + ")",
            ScheduleExpressionTimezone="UTC",
            FlexibleTimeWindow={"Mode": "OFF"},
            ActionAfterCompletion="DELETE",
            Target={
                "Arn": ESCALATION_ARN,
                "RoleArn": ROLE_ARN,
                "Input": json.dumps({"ticket_id": ticket["ticket_id"]}),
            },
            Description=f"SLA check for {ticket['ticket_id']} ({ticket.get('priority')})",
        )
        print(f"Scheduled SLA check for {ticket['ticket_id']} at {run_at.isoformat()}")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConflictException":  # already scheduled
            raise


def delete_schedule(ticket_id):
    try:
        SCHEDULER.delete_schedule(Name=schedule_name(ticket_id), GroupName=GROUP)
        print(f"Removed SLA check for {ticket_id}")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ResourceNotFoundException":  # already fired or gone
            raise


def lambda_handler(event, context):
    for record in event.get("Records", []):
        name = record.get("eventName")
        new = unmarshal(record["dynamodb"].get("NewImage"))
        old = unmarshal(record["dynamodb"].get("OldImage"))

        if name == "INSERT" and new.get("status") == "Open":
            create_schedule(new)
        elif (
            name == "MODIFY"
            and new.get("status") in tl.DONE_STATUSES
            and old.get("status") not in tl.DONE_STATUSES
        ):
            delete_schedule(new["ticket_id"])
