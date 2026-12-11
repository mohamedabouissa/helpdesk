"""Invoked by EventBridge Scheduler when a ticket's SLA deadline arrives.

If nobody has touched the ticket (status is still Open), alert the on-call agent
through SNS and mark the ticket as escalated. Otherwise do nothing.
"""
import os

import boto3
from botocore.exceptions import ClientError

import ticketlib as tl

TABLE = boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
TOPIC_ARN = os.environ["ESCALATIONS_TOPIC_ARN"]
SNS = boto3.client("sns")


def lambda_handler(event, context):
    ticket_id = event["ticket_id"]
    ticket = TABLE.get_item(Key={"ticket_id": ticket_id}).get("Item")
    if not ticket:
        print(f"{ticket_id} no longer exists")
        return {"escalated": False, "reason": "not found"}

    if ticket.get("status") != "Open" or ticket.get("escalated"):
        print(f"{ticket_id} is {ticket.get('status')}; no escalation needed")
        return {"escalated": False, "reason": "already handled"}

    try:
        TABLE.update_item(
            Key={"ticket_id": ticket_id},
            UpdateExpression="SET escalated = :t, updated_at = :u, "
            "history = list_append(if_not_exists(history, :empty), :h)",
            ConditionExpression="#s = :open AND escalated = :f",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={
                ":t": True,
                ":f": False,
                ":open": "Open",
                ":u": tl.iso(tl.now()),
                ":empty": [],
                ":h": [tl.history_entry("sla-timer", "SLA breached; escalated to on-call")],
            },
        )
    except ClientError as e:
        if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
            print(f"{ticket_id} changed while escalating; skipped")
            return {"escalated": False, "reason": "changed"}
        raise

    message = "\n".join([
        "SLA BREACH - nobody has acknowledged this ticket.",
        "",
        f"Ticket:    {ticket_id}",
        f"Priority:  {ticket.get('priority')}",
        f"Title:     {ticket.get('title')}",
        f"Requester: {ticket.get('requester')}",
        f"Opened:    {ticket.get('created_at')} via {ticket.get('source')}",
        f"SLA due:   {ticket.get('sla_due')}",
        "",
        "Open the help desk portal and acknowledge or assign it.",
    ])
    SNS.publish(
        TopicArn=TOPIC_ARN,
        Subject=tl.ascii_line(f"[SLA BREACH] {ticket.get('priority')} {ticket_id}: {ticket.get('title', '')}"),
        Message=message,
    )
    print(f"Escalated {ticket_id}")
    return {"escalated": True}
